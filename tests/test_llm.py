from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from darija_agent.llm.base import (
    LLMError,
    LLMProvider,
    Message,
    RetryableLLMError,
    ToolCall,
    ToolSpec,
    Usage,
)
from darija_agent.llm.factory import (
    FREE_PROVIDERS,
    PRESETS,
    ProviderConfigError,
    detect_provider_name,
    provider_from_env,
)
from darija_agent.llm.mock import MockProvider
from darija_agent.llm.openai_compat import OpenAICompatProvider, _retry_hint

SPEC = ToolSpec(name="weather", description="d", parameters={"type": "object", "properties": {}})


def completion(message: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        "model": "m",
        "choices": [{"message": message, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        **extra,
    }


def make(handler: Any, **kw: Any) -> OpenAICompatProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatProvider(
        name="t",
        base_url="https://x.test/v1/",
        model="m",
        api_key="sk-secret",
        client=client,
        backoff_base=0.001,
        **kw,
    )


async def test_request_shape_and_parsing() -> None:
    seen: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(
            200,
            json=completion(
                {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "c1",
                            "function": {"name": "weather", "arguments": '{"city": "Oran"}'},
                        },
                        {"function": {"name": "weather", "arguments": "{bad json"}},
                        {"id": "c3", "function": {"name": "weather", "arguments": "[1]"}},
                    ],
                }
            ),
        )

    p = make(handler)
    msgs = [
        Message.system("s"),
        Message.user("u"),
        Message.assistant(None, [ToolCall(id="a", name="weather", arguments={"city": "X"})]),
        Message.tool(ToolCall(id="a", name="weather"), {"ok": 1}),
    ]
    resp = await p.complete(msgs, [SPEC], temperature=0.1)
    assert seen["url"] == "https://x.test/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-secret"
    body = seen["body"]
    assert body["tools"][0]["function"]["name"] == "weather" and body["tool_choice"] == "auto"
    assert body["messages"][2]["tool_calls"][0]["function"]["arguments"] == '{"city": "X"}'
    assert body["messages"][3] == {
        "role": "tool",
        "content": '{"ok": 1}',
        "tool_call_id": "a",
        "name": "weather",
    }
    calls = resp.message.tool_calls
    assert calls[0].arguments == {"city": "Oran"}
    assert calls[1].raw_arguments == "{bad json" and calls[1].id == "call_1"
    assert calls[1].to_openai()["function"]["arguments"] == "{bad json"
    assert calls[2].raw_arguments == "[1]"
    assert resp.usage.total_tokens == 15
    assert "sk-secret" not in repr(p)


async def test_tool_call_extra_fields_are_echoed() -> None:
    """Gemini requires thought_signature (in extra_content) to be sent back with the tool call."""

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=completion(
                {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "c1",
                            "type": "function",
                            "function": {"name": "weather", "arguments": '{"city": "Oran"}'},
                            "extra_content": {"google": {"thought_signature": "sig-abc"}},
                        }
                    ],
                }
            ),
        )

    resp = await make(handler).complete([Message.user("x")], [SPEC])
    tc = resp.message.tool_calls[0]
    assert tc.extra == {"extra_content": {"google": {"thought_signature": "sig-abc"}}}
    echoed = tc.to_openai()
    assert echoed["extra_content"] == {"google": {"thought_signature": "sig-abc"}}
    assert echoed["function"]["name"] == "weather"


async def test_no_tools_omits_tool_fields() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert "tools" not in json.loads(req.content)
        return httpx.Response(200, json=completion({"content": "salam"}))

    resp = await make(handler).complete([Message.user("hi")], [])
    assert resp.message.content == "salam" and resp.finish_reason == "stop"


async def test_retries_on_429_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "0"}, text="slow down")
        if calls["n"] == 2:
            return httpx.Response(503, text='{"error": {"details": [{"retryDelay": "0s"}]}}')
        return httpx.Response(200, json=completion({"content": "ok"}))

    p = make(handler, max_retries=3)
    resp = await p.complete([Message.user("x")], [])
    assert resp.message.content == "ok" and calls["n"] == 3 and p.retries_used == 2


async def test_retries_exhausted() -> None:
    p = make(lambda req: httpx.Response(429, text="quota"), max_retries=1)
    with pytest.raises(RetryableLLMError):
        await p.complete([Message.user("x")], [])


async def test_transport_errors_are_retryable() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with pytest.raises(RetryableLLMError, match="transport"):
        await make(handler, max_retries=0).complete([Message.user("x")], [])


async def test_client_errors_and_bad_shapes() -> None:
    with pytest.raises(LLMError, match="401"):
        await make(lambda r: httpx.Response(401, text="bad key")).complete([Message.user("x")], [])
    with pytest.raises(LLMError, match="unexpected response"):
        await make(lambda r: httpx.Response(200, json={"choices": []})).complete(
            [Message.user("x")], []
        )
    with pytest.raises(RetryableLLMError, match="invalid JSON"):
        await make(lambda r: httpx.Response(200, text="<html>"), max_retries=0).complete(
            [Message.user("x")], []
        )


async def test_own_client_and_throttle(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without an injected client the provider opens/closes its own; RPM pacing sleeps."""
    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    monkeypatch.setattr("darija_agent.llm.openai_compat.asyncio.sleep", fake_sleep)
    transport = httpx.MockTransport(
        lambda r: httpx.Response(200, json=completion({"content": "k"}))
    )
    real_client = httpx.AsyncClient

    def factory(**kw: Any) -> httpx.AsyncClient:
        return real_client(transport=transport)

    monkeypatch.setattr("darija_agent.llm.openai_compat.httpx.AsyncClient", factory)
    p = OpenAICompatProvider(name="t", base_url="https://x", model="m", requests_per_minute=60)
    await p.complete([Message.user("a")], [])
    await p.complete([Message.user("b")], [])
    assert sleeps and 0 < sleeps[0] <= 1.0


def test_retry_hint_parsing() -> None:
    assert _retry_hint('"retryDelay": "17s"') == 17.0
    assert _retry_hint("Please retry in 2.5s.") == 2.5
    assert _retry_hint("nothing") is None


def test_message_helpers() -> None:
    assert Message.system("s").to_openai() == {"role": "system", "content": "s"}
    tm = Message.tool(ToolCall(id="1", name="n"), "raw")
    assert tm.content == "raw"
    assert (Usage(prompt_tokens=1) + Usage(completion_tokens=2)).total_tokens == 3


# ------------------------------------------------------------------ factory
def test_detect_provider_prefers_free_keys() -> None:
    assert detect_provider_name({}) == "mock"
    assert detect_provider_name({"OPENAI_API_KEY": "x", "GROQ_API_KEY": "y"}) == "groq"
    assert detect_provider_name({"OPENAI_API_KEY": "x", "GEMINI_API_KEY": "y"}) == "gemini"
    assert detect_provider_name({"OPENROUTER_API_KEY": "x"}) == "openrouter"
    assert detect_provider_name({"DARIJA_PROVIDER": "Ollama"}) == "ollama"
    assert detect_provider_name({"DARIJA_PROVIDER": "auto", "GROQ_API_KEY": "k"}) == "groq"


def test_presets_free_first() -> None:
    assert FREE_PROVIDERS[0] == "gemini"
    assert PRESETS["gemini"].base_url.startswith("https://generativelanguage.googleapis.com")
    assert PRESETS["openrouter"].default_model.endswith(":free")
    assert set(FREE_PROVIDERS) == {"gemini", "groq", "openrouter", "ollama"}


def test_provider_from_env_variants() -> None:
    assert isinstance(provider_from_env({}), MockProvider)
    p = provider_from_env({"GEMINI_API_KEY": "k"})
    assert isinstance(p, OpenAICompatProvider)
    assert p.name == "gemini" and p.model == PRESETS["gemini"].default_model
    assert p.max_retries == 5 and p._min_interval == pytest.approx(6.0)
    p = provider_from_env(
        {"GROQ_API_KEY": "k", "DARIJA_MODEL": "openai/gpt-oss-20b", "DARIJA_RPM": "0"}
    )
    assert isinstance(p, OpenAICompatProvider)
    assert p.model == "openai/gpt-oss-20b" and p._min_interval == 0
    p = provider_from_env({"OPENROUTER_API_KEY": "k"})
    assert isinstance(p, OpenAICompatProvider) and "X-Title" in p._headers
    p = provider_from_env({"DARIJA_PROVIDER": "ollama", "OLLAMA_HOST": "http://gpu:11434"})
    assert isinstance(p, OpenAICompatProvider) and p.base_url == "http://gpu:11434/v1"
    assert "Authorization" not in p._headers
    p = provider_from_env(
        {"DARIJA_PROVIDER": "custom", "DARIJA_BASE_URL": "http://h/v1", "DARIJA_MODEL": "x"}
    )
    assert isinstance(p, OpenAICompatProvider) and p.base_url == "http://h/v1"
    p = provider_from_env({"OPENAI_API_KEY": "k"}, name="openai", model="gpt-x")
    assert isinstance(p, OpenAICompatProvider) and p.max_retries == 3 and p.model == "gpt-x"


@pytest.mark.parametrize(
    ("env", "msg"),
    [
        ({"DARIJA_PROVIDER": "nope"}, "unknown provider"),
        ({"DARIJA_PROVIDER": "gemini"}, "aistudio.google.com"),
        ({"DARIJA_PROVIDER": "custom"}, "DARIJA_BASE_URL"),
        ({"DARIJA_PROVIDER": "custom", "DARIJA_BASE_URL": "http://h"}, "DARIJA_MODEL"),
    ],
)
def test_provider_config_errors(env: dict[str, str], msg: str) -> None:
    with pytest.raises(ProviderConfigError, match=msg):
        provider_from_env(env)


def test_providers_satisfy_protocol() -> None:
    assert isinstance(MockProvider(), LLMProvider)
    assert isinstance(provider_from_env({"GROQ_API_KEY": "k"}), LLMProvider)
