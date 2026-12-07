"""Tool abstraction: pydantic-typed arguments, JSON-schema specs, timeouts, structured errors."""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ValidationError

from darija_agent.llm.base import ToolCall, ToolSpec
from darija_agent.tools.http import HttpError, JsonHttp, LiveHttp

ALGIERS = ZoneInfo("Africa/Algiers")


def _now() -> datetime:
    return datetime.now(ALGIERS)


@dataclass
class ToolContext:
    """Dependencies injected into every tool (makes them testable)."""

    # Lambdas so module-level names are looked up at construction time (patchable in tests).
    http: JsonHttp = field(default_factory=lambda: LiveHttp())
    clock: Callable[[], datetime] = field(default_factory=lambda: _now)

    def today(self) -> datetime:
        return self.clock()


class ToolError(RuntimeError):
    """A tool failed in an expected way; the message is shown to the model."""


class Tool[ArgsT: BaseModel](ABC):
    name: ClassVar[str]
    description: ClassVar[str]
    Args: type[ArgsT]

    def spec(self) -> ToolSpec:
        schema = self.Args.model_json_schema()
        return ToolSpec(name=self.name, description=self.description, parameters=_clean(schema))

    @abstractmethod
    async def run(self, args: ArgsT, ctx: ToolContext) -> dict[str, Any]:
        """Execute the tool and return a JSON-serialisable result."""


def _strip_titles(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _strip_titles(v) for k, v in node.items() if k != "title"}
    if isinstance(node, list):
        return [_strip_titles(v) for v in node]
    return node


def _clean(schema: dict[str, Any]) -> dict[str, Any]:
    """Strip pydantic noise (titles) so schemas stay small in the prompt."""
    out: dict[str, Any] = _strip_titles(schema)
    out.setdefault("type", "object")
    out.setdefault("properties", {})
    return out


@dataclass(frozen=True, slots=True)
class ToolResult:
    call: ToolCall
    ok: bool
    output: dict[str, Any]
    duration_ms: float

    def payload(self) -> dict[str, Any]:
        return self.output if self.ok else {"error": self.output.get("error", "unknown error")}


class ToolRegistry:
    def __init__(self, tools: Iterable[Tool[Any]] = (), *, timeout: float = 15.0) -> None:
        self._tools: dict[str, Tool[Any]] = {}
        self.timeout = timeout
        for tool in tools:
            self.register(tool)

    def register(self, tool: Tool[Any]) -> None:
        if tool.name in self._tools:
            raise ValueError(f"duplicate tool name {tool.name!r}")
        self._tools[tool.name] = tool

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)

    def names(self) -> list[str]:
        return list(self._tools)

    def specs(self) -> list[ToolSpec]:
        return [t.spec() for t in self._tools.values()]

    async def execute(self, call: ToolCall, ctx: ToolContext) -> ToolResult:
        start = time.perf_counter()

        def done(ok: bool, output: dict[str, Any]) -> ToolResult:
            return ToolResult(call, ok, output, (time.perf_counter() - start) * 1000)

        tool = self._tools.get(call.name)
        if tool is None:
            return done(False, {"error": f"unknown tool {call.name!r}; available: {self.names()}"})
        if call.raw_arguments is not None:
            return done(
                False, {"error": f"arguments are not valid JSON: {call.raw_arguments[:200]}"}
            )
        try:
            args = tool.Args.model_validate(call.arguments)
        except ValidationError as exc:
            errors = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'args'}: {e['msg']}" for e in exc.errors()
            )
            return done(False, {"error": f"invalid arguments: {errors}"})
        try:
            output = await asyncio.wait_for(tool.run(args, ctx), timeout=self.timeout)
        except TimeoutError:
            return done(False, {"error": f"tool {call.name} timed out after {self.timeout}s"})
        except (ToolError, HttpError) as exc:
            return done(False, {"error": str(exc)})
        except Exception as exc:
            return done(False, {"error": f"{type(exc).__name__}: {exc}"})
        return done(True, output)
