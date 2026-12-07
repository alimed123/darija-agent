from __future__ import annotations

import pytest

from darija_agent.lang import reply_style
from darija_agent.llm.base import Message, ToolCall
from darija_agent.llm.mock import MockProvider
from darija_agent.llm.mock_nlu import find_city, find_currency_args, find_expression, parse
from darija_agent.llm.mock_templates import _num, _short_date, register
from darija_agent.tools import default_tools

SPECS = default_tools().specs()


@pytest.mark.parametrize(
    ("text", "intent", "args"),
    [
        ("wesh khoya, chhal sa3a l3cha f Oran?", "prayer_times", {"city": "Oran"}),
        ("وقتاش المغرب في قسنطينة؟", "prayer_times", {"city": "Constantine"}),
        ("kifach ljaw ghodwa f Bejaia?", "weather", {"city": "Béjaïa", "days": 2}),
        ("الطقس في الجزائر العاصمة", "weather", {"city": "Alger", "days": 1}),
        (
            "chhal 100 euro b dinar?",
            "convert_currency",
            {"amount": 100.0, "from_currency": "EUR", "to_currency": "DZD"},
        ),
        (
            "5000 da b l'euro chhal?",
            "convert_currency",
            {"amount": 5000.0, "from_currency": "DZD", "to_currency": "EUR"},
        ),
        (
            "convert 10 usd to eur",
            "convert_currency",
            {"amount": 10.0, "from_currency": "USD", "to_currency": "EUR"},
        ),
        (
            "taux de change aujourd'hui",
            "convert_currency",
            {"amount": 1.0, "from_currency": "EUR", "to_currency": "DZD"},
        ),
        (
            "100€ ?",
            "convert_currency",
            {"amount": 100.0, "from_currency": "EUR", "to_currency": "DZD"},
        ),
        ("wilaya 31 chkoun?", "wilaya_lookup", {"query": "31"}),
        ("code ta3 wilaya Tizi Ouzou?", "wilaya_lookup", {"query": "Tizi Ouzou"}),
        ("chhal ydir 1500*12?", "calculator", {"expression": "1500*12"}),
        ("combien font 250 plus 40", "calculator", {"expression": "250+40"}),
        ("wach men nhar lyoum f lhijri?", "date_info", {}),
        (
            "convertis 2025-03-01 en hijri",
            "date_info",
            {"date": "2025-03-01", "calendar": "gregorian"},
        ),
        ("le 01/09/1448 hijri", "date_info", {"date": "1448-09-01", "calendar": "hijri"}),
    ],
)
def test_parse(text: str, intent: str, args: dict[str, object]) -> None:
    p = parse(text)
    assert p.intent == intent and p.args == args


def test_parse_smalltalk_and_unknown() -> None:
    assert parse("salam khoya").smalltalk == "greeting"
    assert parse("sa7it").smalltalk == "thanks"
    unknown = parse("w f Annaba?")
    assert unknown.intent is None and unknown.city == "Annaba"


def test_helpers() -> None:
    assert find_city("rani f بوهران") == "Oran"
    assert find_city("nothing here") is None
    assert find_expression("no math") is None
    assert find_currency_args("20 livres en dollars", ["livres", "dollars"])["to_currency"] == "USD"
    assert _short_date("Mon, 07 Dec 2026 00:02:31 +0000") == "2026-12-07"
    assert _short_date("2026-12-07") == "2026-12-07"
    assert _num(1500.0) == "1,500" and _num(2.5) == "2.5" and _num(18000) == "18,000"
    assert register(reply_style("Hello")) == "en"
    assert register(reply_style("ما هي مواقيت الصلاة؟")) == "msa"


async def test_mock_tool_call_then_answer() -> None:
    m = MockProvider()
    first = await m.complete([Message.user("chhal sa3a lmaghreb f Oran?")], SPECS)
    call = first.message.tool_calls[0]
    assert call.name == "prayer_times" and first.finish_reason == "tool_calls"
    tool_msg = Message.tool(
        call,
        {
            "city": "Oran",
            "city_ar": "وهران",
            "date": "2026-12-07",
            "timings": {
                "Fajr": "1",
                "Sunrise": "2",
                "Dhuhr": "3",
                "Asr": "4",
                "Maghrib": "17:49",
                "Isha": "6",
            },
        },
    )
    second = await m.complete(
        [Message.user("chhal sa3a lmaghreb f Oran?"), first.message, tool_msg], SPECS
    )
    assert second.message.content is not None and "17:49" in second.message.content
    assert m.calls == 2


async def test_mock_tool_errors_and_unknown_tools() -> None:
    m = MockProvider()
    call = ToolCall(id="1", name="weather")
    for payload, expect in [({"error": "boom"}, "boom"), ("not json", "not json")]:
        msgs = [
            Message.user("météo à Oran ?"),
            Message.assistant(None, [call]),
            Message.tool(call, payload),
        ]
        out = await m.complete(msgs, SPECS)
        assert expect in (out.message.content or "")
    other = ToolCall(id="2", name="custom_tool")
    out = await m.complete(
        [Message.user("x"), Message.assistant(None, [other]), Message.tool(other, {"a": 1})], SPECS
    )
    assert out.message.content == '{"a": 1}'
    # intent known but tool not offered -> plain answer
    out = await m.complete([Message.user("chhal 100 euro?")], [])
    assert not out.message.tool_calls


async def test_mock_memory_follow_up() -> None:
    m = MockProvider()
    history = [
        Message.user("kifach ljaw f Oran?"),
        Message.assistant(
            None, [ToolCall(id="1", name="weather", arguments={"city": "Oran", "days": 1})]
        ),
        Message.assistant("ok"),
    ]
    out = await m.complete([*history, Message.user("w ghodwa f Annaba?")], SPECS)
    assert out.message.tool_calls[0].arguments == {"city": "Annaba", "days": 2}
    # previous tool without a city -> no reuse
    calc = [
        Message.user("1+1"),
        Message.assistant(
            None, [ToolCall(id="1", name="calculator", arguments={"expression": "1+1"})]
        ),
    ]
    out = await m.complete([*calc, Message.user("w f Annaba?")], SPECS)
    assert not out.message.tool_calls
