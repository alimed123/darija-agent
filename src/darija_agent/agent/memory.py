"""Conversation memory: whole turns, trimmed oldest-first to a message/char budget."""

from __future__ import annotations

import json
from pathlib import Path

from darija_agent.llm.base import Message


class ConversationMemory:
    """Stores past turns (user message, tool exchanges, final answer).

    Trimming always drops *whole* turns so an assistant ``tool_calls`` message is
    never separated from its ``tool`` results - providers reject such histories.
    """

    def __init__(self, max_turns: int = 8, max_chars: int = 12_000) -> None:
        self.max_turns = max_turns
        self.max_chars = max_chars
        self._turns: list[list[Message]] = []

    def __len__(self) -> int:
        return len(self._turns)

    def add_turn(self, messages: list[Message]) -> None:
        if messages:
            self._turns.append(list(messages))
            self._trim()

    def history(self) -> list[Message]:
        return [m for turn in self._turns for m in turn]

    def clear(self) -> None:
        self._turns.clear()

    def _trim(self) -> None:
        while len(self._turns) > self.max_turns:
            self._turns.pop(0)
        while len(self._turns) > 1 and self._chars() > self.max_chars:
            self._turns.pop(0)

    def _chars(self) -> int:
        return sum(len(m.content or "") + 40 * len(m.tool_calls) for m in self.history())

    def save(self, path: str | Path) -> None:
        data = [[m.model_dump(exclude_none=True) for m in turn] for turn in self._turns]
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")

    @classmethod
    def load(cls, path: str | Path, **kwargs: int) -> ConversationMemory:
        mem = cls(**kwargs)
        for turn in json.loads(Path(path).read_text("utf-8")):
            mem.add_turn([Message.model_validate(m) for m in turn])
        return mem
