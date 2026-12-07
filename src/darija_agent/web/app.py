"""FastAPI app: JSON chat API + a dependency-free HTML/JS chat page."""

from __future__ import annotations

import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import asdict
from importlib.resources import files
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from darija_agent.agent.loop import Agent
from darija_agent.agent.tracing import Tracer
from darija_agent.lang.script import Script
from darija_agent.llm.base import LLMProvider
from darija_agent.tools import ToolContext, default_tools

MAX_SESSIONS = 500


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(None, max_length=64)


class ResetRequest(BaseModel):
    session_id: str = Field(max_length=64)


def create_app(
    provider_factory: Callable[[], LLMProvider],
    *,
    context_factory: Callable[[], ToolContext] = ToolContext,
) -> FastAPI:
    app = FastAPI(title="darija-agent", version="0.1.0", docs_url="/api/docs")
    sessions: OrderedDict[str, Agent] = OrderedDict()
    provider = provider_factory()
    tools = default_tools()

    def session(session_id: str | None) -> tuple[str, Agent]:
        sid = session_id or uuid.uuid4().hex
        agent = sessions.get(sid)
        if agent is None:
            agent = Agent(provider, tools, context=context_factory(), tracer=Tracer())
            sessions[sid] = agent
            while len(sessions) > MAX_SESSIONS:
                sessions.popitem(last=False)
        sessions.move_to_end(sid)
        return sid, agent

    @app.get("/", response_class=HTMLResponse)
    async def index() -> str:
        return files("darija_agent.web").joinpath("static/index.html").read_text("utf-8")

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"ok": True}

    @app.get("/api/info")
    async def info() -> dict[str, Any]:
        return {
            "provider": provider.name,
            "model": provider.model,
            "tools": tools.names(),
            "mock": provider.name == "mock",
        }

    @app.post("/api/chat")
    async def chat(req: ChatRequest) -> dict[str, Any]:
        sid, agent = session(req.session_id)
        result = await agent.run(req.message.strip())
        agent.tracer.events.clear()  # keep memory bounded; events are returned below
        return {
            "session_id": sid,
            "reply": result.reply,
            "script": result.style.script.value,
            "language": result.style.language.value,
            "rtl": result.style.script is Script.ARABIC,
            "tools": [
                {
                    "name": t.name,
                    "arguments": t.arguments,
                    "ok": t.ok,
                    "duration_ms": round(t.duration_ms, 1),
                }
                for t in result.tool_calls
            ],
            "trace": [asdict(e) for e in result.events],
            "error": result.error,
        }

    @app.post("/api/reset")
    async def reset(req: ResetRequest) -> dict[str, Any]:
        agent = sessions.get(req.session_id)
        if agent is None:
            raise HTTPException(404, "unknown session")
        agent.reset()
        return {"ok": True}

    return app


def app_from_env() -> FastAPI:  # pragma: no cover - used by uvicorn in Docker
    from darija_agent.llm.factory import provider_from_env

    return create_app(provider_from_env)
