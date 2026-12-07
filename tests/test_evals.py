from __future__ import annotations

from pathlib import Path

import pytest

from darija_agent.evals.runner import (
    EvalCase,
    arg_matches,
    comparison_markdown,
    load_cases,
    load_results,
    numbers_in,
    run_suite,
    score,
    suite_markdown,
    write_report,
    write_results,
)
from darija_agent.llm.mock import MockProvider
from darija_agent.tools import FixtureHttp
from tests.conftest import FIXTURES, ROOT

CASES = ROOT / "evals" / "cases.yaml"


def test_cases_file_is_well_formed() -> None:
    cases = load_cases(CASES)
    assert len(cases) >= 35
    cats = {c.category for c in cases}
    assert {
        "prayer",
        "weather",
        "currency",
        "wilaya",
        "date",
        "calculator",
        "no_tool",
        "memory",
    } <= cats
    scripts = {c.expect["script"] for c in cases}
    assert scripts == {"arabic", "arabizi", "latin"}


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    p = tmp_path / "c.yaml"
    p.write_text("- {id: a, category: x, prompt: p, expect: {}}\n" * 2)
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(p)


@pytest.mark.parametrize(
    ("key", "expected", "actual", "ok"),
    [
        ("city", "Oran", "Wahran", True),
        ("city", "Oran", "وهران", True),
        ("city", "Oran", "Annaba", False),
        ("city", "Atlantis", "atlantis", True),
        ("city", "Oran", None, False),
        ("query", "31", "31", True),
        ("query", "7", "07", True),
        ("query", "Tizi Ouzou", "tizi-ouzou", True),
        ("from_currency", "EUR", "euro", True),
        ("from_currency", "EUR", "bitcoins", False),
        ("amount", 100, "100", True),
        ("amount", 100, "abc", False),
        ("date", "2027-02-08", "2027-02-08", True),
        ("calendar", "hijri", "Hijri", True),
    ],
)
def test_arg_matches(key: str, expected: object, actual: object, ok: bool) -> None:
    assert arg_matches(key, expected, actual) is ok


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("15,009.27 DZD", 15009.27),
        ("15 009,27 DA", 15009.27),
        ("15.009,27", 15009.27),
        ("= 18000", 18000),
        ("18.000 dinars", 18000),
        ("2,5 kg", 2.5),
        ("١٢٠٠", 1200),
        ("100 EUR = 15009.27 DZD", 15009.27),
    ],
)
def test_numbers_in(text: str, number: float) -> None:
    assert number in numbers_in(text)


def test_score() -> None:
    case = EvalCase(
        "x",
        "c",
        "p",
        {
            "tool": "weather",
            "args": {"city": "Oran"},
            "script": "arabizi",
            "contains_any": ["19:15"],
            "numbers": [12],
        },
    )
    calls = [{"name": "weather", "arguments": {"city": "Wahran"}}]
    checks = score(case, "Ljaw f Oran 12°C 3la 19:15", calls)
    assert checks == {"tool": True, "args": True, "script": True, "grounded": True}
    checks = score(case, "Il fait 13 degrés", [])
    assert checks["tool"] is False and checks["args"] is False and checks["grounded"] is False
    no_tool = EvalCase("y", "c", "p", {"tool": None})
    assert score(no_tool, "hi", [])["tool"] is True


async def test_mock_suite_and_report(tmp_path: Path) -> None:
    cases = load_cases(CASES)
    seen: list[str] = []
    suite = await run_suite(
        cases,
        MockProvider(),
        lambda: FixtureHttp(FIXTURES),
        concurrency=4,
        on_result=lambda r: seen.append(r.id),
    )
    assert len(seen) == len(cases)
    assert suite.pass_rate == 1.0, [c.id for c in suite.cases if not c.passed]
    assert suite.check_rate("tool") == 1.0
    md = suite_markdown(suite)
    assert "pass rate **100%**" in md and "| memory |" in md
    path = write_results(suite, tmp_path / "results")
    assert path.name == "mock__mock-darija-rules.json"
    loaded = load_results(tmp_path / "results")
    assert loaded[0].pass_rate == suite.pass_rate
    report = tmp_path / "REPORT.md"
    write_report(loaded, report, len(cases))
    assert "| mock | `mock-darija-rules` | **100%**" in report.read_text()


def test_failure_rendering() -> None:
    from darija_agent.evals.runner import CaseResult, SuiteResult

    bad = CaseResult(
        "id1",
        "cat",
        "p",
        "a|b",
        [],
        {"tool": False, "args": None, "script": True, "grounded": None},
        False,
        1.0,
        0,
    )
    err = CaseResult(
        "id2",
        "cat",
        "p",
        "",
        [],
        dict.fromkeys(("tool", "args", "script", "grounded")),
        False,
        1.0,
        0,
        "boom",
    )
    s = SuiteResult("p", "m", "now", [bad, err])
    md = suite_markdown(s)
    assert "`id1` | tool | a\\|b" in md and "boom" in md
    assert s.check_rate("args") is None
    assert "—" in comparison_markdown([s])
    empty = SuiteResult("p", "m", "now", [])
    assert empty.pass_rate == 0 and empty.avg_latency_ms == 0
