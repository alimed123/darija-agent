"""Phase 2 (not implemented yet): voice interfaces the agent is designed around.

The agent already separates *understanding* (``reply_style``) from *rendering*
(the reply text), so a voice front-end only needs two adapters:

    audio --SpeechToText--> text --Agent.run--> reply --TextToSpeech--> audio

Planned adapters: Whisper large-v3 / turbo (Groq hosts both on its free plan) or
faster-whisper locally for STT, with Arabizi output re-transliterated through
``darija_agent.lang``; and an Arabic TTS voice for replies. These protocols pin the
contract now so the web UI and CLI can add a mic button without touching the loop.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Transcript:
    text: str
    language: str | None = None  # e.g. "ar", "fr"
    confidence: float | None = None


class SpeechToText(Protocol):
    async def transcribe(self, audio: bytes, *, mime_type: str = "audio/webm") -> Transcript: ...


class TextToSpeech(Protocol):
    async def synthesize(self, text: str, *, language: str = "ar") -> bytes: ...
