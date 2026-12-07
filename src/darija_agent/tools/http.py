"""HTTP access for tools, with record/replay fixtures so tests and evals run offline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol

import httpx


class HttpError(RuntimeError):
    pass


class JsonHttp(Protocol):
    async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any: ...


def _canonical(params: dict[str, Any] | None) -> dict[str, str]:
    return {k: str(v) for k, v in sorted((params or {}).items())}


class LiveHttp:
    """Real network access via httpx with a per-request timeout and one retry."""

    def __init__(self, timeout: float = 10.0, retries: int = 1) -> None:
        self.timeout = timeout
        self.retries = retries

    async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        last: Exception | None = None
        async with httpx.AsyncClient(
            timeout=self.timeout, headers={"User-Agent": "darija-agent/0.1"}
        ) as client:
            for _ in range(self.retries + 1):
                try:
                    resp = await client.get(url, params=_canonical(params))
                    if resp.status_code >= 500:
                        last = HttpError(f"HTTP {resp.status_code} from {url}")
                        continue
                    if resp.status_code >= 400:
                        raise HttpError(f"HTTP {resp.status_code} from {url}: {resp.text[:200]}")
                    return resp.json()
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last = exc
        raise HttpError(f"request to {url} failed: {last!r}")


class FixtureHttp:
    """Replays responses recorded in ``<dir>/*.json`` (lists of {url, params, response}).

    Unknown requests raise :class:`HttpError`, so a test can never hit the network
    by accident.
    """

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self._table: dict[tuple[str, str], Any] = {}
        self.requests: list[tuple[str, dict[str, str]]] = []
        for file in sorted(self.directory.glob("*.json")):
            for entry in json.loads(file.read_text(encoding="utf-8")):
                key = (entry["url"], json.dumps(_canonical(entry.get("params")), sort_keys=True))
                self._table[key] = entry["response"]

    async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        canon = _canonical(params)
        self.requests.append((url, canon))
        key = (url, json.dumps(canon, sort_keys=True))
        if key not in self._table:
            raise HttpError(f"no fixture for GET {url} {canon}")
        response = self._table[key]
        if isinstance(response, dict) and "__error__" in response:
            raise HttpError(str(response["__error__"]))
        return response


class RecordingHttp:
    """Wraps :class:`LiveHttp` and appends every exchange to a fixture file."""

    def __init__(self, path: str | Path, inner: JsonHttp | None = None) -> None:
        self.path = Path(path)
        self.inner = inner or LiveHttp()

    async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        data = await self.inner.get_json(url, params)
        entries = json.loads(self.path.read_text("utf-8")) if self.path.exists() else []
        entry = {"url": url, "params": _canonical(params), "response": data}
        if entry not in entries:
            entries.append(entry)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(entries, ensure_ascii=False, indent=1), "utf-8")
        return data
