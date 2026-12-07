# Contributing

Thanks for helping! Darija has no standard spelling, so contributions from native
speakers (new Arabizi spellings, wilaya aliases, eval prompts) are especially welcome.

## Setup

```bash
git clone https://github.com/alimed123/darija-agent && cd darija-agent
uv sync                      # Python 3.12+, installs dev tools too
uv run pytest --cov          # all tests run offline, no API keys needed
```

## Before you open a PR

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy                  # strict
uv run pytest --cov --cov-fail-under=90
uv run darija-agent eval -p mock --min-pass 0.95
```

CI runs the same commands on Linux and Windows, Python 3.12 and 3.13, plus a Docker
smoke test.

## Good first contributions

- **Lexicon** – add Arabizi ↔ Arabic spellings in `src/darija_agent/lang/lexicon.py`
  and a test in `tests/test_transliterate.py`.
- **Wilaya aliases** – local names and nicknames in `src/darija_agent/data/wilayas.json`.
- **Eval cases** – add prompts to `evals/cases.yaml`, especially real-world
  code-switching. If a case needs a new city or currency, re-record fixtures with
  `uv run python scripts/record_fixtures.py` (needs network) and commit them.
- **Tools** – subclass `darija_agent.tools.Tool` with a pydantic `Args` model, register
  it in `default_tools()`, and give it fixture-backed tests. Network access must go
  through `ctx.http` so tests can replay it.

## Rules of thumb

- Tests never touch the network: use `FixtureHttp` or a fake.
- Don't commit API keys; use `.env` (git-ignored) or CI secrets.
- Example outputs in docs must be real (from the mock or a named model), never typed by hand.
