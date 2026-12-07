"""Eval runner: score any provider on tool choice, arguments, reply script and grounding."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from darija_agent.agent.loop import Agent, AgentConfig
from darija_agent.lang.normalize import fold_latin, normalize
from darija_agent.lang.script import detect_script
from darija_agent.llm.base import LLMProvider
from darija_agent.tools import ToolContext, default_tools
from darija_agent.tools.base import ALGIERS
from darija_agent.tools.currency import currency_code
from darija_agent.tools.geo import find_wilaya, fuzzy_wilayas
from darija_agent.tools.http import FixtureHttp, JsonHttp

FROZEN_NOW = datetime(2026, 12, 7, 12, 0, tzinfo=ALGIERS)
CHECKS = ("tool", "args", "script", "grounded")


@dataclass
class EvalCase:
    id: str
    category: str
    prompt: str
    expect: dict[str, Any]
    history: list[str] = field(default_factory=list)


@dataclass
class CaseResult:
    id: str
    category: str
    prompt: str
    reply: str
    tool_calls: list[dict[str, Any]]
    checks: dict[str, bool | None]
    passed: bool
    latency_ms: float
    tokens: int
    error: str | None = None


@dataclass
class SuiteResult:
    provider: str
    model: str
    started_at: str
    cases: list[CaseResult]

    @property
    def pass_rate(self) -> float:
        return sum(c.passed for c in self.cases) / len(self.cases) if self.cases else 0.0

    def check_rate(self, name: str) -> float | None:
        vals = [c.checks.get(name) for c in self.cases if c.checks.get(name) is not None]
        return sum(bool(v) for v in vals) / len(vals) if vals else None

    def by_category(self) -> dict[str, tuple[int, int]]:
        agg: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for c in self.cases:
            agg[c.category][0] += int(c.passed)
            agg[c.category][1] += 1
        return {k: (v[0], v[1]) for k, v in sorted(agg.items())}

    @property
    def avg_latency_ms(self) -> float:
        return sum(c.latency_ms for c in self.cases) / len(self.cases) if self.cases else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "started_at": self.started_at,
            "cases": [asdict(c) for c in self.cases],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SuiteResult:
        return cls(
            provider=data["provider"],
            model=data["model"],
            started_at=data["started_at"],
            cases=[CaseResult(**c) for c in data["cases"]],
        )


def load_cases(path: str | Path) -> list[EvalCase]:
    raw = yaml.safe_load(Path(path).read_text("utf-8"))
    cases = [EvalCase(**item) for item in raw]
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case ids in eval set")
    return cases


# ---------------------------------------------------------------- argument matching
def _same_place(expected: Any, actual: Any) -> bool:
    def code(v: Any) -> int | None:
        w = find_wilaya(str(v))
        if w is None:
            close = fuzzy_wilayas(str(v), n=1)
            w = close[0] if close else None
        return w.code if w else None

    e, a = code(expected), code(actual)
    if e is not None and a is not None:
        return e == a
    return fold_latin(normalize(str(expected))) == fold_latin(normalize(str(actual)))


def arg_matches(key: str, expected: Any, actual: Any) -> bool:
    if actual is None:
        return False
    if key == "city":
        return _same_place(expected, actual)
    if key == "query":
        if str(expected).isdigit():
            return str(actual).strip().lstrip("0") == str(expected).lstrip("0")
        return _same_place(expected, actual)
    if key.endswith("_currency"):
        try:
            return currency_code(str(actual)) == currency_code(str(expected))
        except ValueError:
            return False
    if isinstance(expected, int | float) and not isinstance(expected, bool):
        try:
            return abs(float(actual) - float(expected)) < 1e-6
        except (TypeError, ValueError):
            return False
    return fold_latin(str(expected)) == fold_latin(str(actual))


_NUM = re.compile(r"\d[\d\s\u00a0\u202f,.]*\d|\d")


def numbers_in(text: str) -> list[float]:
    """Parse numbers written as 15009.27, 15,009.27, 15 009,27 or 15.009,27."""
    out: list[float] = []
    for raw in _NUM.findall(text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))):
        for chunk in re.split(r"\s(?=\d{4,})", raw):  # don't glue unrelated numbers
            s = re.sub(r"[\s\u00a0\u202f]", "", chunk)
            if "," in s and "." in s:
                dec = "," if s.rfind(",") > s.rfind(".") else "."
                s = s.replace("." if dec == "," else ",", "").replace(",", ".")
            elif "," in s:
                s = (
                    s.replace(",", "")
                    if re.fullmatch(r"\d{1,3}(,\d{3})+", s)
                    else s.replace(",", ".")
                )
            elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
                s = s.replace(".", "")
            try:
                out.append(float(s))
            except ValueError:
                continue
    return out


def score(case: EvalCase, reply: str, calls: list[dict[str, Any]]) -> dict[str, bool | None]:
    exp = case.expect
    names = [c["name"] for c in calls]
    checks: dict[str, bool | None] = dict.fromkeys(CHECKS)
    want_tool = exp.get("tool")
    if want_tool is None:
        checks["tool"] = not calls
    else:
        checks["tool"] = want_tool in names
        if exp.get("args"):
            candidates = [c["arguments"] for c in calls if c["name"] == want_tool]
            checks["args"] = any(
                all(arg_matches(k, v, args.get(k)) for k, v in exp["args"].items())
                for args in candidates
            )
    if exp.get("script"):
        checks["script"] = detect_script(reply).script.value == exp["script"]
    grounding: list[bool] = []
    if exp.get("contains_any"):
        folded = fold_latin(normalize(reply))
        grounding.append(
            any(s in reply or fold_latin(normalize(s)) in folded for s in exp["contains_any"])
        )
    if exp.get("numbers"):
        found = numbers_in(reply)
        grounding.append(
            all(any(abs(f - n) <= max(abs(n) * 0.005, 0.01) for f in found) for n in exp["numbers"])
        )
    if grounding:
        checks["grounded"] = all(grounding)
    return checks


# ---------------------------------------------------------------- running
def fixture_context(fixtures: str | Path) -> ToolContext:
    return ToolContext(http=FixtureHttp(fixtures), clock=lambda: FROZEN_NOW)


async def run_case(
    case: EvalCase,
    provider: LLMProvider,
    http: JsonHttp,
) -> CaseResult:
    ctx = ToolContext(http=http, clock=lambda: FROZEN_NOW)
    agent = Agent(provider, default_tools(), context=ctx, config=AgentConfig(max_steps=5))
    for turn in case.history:
        await agent.run(turn)
    start = time.perf_counter()
    result = await agent.run(case.prompt)
    latency = (time.perf_counter() - start) * 1000
    calls = [{"name": r.name, "arguments": r.arguments, "ok": r.ok} for r in result.tool_calls]
    checks = score(case, result.reply, calls)
    passed = result.error is None and all(v for v in checks.values() if v is not None)
    return CaseResult(
        id=case.id,
        category=case.category,
        prompt=case.prompt,
        reply=result.reply,
        tool_calls=calls,
        checks=checks,
        passed=passed,
        latency_ms=round(latency, 1),
        tokens=result.usage.total_tokens,
        error=result.error,
    )


async def run_suite(
    cases: list[EvalCase],
    provider: LLMProvider,
    http_factory: Callable[[], JsonHttp],
    *,
    concurrency: int = 1,
    on_result: Callable[[CaseResult], None] | None = None,
) -> SuiteResult:
    sem = asyncio.Semaphore(concurrency)
    started = datetime.now(ALGIERS).isoformat(timespec="seconds")

    async def one(case: EvalCase) -> CaseResult:
        async with sem:
            res = await run_case(case, provider, http_factory())
            if on_result:
                on_result(res)
            return res

    results = await asyncio.gather(*(one(c) for c in cases))
    return SuiteResult(provider.name, provider.model, started, list(results))


# ---------------------------------------------------------------- reporting
def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def suite_markdown(suite: SuiteResult) -> str:
    n = len(suite.cases)
    lines = [
        f"## {suite.provider} / `{suite.model}`",
        "",
        f"Run {suite.started_at} · {n} cases · pass rate **{_pct(suite.pass_rate)}** "
        f"({sum(c.passed for c in suite.cases)}/{n}) · avg latency {suite.avg_latency_ms:.0f} ms",
        "",
        "| Check | Score |",
        "|---|---|",
    ]
    labels = {
        "tool": "Right tool",
        "args": "Right arguments",
        "script": "Reply in user's script",
        "grounded": "Grounded in tool output",
    }
    for name in CHECKS:
        lines.append(f"| {labels[name]} | {_pct(suite.check_rate(name))} |")
    lines += ["", "| Category | Passed |", "|---|---|"]
    for cat, (ok, total) in suite.by_category().items():
        lines.append(f"| {cat} | {ok}/{total} |")
    failures = [c for c in suite.cases if not c.passed]
    if failures:
        lines += [
            "",
            "<details><summary>Failures</summary>",
            "",
            "| Case | Failed checks | Reply |",
            "|---|---|---|",
        ]
        for c in failures:
            bad = ", ".join(k for k, v in c.checks.items() if v is False) or (c.error or "?")
            reply = c.reply.replace("|", "\\|").replace("\n", " ")[:120]
            lines.append(f"| `{c.id}` | {bad} | {reply} |")
        lines += ["", "</details>"]
    return "\n".join(lines) + "\n"


def comparison_markdown(suites: list[SuiteResult]) -> str:
    lines = [
        "| Provider | Model | Pass | Tool | Args | Script | Grounded | Avg latency |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in sorted(suites, key=lambda s: (s.provider != "mock", -s.pass_rate)):
        lines.append(
            f"| {s.provider} | `{s.model}` | **{_pct(s.pass_rate)}** "
            f"| {_pct(s.check_rate('tool'))} "
            f"| {_pct(s.check_rate('args'))} | {_pct(s.check_rate('script'))} "
            f"| {_pct(s.check_rate('grounded'))} | {s.avg_latency_ms:.0f} ms |"
        )
    return "\n".join(lines) + "\n"


def write_results(suite: SuiteResult, results_dir: str | Path) -> Path:
    d = Path(results_dir)
    d.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{suite.provider}__{suite.model}")
    path = d / f"{safe}.json"
    path.write_text(json.dumps(suite.to_dict(), ensure_ascii=False, indent=1), "utf-8")
    return path


def load_results(results_dir: str | Path) -> list[SuiteResult]:
    return [
        SuiteResult.from_dict(json.loads(p.read_text("utf-8")))
        for p in sorted(Path(results_dir).glob("*.json"))
    ]


def write_report(suites: list[SuiteResult], path: str | Path, n_cases: int) -> None:
    body = [
        "# Eval report",
        "",
        f"{n_cases} cases in `evals/cases.yaml` (Darija in Arabic script and Arabizi, MSA, "
        "French, English, code-switched, multi-turn). Network tools replay recorded fixtures "
        "and the clock is frozen, so every provider sees identical tool outputs.",
        "",
        "The **mock** row is a deterministic rule-based baseline that proves the harness "
        "and the agent loop end to end; it is not a language model, and its rules were "
        "written alongside this set, so its score says nothing about generalisation.",
        "",
        comparison_markdown(suites),
    ]
    body += [suite_markdown(s) for s in suites]
    Path(path).write_text("\n".join(body), "utf-8")
