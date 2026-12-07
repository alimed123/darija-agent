"""Structured tracing: every LLM call and tool call becomes a JSONL event."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.markup import escape
from rich.tree import Tree


@dataclass
class TraceEvent:
    trace_id: str
    step: int
    kind: str  # turn_start | llm | tool | final | error
    ts: str
    duration_ms: float | None = None
    data: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, default=str)


class Tracer:
    """Collects events in memory and optionally appends them to a JSONL file."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else None
        self.events: list[TraceEvent] = []
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def new_trace_id() -> str:
        return uuid.uuid4().hex[:12]

    def emit(
        self,
        trace_id: str,
        step: int,
        kind: str,
        data: dict[str, Any],
        duration_ms: float | None = None,
    ) -> TraceEvent:
        event = TraceEvent(
            trace_id=trace_id,
            step=step,
            kind=kind,
            ts=datetime.now(UTC).isoformat(timespec="milliseconds"),
            duration_ms=round(duration_ms, 2) if duration_ms is not None else None,
            data=data,
        )
        self.events.append(event)
        if self.path:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(event.to_json() + "\n")
        return event

    def for_trace(self, trace_id: str) -> list[TraceEvent]:
        return [e for e in self.events if e.trace_id == trace_id]


class Stopwatch:
    def __init__(self) -> None:
        self.start = time.perf_counter()

    @property
    def ms(self) -> float:
        return (time.perf_counter() - self.start) * 1000


def load_trace(path: str | Path) -> list[TraceEvent]:
    events = []
    for line in Path(path).read_text("utf-8").splitlines():
        if line.strip():
            events.append(TraceEvent(**json.loads(line)))
    return events


def _short(value: Any, limit: int = 160) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_trace(events: Iterable[TraceEvent], console: Console | None = None) -> Tree:
    """Pretty tree of a trace: one branch per turn, one leaf per step."""
    console = console or Console()
    root = Tree("[bold]trace[/bold]")
    branch: Tree | None = None
    for e in events:
        ms = f" [dim]{e.duration_ms:.0f} ms[/dim]" if e.duration_ms is not None else ""
        if e.kind == "turn_start" or branch is None:
            style = e.data.get("style", {})
            label = (
                f"[bold cyan]turn {e.trace_id}[/bold cyan] "
                f"[dim]script={style.get('script')} lang={style.get('language')} "
                f"provider={e.data.get('provider')}/{e.data.get('model')}[/dim]"
            )
            branch = root.add(label)
            if e.kind == "turn_start":
                branch.add(f"[green]user[/green] {escape(_short(e.data.get('user', '')))}")
                continue
        if e.kind == "llm":
            calls = e.data.get("tool_calls") or []
            if calls:
                desc = ", ".join(f"{c['name']}({_short(c['arguments'], 80)})" for c in calls)
                text = f"[magenta]llm[/magenta] → {escape(desc)}"
            else:
                text = "[magenta]llm[/magenta] → answer"
            usage = e.data.get("usage", {})
            tokens = usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)
            branch.add(f"{text}{ms} [dim]{tokens} tok[/dim]")
        elif e.kind == "tool":
            ok = "[green]ok[/green]" if e.data.get("ok") else "[red]error[/red]"
            branch.add(
                f"[yellow]tool[/yellow] {e.data.get('name')} {ok}{ms} "
                f"[dim]{escape(_short(e.data.get('output'), 120))}[/dim]"
            )
        elif e.kind == "final":
            conv = " [dim](script converted)[/dim]" if e.data.get("script_converted") else ""
            reply = escape(_short(e.data.get("reply", "")))
            branch.add(f"[bold green]reply[/bold green]{ms}{conv} {reply}")
        elif e.kind == "error":
            branch.add(f"[bold red]error[/bold red] {escape(_short(e.data.get('error', '')))}")
    return root
