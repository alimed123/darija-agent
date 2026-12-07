from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from darija_agent.tools.http import FixtureHttp, HttpError, LiveHttp, RecordingHttp
from darija_agent.voice import SpeechToText, TextToSpeech, Transcript


@pytest.fixture
def transport(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    seen: list[httpx.Request] = []
    state = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        state["n"] += 1
        path = req.url.path
        if path == "/flaky" and state["n"] == 1:
            return httpx.Response(502)
        if path == "/flaky-net" and state["n"] == 1:
            raise httpx.ConnectTimeout("slow")
        if path == "/missing":
            return httpx.Response(404, text="nope")
        if path == "/down":
            return httpx.Response(503)
        return httpx.Response(200, json={"path": path, "q": dict(req.url.params)})

    real = httpx.AsyncClient

    def factory(**kw: Any) -> httpx.AsyncClient:
        return real(transport=httpx.MockTransport(handler), headers=kw.get("headers"))

    monkeypatch.setattr("darija_agent.tools.http.httpx.AsyncClient", factory)
    return seen


async def test_live_http(transport: list[httpx.Request]) -> None:
    http = LiveHttp(retries=1)
    assert await http.get_json("https://api.test/ok", {"b": 2, "a": 1}) == {
        "path": "/ok",
        "q": {"a": "1", "b": "2"},
    }
    assert transport[0].headers["user-agent"].startswith("darija-agent")


@pytest.mark.parametrize("path", ["/flaky", "/flaky-net"])
async def test_live_http_retries(transport: list[httpx.Request], path: str) -> None:
    assert (await LiveHttp(retries=1).get_json(f"https://api.test{path}"))["path"] == path


async def test_live_http_errors(transport: list[httpx.Request]) -> None:
    with pytest.raises(HttpError, match="404"):
        await LiveHttp().get_json("https://api.test/missing")
    with pytest.raises(HttpError, match="failed"):
        await LiveHttp(retries=1).get_json("https://api.test/down")


async def test_recording_then_replay(tmp_path: Path, transport: list[httpx.Request]) -> None:
    rec = RecordingHttp(tmp_path / "fx" / "a.json")
    await rec.get_json("https://api.test/ok", {"x": 1})
    await rec.get_json("https://api.test/ok", {"x": 1})  # deduplicated
    entries = json.loads((tmp_path / "fx" / "a.json").read_text())
    assert len(entries) == 1 and entries[0]["params"] == {"x": "1"}
    replay = FixtureHttp(tmp_path / "fx")
    assert (await replay.get_json("https://api.test/ok", {"x": 1}))["path"] == "/ok"


async def test_fixture_error_entries(tmp_path: Path) -> None:
    (tmp_path / "e.json").write_text(
        json.dumps(
            [{"url": "https://e", "params": {}, "response": {"__error__": "simulated outage"}}]
        )
    )
    with pytest.raises(HttpError, match="simulated outage"):
        await FixtureHttp(tmp_path).get_json("https://e")


def test_voice_contracts_are_protocols() -> None:
    class Echo:
        async def transcribe(self, audio: bytes, *, mime_type: str = "audio/webm") -> Transcript:
            return Transcript(audio.decode(), "ar", 1.0)

        async def synthesize(self, text: str, *, language: str = "ar") -> bytes:
            return text.encode()

    stt: SpeechToText = Echo()
    tts: TextToSpeech = Echo()
    assert stt and tts and Transcript("x").language is None
