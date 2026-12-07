from __future__ import annotations

import asyncio
from typing import Any, ClassVar

import pytest
from pydantic import BaseModel

from darija_agent.data import load_fx_fallback, load_wilayas
from darija_agent.llm.base import ToolCall
from darija_agent.tools import (
    FixtureHttp,
    HttpError,
    Tool,
    ToolContext,
    ToolRegistry,
    default_tools,
)
from darija_agent.tools.calculator import evaluate
from darija_agent.tools.currency import currency_code
from darija_agent.tools.geo import find_wilaya, fuzzy_wilayas, resolve_place


async def run(ctx: ToolContext, name: str, **args: Any) -> tuple[bool, dict[str, Any]]:
    res = await default_tools().execute(ToolCall(id="t", name=name, arguments=args), ctx)
    return res.ok, res.output


def test_dataset_has_58_wilayas_with_unique_codes() -> None:
    ws = load_wilayas()
    assert len(ws) == 58
    assert [w.code for w in ws] == list(range(1, 59))
    for w in ws:
        assert 18 < w.latitude < 38 and -9 < w.longitude < 12, w.name
        assert w.name_ar


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ("16", 16),
        (31, 31),
        ("07", 7),
        ("Oran", 31),
        ("وهران", 31),
        ("Wahran", 31),
        ("9sentina", 25),
        ("قسنطينة", 25),
        ("Bejaia", 6),
        ("béjaïa", 6),
        ("الشلف", 2),
        ("شلف", 2),
        ("wilaya de Sétif", 19),
        ("ولاية تلمسان", 13),
        ("tizi-ouzou", 15),
        ("El Meniaa", 58),
    ],
)
def test_find_wilaya(query: str | int, code: int) -> None:
    w = find_wilaya(query)
    assert w is not None and w.code == code


def test_find_wilaya_unknown_and_fuzzy() -> None:
    assert find_wilaya("Paris") is None
    assert find_wilaya("99") is None
    assert fuzzy_wilayas("Tlemsene")[0].code == 13
    assert fuzzy_wilayas("Costantine")[0].code == 25


async def test_resolve_place_geocoding_fallback(ctx: ToolContext) -> None:
    place = await resolve_place("Bou Saada", ctx)
    assert place.wilaya_code is None and place.name.startswith("Bou Sa")


async def test_resolve_place_errors(ctx: ToolContext) -> None:
    ok, out = await run(ctx, "weather", city="   ")
    assert not ok and "empty" in out["error"]


async def test_prayer_times(ctx: ToolContext) -> None:
    ok, out = await run(ctx, "prayer_times", city="وهران")
    assert ok
    assert out["city"] == "Oran" and out["date"] == "2026-12-07"
    assert set(out["timings"]) == {"Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha"}
    assert out["timings"]["Isha"] == "19:15"
    assert "1448" in out["hijri_date"]


async def test_prayer_times_bad_date(ctx: ToolContext) -> None:
    ok, out = await run(ctx, "prayer_times", city="Oran", date="07/12/2026")
    assert not ok and "invalid arguments" in out["error"]


async def test_prayer_times_missing_fixture_is_an_error(ctx: ToolContext) -> None:
    ok, out = await run(ctx, "prayer_times", city="Oran", date="2030-01-01")
    assert not ok and "no fixture" in out["error"]


async def test_weather(ctx: ToolContext) -> None:
    ok, out = await run(ctx, "weather", city="Constantine", days=2)
    assert ok and out["city_ar"] == "قسنطينة"
    assert len(out["daily"]) == 2
    cond = out["current"]["conditions"]
    assert set(cond) == {"en", "fr", "ar", "arabizi"}


def test_weather_codes_have_all_languages() -> None:
    from darija_agent.tools.weather import WMO, describe

    assert all(len(v) == 4 for v in WMO.values())
    assert describe(12345)["en"] == "unknown"


async def test_currency_live_fixture(ctx: ToolContext) -> None:
    ok, out = await run(ctx, "convert_currency", amount=100, from_currency="euro")
    assert ok and out["from"] == "EUR" and out["to"] == "DZD"
    assert not out["offline"]
    assert out["result"] == pytest.approx(100 * out["rate"], rel=1e-4)


async def test_currency_offline_fallback() -> None:
    class Down:
        async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
            raise HttpError("network down")

    ctx = ToolContext(http=Down())
    ok, out = await run(ctx, "convert_currency", amount=10, from_currency="EUR")
    assert ok and out["offline"]
    fx = load_fx_fallback()
    assert out["rate"] == pytest.approx(1 / fx["rates"]["EUR"], rel=1e-4)
    ok, out = await run(ctx, "convert_currency", amount=10, from_currency="EUR", to_currency="USD")
    assert ok and out["rate"] == pytest.approx(fx["rates"]["USD"] / fx["rates"]["EUR"], rel=1e-4)
    ok, out = await run(ctx, "convert_currency", amount=1, from_currency="XAU")
    assert not ok and "no offline rate" in out["error"]


async def test_currency_api_error_payload_falls_back() -> None:
    class Bad:
        async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
            return {"result": "error", "error-type": "unsupported-code"}

    ok, out = await run(ToolContext(http=Bad()), "convert_currency", from_currency="USD")
    assert ok and out["offline"]


async def test_currency_unknown_target() -> None:
    class Few:
        async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
            return {"result": "success", "rates": {"DZD": 150.0}}

    ok, out = await run(
        ToolContext(http=Few()), "convert_currency", from_currency="EUR", to_currency="JPY"
    )
    assert not ok and "no rate" in out["error"]


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("eur", "EUR"),
        ("Euro", "EUR"),
        ("€", "EUR"),
        ("da", "DZD"),
        ("دينار", "DZD"),
        ("dollars", "USD"),
        ("usd", "USD"),
        ("livre", "GBP"),
    ],
)
def test_currency_code(raw: str, code: str) -> None:
    assert currency_code(raw) == code


def test_currency_code_rejects_garbage() -> None:
    with pytest.raises(ValueError, match="unknown currency"):
        currency_code("bitcoins")


async def test_wilaya_lookup(ctx: ToolContext) -> None:
    ok, out = await run(ctx, "wilaya_lookup", query="58")
    assert ok and out["found"] and out["wilaya"]["name"] == "El Meniaa"
    ok, out = await run(ctx, "wilaya_lookup", query="Tlemsene")
    assert ok and not out["found"] and out["suggestions"][0]["code"] == 13


async def test_date_today(ctx: ToolContext) -> None:
    ok, out = await run(ctx, "date_info")
    assert ok and out["is_today"] and out["gregorian"] == "2026-12-07"
    assert out["hijri"] == "1448-06-27"
    assert out["weekday"] == {"en": "Monday", "fr": "lundi", "ar": "الاثنين"}


async def test_date_conversions(ctx: ToolContext) -> None:
    ok, out = await run(ctx, "date_info", date="1448-09-01", calendar="hijri")
    assert ok and out["hijri"] == "1448-09-01" and out["gregorian"].startswith("2027-02")
    ok, out = await run(ctx, "date_info", date="2025-03-01")
    assert ok and out["hijri"].startswith("1446-09")
    ok, out = await run(ctx, "date_info", date="1200-01-01")
    assert not ok and "out-of-range" in out["error"]


@pytest.mark.parametrize(
    ("expr", "value"),
    [
        ("1500*12", 18000),
        ("(250+40)/3", 96.666667),
        ("15% * 8000", 1200),
        ("2^10", 1024),
        ("3 x 4", 12),
        ("2,5*2", 5),
        ("sqrt(16)", 4),
        ("-5 + 2", -3),
        ("7 // 2", 3),
        ("7 % 4", 3),
        ("round(2.567, 1)", 2.6),
        ("٣×٤", 12),
        ("pi*0", 0),
    ],
)
async def test_calculator(ctx: ToolContext, expr: str, value: float) -> None:
    ok, out = await run(ctx, "calculator", expression=expr)
    assert ok and out["result"] == pytest.approx(value)


@pytest.mark.parametrize(
    ("expr", "msg"),
    [
        ("1/0", "division by zero"),
        ("2**1000", "exponent too large"),
        ("__import__('os')", "unsupported"),
        ("1 +", "cannot parse"),
        ("sqrt(-1)", "math error"),
        ("1e308*10", "not a finite"),
        ("abs(x=1)", "unsupported"),
    ],
)
async def test_calculator_rejects(ctx: ToolContext, expr: str, msg: str) -> None:
    ok, out = await run(ctx, "calculator", expression=expr)
    assert not ok and msg in out["error"]


def test_evaluate_direct() -> None:
    assert evaluate("max(1, 9, 3)") == 9


# ------------------------------------------------------------------ registry mechanics
class _SlowArgs(BaseModel):
    delay: float = 1.0


class SlowTool(Tool[_SlowArgs]):
    name: ClassVar[str] = "slow"
    description: ClassVar[str] = "sleeps"
    Args = _SlowArgs

    async def run(self, args: _SlowArgs, ctx: ToolContext) -> dict[str, Any]:
        await asyncio.sleep(args.delay)
        return {"slept": args.delay}


class BuggyTool(Tool[_SlowArgs]):
    name: ClassVar[str] = "buggy"
    description: ClassVar[str] = "raises"
    Args = _SlowArgs

    async def run(self, args: _SlowArgs, ctx: ToolContext) -> dict[str, Any]:
        raise KeyError("boom")


async def test_registry_timeout_unknown_invalid_and_crash() -> None:
    reg = ToolRegistry([SlowTool(), BuggyTool()], timeout=0.05)
    ctx = ToolContext()
    res = await reg.execute(ToolCall(id="1", name="slow", arguments={"delay": 1}), ctx)
    assert not res.ok and "timed out" in res.payload()["error"]
    res = await reg.execute(ToolCall(id="2", name="nope"), ctx)
    assert "unknown tool" in res.payload()["error"]
    res = await reg.execute(ToolCall(id="3", name="slow", arguments={"delay": "x"}), ctx)
    assert "invalid arguments" in res.payload()["error"]
    res = await reg.execute(ToolCall(id="4", name="slow", raw_arguments="{oops"), ctx)
    assert "not valid JSON" in res.payload()["error"]
    res = await reg.execute(ToolCall(id="5", name="buggy"), ctx)
    assert "KeyError" in res.payload()["error"]
    res = await reg.execute(ToolCall(id="6", name="slow", arguments={"delay": 0}), ctx)
    assert res.ok and res.payload() == {"slept": 0}


def test_registry_basics() -> None:
    reg = default_tools()
    assert len(reg) == 6 and "weather" in reg
    with pytest.raises(ValueError, match="duplicate"):
        reg.register(SlowTool()) or reg.register(SlowTool())
    spec = next(s for s in reg.specs() if s.name == "weather")
    assert spec.parameters["type"] == "object"
    assert "title" not in str(spec.parameters)
    assert spec.to_openai()["function"]["name"] == "weather"


async def test_fixture_http_records_requests(http: FixtureHttp) -> None:
    with pytest.raises(HttpError):
        await http.get_json("https://example.invalid/x")
    assert http.requests[-1][0] == "https://example.invalid/x"
