"""OpenAI-compatible Chat Completions client (OpenAI, Groq, OpenRouter, Ollama, vLLM...)."""

from __future__ import annotations

import asyncio
import json
import random
import re
import time
from typing import Any

import httpx

from darija_agent.llm.base import (
    LLMError,
    LLMResponse,
    Message,
    RetryableLLMError,
    ToolCall,
    ToolSpec,
    Usage,
)

_RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class OpenAICompatProvider:
    """Minimal async client for ``POST {base_url}/chat/completions`` with tool calling.

    Retries transient failures (429/5xx/timeouts) with exponential backoff and
    jitter, honouring ``Retry-After`` when the server sends it.
    """

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        backoff_base: float = 0.5,
        max_backoff: float = 60.0,
        requests_per_minute: float | None = None,
        extra_headers: dict[str, str] | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.max_backoff = max_backoff
        self._min_interval = 60.0 / requests_per_minute if requests_per_minute else 0.0
        self._last_request = 0.0
        self._lock = asyncio.Lock()
        self.retries_used = 0
        headers = {"Content-Type": "application/json", **(extra_headers or {})}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._headers = headers
        self._timeout = timeout
        self._client = client

    def __repr__(self) -> str:  # never leak the key
        return f"OpenAICompatProvider(name={self.name!r}, model={self.model!r})"

    async def complete(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        *,
        temperature: float = 0.2,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.to_openai() for m in messages],
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = [t.to_openai() for t in tools]
            payload["tool_choice"] = "auto"

        attempt = 0
        while True:
            try:
                data = await self._post(payload)
                return self._parse(data)
            except RetryableLLMError as exc:
                if attempt >= self.max_retries:
                    raise
                delay = exc.retry_after or self.backoff_base * (2**attempt)
                delay = min(delay, self.max_backoff)
                self.retries_used += 1
                await asyncio.sleep(delay + random.uniform(0, self.backoff_base / 2))
                attempt += 1

    async def _throttle(self) -> None:
        """Client-side pacing so free tiers (e.g. 10-30 RPM) aren't hammered into 429s."""
        if not self._min_interval:
            return
        async with self._lock:
            wait = self._last_request + self._min_interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request = time.monotonic()

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        await self._throttle()
        url = f"{self.base_url}/chat/completions"
        client = self._client or httpx.AsyncClient(timeout=self._timeout)
        try:
            resp = await client.post(url, json=payload, headers=self._headers)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise RetryableLLMError(f"{self.name}: transport error: {exc!r}") from exc
        finally:
            if self._client is None:
                await client.aclose()
        if resp.status_code in _RETRY_STATUS:
            raise RetryableLLMError(
                f"{self.name}: HTTP {resp.status_code}",
                _retry_after(resp.headers) or _retry_hint(resp.text),
            )
        if resp.status_code >= 400:
            raise LLMError(f"{self.name}: HTTP {resp.status_code}: {resp.text[:300]}")
        try:
            body: dict[str, Any] = resp.json()
        except json.JSONDecodeError as exc:
            raise RetryableLLMError(f"{self.name}: invalid JSON response") from exc
        return body

    def _parse(self, data: dict[str, Any]) -> LLMResponse:
        try:
            choice = data["choices"][0]
            msg = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{self.name}: unexpected response shape: {str(data)[:200]}") from exc
        calls: list[ToolCall] = []
        for i, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function", {})
            raw = fn.get("arguments") or "{}"
            extra = {k: v for k, v in tc.items() if k not in {"id", "type", "function", "index"}}
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
                if not isinstance(args, dict):
                    raise ValueError("arguments must be an object")
                calls.append(
                    ToolCall(
                        id=tc.get("id") or f"call_{i}",
                        name=fn.get("name", ""),
                        arguments=args,
                        extra=extra,
                    )
                )
            except (ValueError, TypeError):
                calls.append(
                    ToolCall(
                        id=tc.get("id") or f"call_{i}",
                        name=fn.get("name", ""),
                        raw_arguments=str(raw),
                        extra=extra,
                    )
                )
        usage = data.get("usage") or {}
        return LLMResponse(
            message=Message.assistant(msg.get("content"), calls),
            model=data.get("model", self.model),
            usage=Usage(
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
            ),
            finish_reason=choice.get("finish_reason"),
        )


def _retry_after(headers: httpx.Headers) -> float | None:
    value = headers.get("retry-after")
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


_RETRY_HINT = re.compile(r'(?:retryDelay"?\s*:\s*"|retry in\s+)(\d+(?:\.\d+)?)\s*s', re.I)


def _retry_hint(body: str) -> float | None:
    """Gemini puts the wait in the error body ("retryDelay": "17s" / "Please retry in 17.2s")."""
    m = _RETRY_HINT.search(body or "")
    return float(m.group(1)) if m else None
