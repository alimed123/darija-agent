"""Record live HTTP responses for the eval set and tests (run manually, needs network).

    uv run python scripts/record_fixtures.py

Writes fixtures/http/*.json. Requests are keyed by URL + params, so any provider
calling the tools with equivalent arguments (e.g. "Algiers" vs "Alger") replays the
same recorded response.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from darija_agent.evals.runner import FROZEN_NOW, load_cases
from darija_agent.llm.base import ToolCall
from darija_agent.tools import RecordingHttp, ToolContext, default_tools

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "fixtures" / "http"


async def main() -> None:
    reg = default_tools(timeout=30)
    cases = load_cases(ROOT / "evals" / "cases.yaml")
    cities: set[str] = {"Alger"}
    for c in cases:
        city = (c.expect.get("args") or {}).get("city")
        if city:
            cities.add(city)
    cities |= {"Oran", "Annaba", "Sétif"}  # history turns of memory cases
    jobs: list[tuple[str, str, dict[str, object]]] = []
    for city in sorted(cities):
        jobs.append(("prayer", "prayer_times", {"city": city}))
        for days in (1, 2, 3):
            jobs.append(("weather", "weather", {"city": city, "days": days}))
    for base in ("EUR", "USD", "DZD", "GBP", "SAR", "CAD"):
        jobs.append(
            (
                "fx",
                "convert_currency",
                {"from_currency": base, "to_currency": "DZD" if base != "DZD" else "EUR"},
            )
        )
    jobs.append(("geocoding", "weather", {"city": "Bou Saada"}))
    for fname, tool, args in jobs:
        ctx = ToolContext(http=RecordingHttp(OUT / f"{fname}.json"), clock=lambda: FROZEN_NOW)
        res = await reg.execute(ToolCall(id="rec", name=tool, arguments=args), ctx)
        print(f"{tool:18} {args} -> {'ok' if res.ok else res.output}")


if __name__ == "__main__":
    asyncio.run(main())
