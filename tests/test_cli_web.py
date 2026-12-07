from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from darija_agent.cli import app
from darija_agent.llm.mock import MockProvider
from darija_agent.tools import FixtureHttp, ToolContext
from darija_agent.web.app import create_app
from tests.conftest import FIXTURES, NOW, ROOT

runner = CliRunner()


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "OPENAI_API_KEY",
        "DARIJA_PROVIDER",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("darija_agent.tools.base._now", lambda: NOW)
    monkeypatch.setattr("darija_agent.tools.base.LiveHttp", lambda: FixtureHttp(FIXTURES))


def test_analyze() -> None:
    res = runner.invoke(app, ["analyze", "3andi rendez-vous ghodwa"])
    assert res.exit_code == 0 and "arabizi" in res.output and "عندي" in res.output
    res = runner.invoke(app, ["analyze", "واش راك"])
    assert "→ arabizi" in res.output


def test_tools_and_providers() -> None:
    res = runner.invoke(app, ["tools"])
    assert res.exit_code == 0 and "prayer_times" in res.output
    res = runner.invoke(app, ["providers"])
    assert res.exit_code == 0 and "gemini" in res.output and "GEMINI_API_KEY" in res.output


def test_ask_with_trace(tmp_path: Path) -> None:
    trace = tmp_path / "t.jsonl"
    res = runner.invoke(app, ["ask", "chhal 100 euro b dinar?", "--trace-file", str(trace)])
    assert res.exit_code == 0, res.output
    assert "convert_currency" in res.output and "DZD" in res.output
    res = runner.invoke(app, ["trace", str(trace)])
    assert res.exit_code == 0 and "convert_currency" in res.output
    res = runner.invoke(app, ["ask", "واش راك", "--no-trace"])
    assert res.exit_code == 0


def test_bad_provider() -> None:
    res = runner.invoke(app, ["ask", "salam", "-p", "gemini"])
    assert res.exit_code == 2 and "GEMINI_API_KEY" in res.output


def test_chat_session(tmp_path: Path) -> None:
    script = "\n".join(["salam", "/trace", "wilaya 31 chkoun?", "/reset", "", "/quit"]) + "\n"
    res = runner.invoke(app, ["chat", "--trace-file", str(tmp_path / "c.jsonl")], input=script)
    assert res.exit_code == 0, res.output
    assert "Oran" in res.output and "memory cleared" in res.output and "trace on" in res.output
    res = runner.invoke(app, ["chat", "--trace-file", str(tmp_path / "d.jsonl")], input="")
    assert res.exit_code == 0


def test_eval_command(tmp_path: Path) -> None:
    args = [
        "eval",
        "--cases",
        str(ROOT / "evals/cases.yaml"),
        "--fixtures",
        str(FIXTURES),
        "--results-dir",
        str(tmp_path / "r"),
        "--report",
        str(tmp_path / "R.md"),
        "--min-pass",
        "0.9",
    ]
    res = runner.invoke(app, args)
    assert res.exit_code == 0, res.output
    assert "100%" in res.output and (tmp_path / "R.md").exists()
    res = runner.invoke(app, [*args, "--only", "calc", "--min-pass", "1.1"])
    assert res.exit_code == 1


def test_web_app() -> None:
    ctx = ToolContext(http=FixtureHttp(FIXTURES), clock=lambda: NOW)
    client = TestClient(create_app(MockProvider, context_factory=lambda: ctx))
    assert client.get("/api/health").json() == {"ok": True}
    info = client.get("/api/info").json()
    assert info["mock"] and "weather" in info["tools"]
    page = client.get("/")
    assert page.status_code == 200 and "وكيل الدارجة" in page.text
    r = client.post("/api/chat", json={"message": "الجو كيفاش في قسنطينة ليوم؟"}).json()
    assert r["rtl"] and r["script"] == "arabic" and r["tools"][0]["name"] == "weather"
    assert [e["kind"] for e in r["trace"]][-1] == "final"
    sid = r["session_id"]
    r2 = client.post("/api/chat", json={"message": "وفي سطيف؟", "session_id": sid}).json()
    assert r2["tools"][0]["arguments"]["city"] == "Sétif"
    assert client.post("/api/reset", json={"session_id": sid}).json() == {"ok": True}
    assert client.post("/api/reset", json={"session_id": "nope"}).status_code == 404
    assert client.post("/api/chat", json={"message": ""}).status_code == 422


def test_web_session_eviction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("darija_agent.web.app.MAX_SESSIONS", 2)
    client = TestClient(create_app(MockProvider))
    ids = [
        client.post("/api/chat", json={"message": "salam"}).json()["session_id"] for _ in range(3)
    ]
    assert client.post("/api/reset", json={"session_id": ids[0]}).status_code == 404
    assert client.post("/api/reset", json={"session_id": ids[2]}).status_code == 200
