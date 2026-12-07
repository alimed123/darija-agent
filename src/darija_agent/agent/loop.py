"""The agent loop: plan -> call tools -> observe -> answer, with guards and tracing."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from darija_agent.agent.memory import ConversationMemory
from darija_agent.agent.prompts import build_system_prompt
from darija_agent.agent.tracing import Stopwatch, TraceEvent, Tracer
from darija_agent.lang.reply import ReplyStyle, enforce_script, reply_style
from darija_agent.lang.script import Script
from darija_agent.llm.base import LLMError, LLMProvider, Message, ToolCall, Usage
from darija_agent.tools import ToolContext, ToolRegistry, default_tools

FALLBACK = {
    Script.ARABIC: "سمحلي، ما قدرتش نكمّل الطلب تاعك دركا. عاود من بعد.",
    Script.ARABIZI: "Sme7li, ma9dertch nkammel talab ta3ek dorka. 3awed men ba3d.",
    Script.LATIN: "Désolé, je n'ai pas pu terminer votre demande. Réessayez plus tard.",
    Script.UNKNOWN: "Sorry, I couldn't complete that request.",
}


@dataclass
class AgentConfig:
    max_steps: int = 5
    llm_timeout: float = 90.0
    temperature: float = 0.2
    enforce_script: bool = True
    parallel_tools: bool = True


@dataclass
class ToolCallRecord:
    name: str
    arguments: dict[str, Any]
    ok: bool
    output: dict[str, Any]
    duration_ms: float


@dataclass
class AgentResult:
    reply: str
    style: ReplyStyle
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    steps: int = 0
    usage: Usage = field(default_factory=Usage)
    trace_id: str = ""
    events: list[TraceEvent] = field(default_factory=list)
    error: str | None = None
    script_converted: bool = False


class Agent:
    """A tool-calling agent with per-session memory.

    >>> agent = Agent(MockProvider())          # doctest: +SKIP
    >>> (await agent.run("chhal sa3a lmaghreb f Oran?")).reply   # doctest: +SKIP
    """

    def __init__(
        self,
        provider: LLMProvider,
        tools: ToolRegistry | None = None,
        *,
        context: ToolContext | None = None,
        memory: ConversationMemory | None = None,
        tracer: Tracer | None = None,
        config: AgentConfig | None = None,
    ) -> None:
        self.provider = provider
        self.tools = tools if tools is not None else default_tools()
        self.context = context or ToolContext()
        self.memory = memory if memory is not None else ConversationMemory()
        self.tracer = tracer or Tracer()
        self.config = config or AgentConfig()

    async def run(self, user_text: str) -> AgentResult:
        style = reply_style(user_text)
        trace_id = self.tracer.new_trace_id()
        clock = Stopwatch()
        self.tracer.emit(
            trace_id,
            0,
            "turn_start",
            {
                "user": user_text,
                "style": {
                    "script": style.script.value,
                    "language": style.language.value,
                    "code_switched": style.code_switched,
                },
                "provider": self.provider.name,
                "model": self.provider.model,
            },
        )
        system = Message.system(build_system_prompt(style, self.context.today()))
        turn: list[Message] = [Message.user(user_text)]
        result = AgentResult(reply="", style=style, trace_id=trace_id)
        specs = self.tools.specs()
        seen_calls: set[str] = set()

        for step in range(1, self.config.max_steps + 1):
            result.steps = step
            sw = Stopwatch()
            try:
                response = await asyncio.wait_for(
                    self.provider.complete(
                        [system, *self.memory.history(), *turn],
                        specs,
                        temperature=self.config.temperature,
                    ),
                    timeout=self.config.llm_timeout,
                )
            except (LLMError, TimeoutError) as exc:
                msg = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
                self.tracer.emit(trace_id, step, "error", {"error": msg}, sw.ms)
                result.error = msg
                result.reply = FALLBACK[style.script]
                break
            result.usage = result.usage + response.usage
            msg_out = response.message
            self.tracer.emit(
                trace_id,
                step,
                "llm",
                {
                    "model": response.model,
                    "finish_reason": response.finish_reason,
                    "content": msg_out.content,
                    "tool_calls": [
                        {"name": c.name, "arguments": c.arguments} for c in msg_out.tool_calls
                    ],
                    "usage": response.usage.model_dump(),
                },
                sw.ms,
            )

            if not msg_out.tool_calls:
                reply = (msg_out.content or "").strip() or FALLBACK[style.script]
                if self.config.enforce_script:
                    fixed = enforce_script(reply, style)
                    result.script_converted = fixed != reply
                    reply = fixed
                result.reply = reply
                turn.append(Message.assistant(reply))
                break

            # Loop guard: the same call with the same args twice means the model is stuck.
            signature = json.dumps(
                [(c.name, c.arguments) for c in msg_out.tool_calls],
                sort_keys=True,
                ensure_ascii=False,
            )
            if signature in seen_calls:
                self.tracer.emit(trace_id, step, "error", {"error": "repeated identical tool call"})
                result.error = "repeated identical tool call"
                result.reply = FALLBACK[style.script]
                break
            seen_calls.add(signature)

            turn.append(msg_out)
            for call, tool_msg, record in await self._run_tools(msg_out.tool_calls, trace_id, step):
                turn.append(tool_msg)
                result.tool_calls.append(record)
                del call
        else:
            result.error = f"no answer after {self.config.max_steps} steps"
            result.reply = FALLBACK[style.script]

        if not turn or turn[-1].role != "assistant" or turn[-1].tool_calls:
            turn.append(Message.assistant(result.reply))
        self.memory.add_turn(turn)
        self.tracer.emit(
            trace_id,
            result.steps,
            "final",
            {
                "reply": result.reply,
                "tools": [r.name for r in result.tool_calls],
                "script_converted": result.script_converted,
                "usage": result.usage.model_dump(),
            },
            clock.ms,
        )
        result.events = self.tracer.for_trace(trace_id)
        return result

    async def _run_tools(
        self, calls: list[ToolCall], trace_id: str, step: int
    ) -> list[tuple[ToolCall, Message, ToolCallRecord]]:
        if self.config.parallel_tools:
            results = await asyncio.gather(*(self.tools.execute(c, self.context) for c in calls))
        else:
            results = [await self.tools.execute(c, self.context) for c in calls]
        out = []
        for call, res in zip(calls, results, strict=True):
            self.tracer.emit(
                trace_id,
                step,
                "tool",
                {
                    "name": call.name,
                    "arguments": call.arguments,
                    "ok": res.ok,
                    "output": res.payload(),
                },
                res.duration_ms,
            )
            record = ToolCallRecord(
                call.name, call.arguments, res.ok, res.payload(), res.duration_ms
            )
            out.append((call, Message.tool(call, res.payload()), record))
        return out

    def reset(self) -> None:
        self.memory.clear()
