"""Command-line interface: chat, one-shot ask, trace viewer, language analyzer, evals, web."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Annotated, Literal

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from darija_agent.agent.loop import Agent, AgentResult
from darija_agent.agent.tracing import Tracer, load_trace, render_trace
from darija_agent.lang import (
    detect_script,
    dominant_language,
    normalize,
    reply_style,
    segment,
    to_arabizi,
    transliterate,
)
from darija_agent.lang.script import Script
from darija_agent.llm.base import LLMProvider
from darija_agent.llm.factory import PRESETS, ProviderConfigError, provider_from_env
from darija_agent.tools import FixtureHttp, LiveHttp, default_tools

app = typer.Typer(
    help="Darija agent: an Algerian-Arabic tool-calling assistant.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()

ProviderOpt = Annotated[
    str | None, typer.Option("--provider", "-p", help="mock, gemini, groq, openrouter, ollama...")
]
ModelOpt = Annotated[str | None, typer.Option("--model", "-m", help="Override the model id.")]


def _provider(name: str | None, model: str | None) -> LLMProvider:
    try:
        return provider_from_env(name=name, model=model)
    except ProviderConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from exc


def _print_result(result: AgentResult, show_trace: bool) -> None:
    if show_trace:
        console.print(render_trace(result.events, console))
    justify: Literal["right", "left"] = "right" if result.style.script is Script.ARABIC else "left"
    tools = ", ".join(t.name for t in result.tool_calls) or "no tools"
    console.print(
        Panel(
            result.reply,
            title="[bold green]darija-agent[/bold green]",
            subtitle=f"[dim]{tools} · {result.style.script.value}[/dim]",
            title_align="left",
            subtitle_align="right",
        ),
        justify=justify,
    )


@app.command()
def ask(
    text: Annotated[str, typer.Argument(help="Your message, in any script.")],
    provider: ProviderOpt = None,
    model: ModelOpt = None,
    trace: Annotated[bool, typer.Option("--trace/--no-trace", help="Show each step.")] = True,
    trace_file: Annotated[Path | None, typer.Option(help="Append JSONL trace here.")] = None,
) -> None:
    """Ask one question and print the answer (with its trace)."""
    agent = Agent(_provider(provider, model), tracer=Tracer(trace_file))
    result = asyncio.run(agent.run(text))
    _print_result(result, trace)


@app.command()
def chat(
    provider: ProviderOpt = None,
    model: ModelOpt = None,
    trace: Annotated[bool, typer.Option("--trace/--no-trace")] = False,
    trace_file: Annotated[Path, typer.Option(help="JSONL trace file.")] = Path(
        ".darija-agent/trace.jsonl"
    ),
) -> None:
    """Interactive chat. Commands: /trace toggles step view, /reset clears memory, /quit."""
    prov = _provider(provider, model)
    agent = Agent(prov, tracer=Tracer(trace_file))
    console.print(
        Panel.fit(
            f"[bold]Darija Agent[/bold] · {prov.name}/{prov.model}\n"
            "Ktb b darja, b l3arbiya wla b français. [dim]/trace /reset /quit[/dim]",
            border_style="green",
        )
    )
    show = trace
    while True:
        try:
            text = console.input("[bold cyan]nta ›[/bold cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text in ("/quit", "/exit", "/q"):
            break
        if text == "/trace":
            show = not show
            console.print(f"[dim]trace {'on' if show else 'off'}[/dim]")
            continue
        if text == "/reset":
            agent.reset()
            console.print("[dim]memory cleared[/dim]")
            continue
        result = asyncio.run(agent.run(text))
        _print_result(result, show)
    console.print(f"[dim]trace saved to {trace_file}[/dim]")


@app.command("trace")
def trace_cmd(path: Annotated[Path, typer.Argument(help="JSONL trace file.")]) -> None:
    """Pretty-print a JSONL trace."""
    console.print(render_trace(load_trace(path), console))


@app.command()
def analyze(text: Annotated[str, typer.Argument(help="Text to analyze.")]) -> None:
    """Show what the language layer sees: script, languages, normalization, transliteration."""
    info = detect_script(text)
    style = reply_style(text)
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_row(
        "[bold]script",
        f"{info.script.value} (arabic {info.arabic_ratio:.0%}, "
        f"latin {info.latin_ratio:.0%}, arabizi tokens {info.arabizi_tokens})",
    )
    table.add_row("[bold]dominant", dominant_language(text).value)
    table.add_row("[bold]segments", " | ".join(f"{s.lang.value}: {s.text}" for s in segment(text)))
    table.add_row("[bold]normalized", normalize(text))
    if info.script is Script.ARABIZI:
        table.add_row("[bold]→ arabic", transliterate(text))
    elif info.script is Script.ARABIC:
        table.add_row("[bold]→ arabizi", to_arabizi(text))
    table.add_row(
        "[bold]reply as",
        f"{style.script.value} / {style.language.value}"
        f"{' (code-switched)' if style.code_switched else ''}",
    )
    console.print(Panel(table, title="language layer", title_align="left"))


@app.command()
def tools() -> None:
    """List the agent's tools and their argument schemas."""
    table = Table("tool", "arguments", "description")
    for spec in default_tools().specs():
        args = ", ".join(spec.parameters.get("properties", {}))
        table.add_row(f"[bold]{spec.name}", args, spec.description)
    console.print(table)


@app.command()
def providers() -> None:
    """Show provider presets, their default models, and which keys are set."""
    table = Table("provider", "free", "default model", "key", "status")
    table.add_row("mock", "yes", "mock-darija-rules", "—", "[green]ready")
    for name, p in PRESETS.items():
        if name == "custom":
            continue
        ready = p.key_env is None or bool(os.environ.get(p.key_env))
        table.add_row(
            name,
            "yes" if p.free else "no",
            p.default_model,
            p.key_env or "none",
            "[green]ready" if ready else f"[dim]set {p.key_env} ({p.key_url or 'n/a'})",
        )
    console.print(table)


@app.command("eval")
def eval_cmd(
    provider: ProviderOpt = None,
    model: ModelOpt = None,
    cases: Annotated[Path, typer.Option(help="Eval set.")] = Path("evals/cases.yaml"),
    fixtures: Annotated[Path, typer.Option(help="Recorded HTTP fixtures.")] = Path("fixtures/http"),
    live_tools: Annotated[bool, typer.Option(help="Call real APIs instead of fixtures.")] = False,
    results_dir: Annotated[Path, typer.Option(help="Where per-provider JSON goes.")] = Path(
        "evals/results"
    ),
    report: Annotated[Path, typer.Option(help="Markdown report comparing all results.")] = Path(
        "evals/REPORT.md"
    ),
    only: Annotated[str | None, typer.Option(help="Run cases whose id contains this.")] = None,
    concurrency: Annotated[int, typer.Option(min=1)] = 1,
    min_pass: Annotated[float, typer.Option(help="Exit 1 below this pass rate (0-1).")] = 0.0,
) -> None:
    """Run the eval set against a provider and update the markdown report."""
    from darija_agent.evals.runner import (
        load_cases,
        load_results,
        run_suite,
        write_report,
        write_results,
    )

    prov = _provider(provider, model)
    all_cases = load_cases(cases)
    selected = [c for c in all_cases if only is None or only in c.id]

    def on_result(r: object) -> None:
        from darija_agent.evals.runner import CaseResult

        assert isinstance(r, CaseResult)
        mark = "[green]✓[/green]" if r.passed else "[red]✗[/red]"
        bad = ",".join(k for k, v in r.checks.items() if v is False)
        console.print(f"{mark} {r.id:<38} {r.latency_ms:>7.0f} ms  [red]{bad}[/red]")

    def http_factory() -> FixtureHttp | LiveHttp:
        return LiveHttp() if live_tools else FixtureHttp(fixtures)

    suite = asyncio.run(
        run_suite(selected, prov, http_factory, concurrency=concurrency, on_result=on_result)
    )
    if only is None:
        write_results(suite, results_dir)
        write_report(load_results(results_dir), report, len(all_cases))
        console.print(f"[dim]report → {report}[/dim]")
    console.print(
        f"[bold]{prov.name}/{prov.model}: {suite.pass_rate:.0%} "
        f"({sum(c.passed for c in suite.cases)}/{len(suite.cases)})"
    )
    if suite.pass_rate < min_pass:
        raise typer.Exit(1)


@app.command()
def serve(
    host: str = "127.0.0.1",
    port: Annotated[int, typer.Option(envvar="PORT")] = 8000,
    provider: ProviderOpt = None,
    model: ModelOpt = None,
) -> None:
    """Run the web UI (needs the `web` extra: pip install 'darija-agent[web]')."""
    try:
        import uvicorn

        from darija_agent.web.app import create_app
    except ImportError as exc:  # pragma: no cover - depends on extras
        console.print("[red]Install the web extra: pip install 'darija-agent[web]'[/red]")
        raise typer.Exit(2) from exc
    prov = _provider(provider, model)
    uvicorn.run(create_app(lambda: prov), host=host, port=port)


if __name__ == "__main__":  # pragma: no cover
    app()
