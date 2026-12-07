"""Deterministic offline provider: same message in, same tool call and reply out.

It drives the real agent loop (tool schemas, argument validation, memory,
tracing, script enforcement) without any API key, which is what CI and the
mock column of the eval table use. Replies come from templates, so they are
labelled "mock" everywhere they are shown.
"""

from __future__ import annotations

import json
from typing import Any

from darija_agent.lang.reply import reply_style
from darija_agent.llm import mock_templates as tpl
from darija_agent.llm.base import LLMResponse, Message, ToolCall, ToolSpec, Usage
from darija_agent.llm.mock_nlu import Parsed, find_city, parse


class MockProvider:
    name = "mock"
    model = "mock-darija-rules"

    def __init__(self) -> None:
        self.calls = 0

    async def complete(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        temperature: float = 0.2,
    ) -> LLMResponse:
        self.calls += 1
        last_user_idx = max(i for i, m in enumerate(messages) if m.role == "user")
        user_text = messages[last_user_idx].content or ""
        parsed = self._parse_with_memory(user_text, messages[:last_user_idx])
        reg = tpl.register(reply_style(user_text))
        after = messages[last_user_idx + 1 :]
        tool_msgs = [m for m in after if m.role == "tool"]
        available = {t.name for t in tools}

        if tool_msgs:
            reply = self._compose(parsed, tool_msgs[-1], reg)
            return self._respond(Message.assistant(reply), messages)
        if parsed.intent and parsed.intent in available:
            n = sum(1 for m in messages if m.role == "assistant")
            call = ToolCall(
                id=f"call_{n}_{parsed.intent}", name=parsed.intent, arguments=parsed.args
            )
            return self._respond(Message.assistant(None, [call]), messages, "tool_calls")
        return self._respond(Message.assistant(tpl.smalltalk(parsed.smalltalk, reg)), messages)

    @staticmethod
    def _parse_with_memory(text: str, history: list[Message]) -> Parsed:
        """Follow-ups like "w f Oran?" reuse the previous tool with the new city."""
        parsed = parse(text)
        if parsed.intent is not None or parsed.smalltalk is not None:
            return parsed
        city = parsed.city or find_city(text)
        if city is None:
            return parsed
        for msg in reversed(history):
            if msg.role == "assistant" and msg.tool_calls:
                prev = msg.tool_calls[-1]
                if "city" in prev.arguments:
                    args = {**prev.arguments, "city": city}
                    if parsed.tomorrow and prev.name == "weather":
                        args["days"] = 2
                    return Parsed(prev.name, args, city=city, tomorrow=parsed.tomorrow)
                break
        return parsed

    @staticmethod
    def _compose(parsed: Parsed, tool_msg: Message, reg: str) -> str:
        try:
            out: dict[str, Any] = json.loads(tool_msg.content or "{}")
        except json.JSONDecodeError:
            out = {"error": tool_msg.content or "bad tool output"}
        if "error" in out:
            return tpl.error(reg, str(out["error"]))
        name = tool_msg.name
        if name == "prayer_times":
            return tpl.prayer(out, reg, parsed.prayer)
        if name == "weather":
            return tpl.weather(out, reg, parsed.tomorrow)
        if name == "convert_currency":
            return tpl.currency(out, reg)
        if name == "wilaya_lookup":
            return tpl.wilaya(out, reg)
        if name == "date_info":
            return tpl.date_info(out, reg)
        if name == "calculator":
            return tpl.calculator(out, reg)
        return json.dumps(out, ensure_ascii=False)

    def _respond(
        self, message: Message, messages: list[Message], finish: str = "stop"
    ) -> LLMResponse:
        prompt_chars = sum(len(m.content or "") for m in messages)
        completion_chars = len(message.content or "") + sum(
            len(json.dumps(tc.arguments)) for tc in message.tool_calls
        )
        return LLMResponse(
            message=message,
            model=self.model,
            usage=Usage(prompt_tokens=prompt_chars // 4, completion_tokens=completion_chars // 4),
            finish_reason=finish,
        )
