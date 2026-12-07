from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from rich.console import Console

from darija_agent import Agent
from darija_agent.agent.loop import AgentConfig
from darija_agent.agent.memory import ConversationMemory
from darija_agent.agent.prompts import build_system_prompt
from darija_agent.agent.tracing import Tracer, load_trace, render_trace
from darija_agent.lang import reply_style
from darija_agent.lang.script import Script
from darija_agent.llm.base import LLMError, LLMResponse, Message, ToolCall, ToolSpec
from darija_agent.llm.mock import MockProvider
from darija_agent.tools import ToolContext
from tests.conftest import NOW


class Scripted:
    """A fake provider that replays a fixed list of assistant messages."""

    name = "scripted"
    model = "scripted-1"

    def __init__(self, *replies: Message | Exception) -> None:
        self.replies = list(replies)
        self.seen: list[list[Message]] = []

    async def complete(
        self, messages: list[Message], tools: list[ToolSpec], *, temperature: float = 0.2
    ) -> LLMResponse:
        self.seen.append(list(messages))
        nxt = self.replies.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return LLMResponse(message=nxt, model=self.model)


def call(name: str, **args: Any) -> Message:
    return Message.assistant(None, [ToolCall(id=f"c_{name}", name=name, arguments=args)])


async def test_mock_end_to_end_with_memory(ctx: ToolContext) -> None:
    agent = Agent(MockProvider(), context=ctx)
    r1 = await agent.run("wesh khoya, chhal sa3a l3cha f Oran?")
    assert r1.reply == "Adan l3cha f Oran nhar 2026-12-07 3la 19:15 inchallah."
    assert [t.name for t in r1.tool_calls] == ["prayer_times"]
    assert r1.style.script is Script.ARABIZI and r1.steps == 2 and r1.error is None
    r2 = await agent.run("w f Annaba?")
    assert "Annaba" in r2.reply and r2.tool_calls[0].arguments == {"city": "Annaba"}
    assert len(agent.memory) == 2
    kinds = [e.kind for e in r2.events]
    assert kinds == ["turn_start", "llm", "tool", "llm", "final"]
    agent.reset()
    assert len(agent.memory) == 0


async def test_arabic_reply_and_tool_parallelism(ctx: ToolContext) -> None:
    provider = Scripted(
        Message.assistant(
            None,
            [
                ToolCall(id="a", name="calculator", arguments={"expression": "2+2"}),
                ToolCall(id="b", name="wilaya_lookup", arguments={"query": "16"}),
            ],
        ),
        Message.assistant("الحساب 4 والولاية الجزائر"),
    )
    agent = Agent(provider, context=ctx)
    r = await agent.run("احسبلي 2+2 وقولي الولاية 16")
    assert r.reply == "الحساب 4 والولاية الجزائر"
    assert [t.ok for t in r.tool_calls] == [True, True]
    second_prompt = provider.seen[1]
    assert [m.role for m in second_prompt[-3:]] == ["assistant", "tool", "tool"]
    assert "Arabic script" in (second_prompt[0].content or "")


async def test_script_enforcement(ctx: ToolContext) -> None:
    agent = Agent(Scripted(Message.assistant("راني هنا")), context=ctx)
    r = await agent.run("wesh rak?")
    assert r.reply == "rani hna" and r.script_converted
    agent = Agent(
        Scripted(Message.assistant("راني هنا")),
        context=ctx,
        config=AgentConfig(enforce_script=False),
    )
    assert (await agent.run("wesh rak?")).reply == "راني هنا"


async def test_tool_error_is_fed_back(ctx: ToolContext) -> None:
    provider = Scripted(call("calculator", expression="1/0"), Message.assistant("ma9dertch"))
    r = await Agent(provider, context=ctx).run("chhal 1/0?")
    assert not r.tool_calls[0].ok
    tool_msg = provider.seen[1][-1]
    assert tool_msg.role == "tool" and "division by zero" in (tool_msg.content or "")


async def test_llm_error_gives_fallback_in_user_script(ctx: ToolContext) -> None:
    for text, script in [
        ("wesh rak?", Script.ARABIZI),
        ("واش راك؟", Script.ARABIC),
        ("Bonjour", Script.LATIN),
    ]:
        r = await Agent(Scripted(LLMError("boom")), context=ctx).run(text)
        assert r.error and "boom" in r.error
        assert r.style.script is script and r.reply


async def test_llm_timeout(ctx: ToolContext) -> None:
    class Slow(Scripted):
        async def complete(self, *a: Any, **k: Any) -> LLMResponse:
            await asyncio.sleep(1)
            raise AssertionError("unreachable")

    agent = Agent(Slow(), context=ctx, config=AgentConfig(llm_timeout=0.01))
    r = await agent.run("salam")
    assert r.error == "TimeoutError"


async def test_loop_guard_and_max_steps(ctx: ToolContext) -> None:
    same = call("calculator", expression="1+1")
    r = await Agent(Scripted(same, same), context=ctx).run("1+1")
    assert r.error == "repeated identical tool call"
    steps = [call("calculator", expression=f"{i}+1") for i in range(3)]
    r = await Agent(Scripted(*steps), context=ctx, config=AgentConfig(max_steps=3)).run("x")
    assert r.error == "no answer after 3 steps" and r.steps == 3
    # memory still holds a well-formed turn ending with an assistant message
    agent = Agent(Scripted(*steps), context=ctx, config=AgentConfig(max_steps=3))
    await agent.run("x")
    assert agent.memory.history()[-1].role == "assistant"


async def test_empty_answer_falls_back(ctx: ToolContext) -> None:
    r = await Agent(Scripted(Message.assistant("  ")), context=ctx).run("salam khoya")
    assert r.reply.startswith("Sme7li")


async def test_sequential_tools(ctx: ToolContext) -> None:
    provider = Scripted(call("calculator", expression="2*3"), Message.assistant("6"))
    agent = Agent(provider, context=ctx, config=AgentConfig(parallel_tools=False))
    assert (await agent.run("2*3")).tool_calls[0].output == {"expression": "2*3", "result": 6}


def test_system_prompt() -> None:
    prompt = build_system_prompt(reply_style("chhal sa3a?"), NOW)
    assert "Arabizi" in prompt and "2026-12-07" in prompt and "Alger" in prompt


# ------------------------------------------------------------------ memory
def turn(i: int, size: int = 10) -> list[Message]:
    return [Message.user(f"q{i}" + "x" * size), Message.assistant(f"a{i}")]


def test_memory_trims_whole_turns(tmp_path: Path) -> None:
    mem = ConversationMemory(max_turns=2)
    for i in range(4):
        mem.add_turn(turn(i))
    assert [m.content[:2] for m in mem.history() if m.content] == ["q2", "a2", "q3", "a3"]
    mem.add_turn([])
    assert len(mem) == 2
    small = ConversationMemory(max_turns=10, max_chars=50)
    for i in range(3):
        small.add_turn(turn(i, size=30))
    assert len(small) == 1  # always keeps the latest turn
    path = tmp_path / "mem.json"
    mem.save(path)
    loaded = ConversationMemory.load(path, max_turns=5)
    assert [m.content for m in loaded.history()] == [m.content for m in mem.history()]


# ------------------------------------------------------------------ tracing
async def test_jsonl_trace_and_render(tmp_path: Path, ctx: ToolContext) -> None:
    path = tmp_path / "t" / "trace.jsonl"
    agent = Agent(MockProvider(), context=ctx, tracer=Tracer(path))
    await agent.run("chhal 100 euro b dinar?")
    provider = Scripted(LLMError("rate limited"))
    await Agent(provider, context=ctx, tracer=agent.tracer).run("salam")
    events = load_trace(path)
    assert [e.kind for e in events][:5] == ["turn_start", "llm", "tool", "llm", "final"]
    assert all(json.loads(e.to_json())["trace_id"] for e in events)
    console = Console(record=True, width=120)
    console.print(render_trace(events, console))
    text = console.export_text()
    assert "convert_currency" in text and "reply" in text and "rate limited" in text
    # a trace that doesn't start with turn_start still renders
    console.print(render_trace(events[1:], console))
