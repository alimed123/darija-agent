# darija-agent · وكيل الدارجة

[![CI](https://github.com/alimed123/darija-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/alimed123/darija-agent/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue)
![mypy](https://img.shields.io/badge/mypy-strict-blue)
![coverage](https://img.shields.io/badge/coverage-98%25-brightgreen)
![Runs free](https://img.shields.io/badge/LLM-free%20tiers%20%2B%20offline%20mock-2fb36d)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**A tool-calling AI agent that actually speaks Algerian Darija**: in Arabic script, in
Arabizi (`chhal sa3a lmaghreb?`), in French, in MSA, and in the mix of all of them that
Algerians really write. It answers with live prayer times, weather, DZD exchange rates,
wilaya lookups, Hijri dates and exact arithmetic, and it **replies in the script you wrote
in**.

It runs on **free LLMs** (Gemini free tier, Groq, OpenRouter `:free`, local Ollama) through
one OpenAI-compatible client. A deterministic offline mock means the whole thing, tests
and evals included, runs in CI with **no API key**.

![Web UI: Arabizi, Arabic and French in one conversation](docs/assets/web-chat.png)

<sub>Screenshot of the bundled web UI running the offline **mock provider** with live
tools (Aladhan, Open-Meteo, ExchangeRate-API) on 2026-12-07. Mock replies come from
templates, not a language model.</sub>

---

## Why this is hard (and what this repo does about it)

| Problem | What darija-agent does |
|---|---|
| Darija has **no standard spelling**; `wesh`, `wech`, `wach` and `واش` are one word | Normalization (alef/ya/ta-marbuta variants, tatweel, diacritics, `ڨ/گ→ق`, letter floods like `bzaaaaf`) plus a curated lexicon |
| Half of Algeria types **Arabizi**: `3=ع 7=ح 9=ق 5=خ 2=ء` | Script detector that tells Arabizi from French/English, and an Arabizi→Arabic transliterator (lexicon plus syllable-aware rules) |
| Sentences **code-switch** mid-phrase: `3andi rendez-vous ghodwa` | Token-level language tagging (Darija/MSA/French/English) and segmentation; French words stay in Latin script |
| LLMs answer Arabizi users in Arabic script (or the reverse) | Per-turn reply-style instruction **plus** a post-check that converts Arabic⇄Arabizi when the model gets it wrong |
| City names come in every spelling: `Wahran`, `وهران`, `Oran` | All 58 wilayas bundled with Arabic names, aliases and fuzzy matching |
| Free tiers throttle you | Client-side RPM pacing, 429/5xx retries with exponential backoff, and `Retry-After` / Gemini `retryDelay` support |

## Quick start

```bash
git clone https://github.com/alimed123/darija-agent && cd darija-agent
uv sync                                   # or: pip install -e ".[web]"

uv run darija-agent ask "wesh khoya, chhal sa3a l3cha f Oran?"   # offline mock, no key
uv run darija-agent chat                  # interactive (/trace, /reset, /quit)
uv run darija-agent serve                 # web UI at http://127.0.0.1:8000
uv run darija-agent analyze "3andi rendez-vous ghodwa f Tizi Ouzou"   # inspect the language layer
uv run darija-agent eval -p mock          # run the eval suite
```

![CLI: language analysis and step-by-step traces](docs/assets/cli.png)

## Run it for free

Set **one** key and the agent picks it up on its own (free providers are tried first).
`darija-agent providers` shows what's configured.

| Provider | Get a key | Env var | Default model | Notes |
|---|---|---|---|---|
| **Google Gemini** (default) | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | `GEMINI_API_KEY` | `gemini-3.5-flash-lite` | Free tier on Google AI Studio, OpenAI-compatible endpoint `generativelanguage.googleapis.com/v1beta/openai/`. Checked against the API in December 2026: this is the flash model Google now points new keys at. `gemini-3.8-flash` and `gemini-flash-latest` were returning 503 (high demand) during that check; `gemini-2.5-flash` is 404 for new users. Override with `-m gemini-3.8-flash` or `gemini-3.6-flash` when they are available. |
| **Groq** | [console.groq.com/keys](https://console.groq.com/keys) | `GROQ_API_KEY` | `openai/gpt-oss-120b` | Free plan; Groq lists 30 RPM / 1K RPD for this model. Alternatives: `openai/gpt-oss-20b`, `qwen/qwen3.8-27b` |
| **OpenRouter** | [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys) | `OPENROUTER_API_KEY` | `google/gemma-4-31b-it:free` | Any `:free` model with tool support, e.g. `nvidia/nemotron-3-ultra-550b-a55b:free` |
| **Ollama** (local, no key) | [ollama.com/download](https://ollama.com/download) | none | `qwen3.5:9b` | `ollama pull qwen3.5:9b`, then `DARIJA_PROVIDER=ollama`. Set `OLLAMA_HOST` for a remote box. `qwen2.5:7b` and `gemma4:12b` also work |
| Mock (offline) | none | none | `mock-darija-rules` | Deterministic, used by tests and CI |

```bash
export GEMINI_API_KEY=...            # or GROQ_API_KEY / OPENROUTER_API_KEY
uv run darija-agent chat             # auto-selects Gemini
uv run darija-agent chat -p groq -m openai/gpt-oss-20b
DARIJA_PROVIDER=ollama uv run darija-agent serve
```

Model IDs were checked against each provider's docs and model list in **December 2026**.
Free line-ups change often, so override with `DARIJA_MODEL` or `-m`. Other knobs:
`DARIJA_RPM` (client-side requests per minute; free presets default to 10–30),
`DARIJA_LLM_RETRIES` (5 for free presets), `DARIJA_LLM_TIMEOUT`, and
`DARIJA_PROVIDER=custom` with `DARIJA_BASE_URL` for any other OpenAI-compatible server
(vLLM, LM Studio...).

## Architecture

```mermaid
flowchart LR
    U["User message<br/>Darija · Arabizi · FR · MSA"] --> L
    subgraph L["Language layer (darija_agent.lang)"]
        N[normalize] --> S[detect_script] --> C[code-switch tagging] --> R[reply_style]
    end
    R -->|style instruction| A
    subgraph A["Agent loop (darija_agent.agent)"]
        P[system prompt + memory] --> M{LLM}
        M -->|tool_calls| T[ToolRegistry<br/>pydantic validation<br/>timeouts · parallel]
        T -->|results| M
        M -->|answer| E[enforce_script<br/>Arabic ⇄ Arabizi]
    end
    M <-.-> PR["Providers<br/>Gemini · Groq · OpenRouter<br/>Ollama · OpenAI · Mock"]
    T --> TL["Tools<br/>prayer_times · weather · convert_currency<br/>wilaya_lookup · date_info · calculator"]
    TL --> H["JsonHttp<br/>Live | Fixture replay | Recording"]
    A --> TR[(JSONL trace)]
    E --> O[Reply in the user's script]
    O --> UI["CLI (rich) · Web UI (FastAPI)"]
```

**Agent loop** (`agent/loop.py`): plan, call tools, observe, answer, for up to
`max_steps` rounds. Every LLM call has a timeout; tool calls run in parallel, each with
its own timeout. Tool failures (bad JSON arguments, schema errors, HTTP errors,
exceptions) go back to the model as structured `{"error": ...}` results instead of
crashing the turn. A loop guard stops repeated identical tool calls, and on provider
failure the user gets a fallback message in their own script.

**Memory** (`agent/memory.py`) keeps whole turns and trims the oldest first by turn and
character budget. An assistant `tool_calls` message is never split from its `tool`
results, because providers reject histories like that.

**Tracing** (`agent/tracing.py`): every step (`turn_start`, `llm`, `tool`, `final`,
`error`) is a JSONL event with latency and token usage. `darija-agent trace file.jsonl`
renders the tree you see above, and the web UI shows the same steps under each reply.

**Providers** (`llm/`): one async OpenAI-compatible client plus presets. Tool schemas
come from pydantic models, so the arguments the model sends are validated by the same
types the tools use.

## The language layer

```python
>>> from darija_agent.lang import detect_script, transliterate, to_arabizi, segment, normalize
>>> detect_script("wesh khoya, chhal sa3a?").script
<Script.ARABIZI: 'arabizi'>
>>> transliterate("3andi rendez-vous ghodwa f Tizi Ouzou")
'عندي rendez-vous غدوة في تيزي وزو'
>>> to_arabizi("راني هنا")
'rani hna'
>>> [(s.lang.value, s.text) for s in segment("kifach rak, ça va ?")]
[('darija', 'kifach rak'), ('french', 'ça va')]
>>> normalize("الجـــزَائِر")
'الجزاير'
```

| Arabizi | 2 | 3 | 5 | 6 | 7 | 8 | 9 | ch | gh | kh | g |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Arabic | ء | ع | خ | ط | ح | غ | ق | ش | غ | خ | ڨ |

Transliteration has two tiers. A lexicon covers frequent Darija words and all wilaya
names and aliases. Rules handle everything else, dropping short vowels in closed
syllables the way Darija writers do (`5obz → خبز`, `3andi → عندي`). Neither is perfect,
since Arabizi has no standard, but both are unit-tested word by word.

## Tools

| Tool | Source | Key? | Offline behaviour |
|---|---|---|---|
| `prayer_times` | [Aladhan API](https://aladhan.com/prayer-times-api), method 19 (Algerian Ministry of Religious Affairs) | no | fixtures in tests |
| `weather` | [Open-Meteo](https://open-meteo.com/) forecast and geocoding | no | fixtures in tests |
| `convert_currency` | [ExchangeRate-API open access](https://www.exchangerate-api.com/docs/free) (`open.er-api.com`) | no | bundled DZD snapshot (2026-12-07) when the API is down; always notes that the informal "square" rate differs |
| `wilaya_lookup` | bundled dataset of the 58 wilayas (2019 division): codes, French/Arabic names, aliases, capital coordinates | no | fully offline |
| `date_info` | `hijridate` (Umm al-Qura) | no | fully offline |
| `calculator` | AST-whitelisted evaluator (no `eval`); supports `%`, `×`, `÷`, `^` and decimal commas | no | fully offline |

Network tools go through a `JsonHttp` interface with three implementations: `LiveHttp`,
`FixtureHttp` (strict replay, so an unknown request fails loudly) and `RecordingHttp`.
`scripts/record_fixtures.py` refreshes the fixtures under `fixtures/http/`.

## Example conversations

> These are **real outputs of the offline mock provider** (deterministic, rule-based,
> template replies) from the eval run against recorded fixtures for 2026-12-07. They show
> the full loop: script detection, tool choice, arguments, grounding and reply script.
> A labelled Gemini run is in the [Evals](#evals) section.

| You write | Tool call | Reply (mock) |
|---|---|---|
| `wesh khoya, chhal sa3a l3cha f Oran?` | `prayer_times(city="Oran")` | Adan l3cha f Oran nhar 2026-12-07 3la 19:15 inchallah. |
| `وقتاش المغرب ليوم في قسنطينة؟` | `prayer_times(city="Constantine")` | أذان المغرب في قسنطينة نهار 2026-12-07 على 17:18 إن شاء الله. |
| `la météo f Tizi Ouzou, rah ychti wela la?` | `weather(city="Tizi Ouzou")` | Ljaw f Tizi Ouzou dorka: sa7wa, 10.7°C (t7ess b 9.5°). Lyoum bin 0.6° w 17.8°, chance ta3 chta 0%. |
| `3andi 5000 da, chhal ydirou b l'euro?` | `convert_currency(5000, DZD→EUR)` | 5,000 DZD = 33.31 EUR (prix officiel, 2026-12-07). Rod balek, sarf ta3 square ykhtalef. |
| `ولاية رقم 16 شنو هي؟` | `wilaya_lookup(query="16")` | ولاية الجزائر رقمها 16. |
| `Convert hijri date 1448-09-01 to gregorian` | `date_info(date="1448-09-01", calendar="hijri")` | 2027-02-08 (Monday) is 1 Ramadan 1448 AH. |
| `احسبلي 3500 × 4` | `calculator("3500*4")` | الحساب: 3500*4 = 14,000 |
| `الجو كيفاش في وهران؟` → `وفي سطيف؟` (memory) | `weather(city="Sétif")` | الجو في سطيف دركا: صحو، 5.1 درجة (تحس بـ 2.4). ليوم بين -0.6 و 11.2 درجة، واحتمال الشتا 0 بالمية. |

## Evals

`evals/cases.yaml` has **38 cases**: prayer, weather, currency, wilaya, date, calculator,
no-tool chit-chat and multi-turn memory. They're written in Arabic-script Darija, Arabizi,
MSA, French, English and code-switched mixes. Each case is scored on four checks:

- **Tool**: called the expected tool (or none).
- **Args**: the arguments match after semantic comparison (`Wahran` = `Oran` = `وهران`,
  `euro` = `EUR`, `07` = `7`).
- **Script**: the reply is in the user's script (Arabic / Arabizi / Latin).
- **Grounded**: the reply contains the facts from the tool output (the 19:15 prayer
  time, 15,009.27 DZD...), parsed whatever the number format (`15 009,27`, `15,009.27`).

Network tools replay `fixtures/http` and the clock is frozen at 2026-12-07 12:00
(Africa/Algiers), so **every provider gets identical tool outputs** and scores can be
compared fairly.

```bash
uv run darija-agent eval -p mock                        # CI runs this (gate: >= 95%)
GEMINI_API_KEY=... uv run darija-agent eval -p gemini   # appends a row to evals/REPORT.md
uv run darija-agent eval -p groq && uv run darija-agent eval -p openrouter
DARIJA_PROVIDER=ollama uv run darija-agent eval
```

Each run saves `evals/results/<provider>__<model>.json`, and
[`evals/REPORT.md`](evals/REPORT.md) is regenerated as a comparison table of every
provider run so far:

| Provider | Model | Pass | Tool | Args | Script | Grounded | Avg latency |
|---|---|---|---|---|---|---|---|
| mock | `mock-darija-rules` | **100%** | 100% | 100% | 100% | 100% | 3 ms |
| gemini | `gemini-3.5-flash-lite` | **97%** (37/38) | 100% | 100% | 97% | 100% | 12 s |
| groq | `openai/gpt-oss-120b` | *pending: no key yet* | | | | | |
| openrouter | `google/gemma-4-31b-it:free` | *pending: no key yet* | | | | | |
| ollama | `qwen3.5:9b` | *pending: not run yet* | | | | | |

> The mock's 100% checks the **harness and the agent plumbing**, not language
> understanding. Its rules were written alongside this eval set. The Gemini row is from a
> live run on 2026-12-07 (Africa/Algiers) against `gemini-3.5-flash-lite`, with tools
> replaying the same fixtures as the mock. The only miss was `calc-percent` (`15% * 8000
> = ?`): the model called the calculator correctly and answered `1200`, but the script
> check expects Latin text and a digits-only reply is classified as script-unknown. Tool
> choice, arguments and grounding were 100%. Latency includes the free-tier client-side
> cap of 10 requests/minute. Groq, OpenRouter and Ollama rows stay pending until a run
> produces them. CI also runs the Gemini eval (non-gating, so a 429 cannot fail the
> build) when a `GEMINI_API_KEY` repository secret is set.

Real Gemini replies from that run (not the mock):

| You write | Tool call | Reply (`gemini-3.5-flash-lite`) |
|---|---|---|
| `wesh khoya, chhal sa3a l3cha f Oran?` | `prayer_times(city="Oran")` | Wesh khoya! Slaat l3cha f Oran lyoum rah tkon 3la 19:15 nchallah. Ktef 3lina ila 7tajet ay 7aja okhra! |
| `الجو كيفاش في قسنطينة ليوم؟` | `weather(city="قسنطينة")` | الجو في قسنطينة راهو صافي شوية ودرجات الحرارة راهي حوالي 10 درجات، وراني نتوقع انخفاض مع الصباح. ربي يكون في العون! |
| `chhal 100 euro b dinar lyoum?` | `convert_currency(100, EUR→DZD)` | 100 euro tji sekitar 15,009 DZD belseme b souq الرسمي (official rate). Ama fel ssoq ta3 l'square, sserf ykon kbir 3la hada! |
| `chhal sa3a lmaghreb f Oran?` → `w f Annaba?` (memory) | `prayer_times(city="Annaba")` | F Annaba, waqt lmaghreb lyoma ykon 3la 17:12. Rabi ykabel salatna! |

## Web UI and deployment

`darija-agent serve` starts a FastAPI app with a dependency-free HTML/JS chat page. It
handles RTL automatically, shows a trace for every reply, keeps per-session memory and
has example prompts. The JSON API is `POST /api/chat`, `POST /api/reset`, `GET /api/info`
and `GET /api/health`, with OpenAPI docs at `/api/docs`.

```bash
docker build -t darija-agent .
docker run -p 7860:7860 -e GEMINI_API_KEY=... darija-agent
```

The image is ready for a **Hugging Face Docker Space** (port 7860, non-root uid 1000):
create a Space with the Docker SDK, push this repo, and add `GEMINI_API_KEY` (or
`GROQ_API_KEY`) as a Space secret. With no secret it runs the mock. CI builds the image
and smoke-tests `/api/chat` on every push.

## Development

```bash
uv sync
uv run pytest --cov            # 267 tests, ~98% branch coverage, fully offline
uv run ruff check . && uv run ruff format --check .
uv run mypy                    # strict
```

```
src/darija_agent/
├── lang/        normalize · script · transliterate · codeswitch · reply · lexicon
├── llm/         base types · openai_compat client · factory (free presets) · mock provider
├── agent/       loop · memory · tracing · prompts
├── tools/       prayer · weather · currency · wilayas · dates · calculator · geo · http
├── evals/       runner (scoring, reports)
├── web/         FastAPI app + static chat page
├── data/        58 wilayas · FX fallback snapshot
├── voice.py     phase-2 STT/TTS protocols
└── cli.py       typer + rich
evals/cases.yaml · fixtures/http/ · scripts/record_fixtures.py
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Lexicon entries, wilaya aliases and real
code-switched eval prompts are the most valuable contributions.

## Roadmap

- **Voice (phase 2)**: mic button in the web UI, with Whisper large-v3 / turbo
  speech-to-text (on Groq's free plan, or faster-whisper locally), Arabizi-aware
  post-processing, and Arabic TTS for replies. The `SpeechToText` / `TextToSpeech`
  contracts are already in `darija_agent/voice.py`.
- **RAG on Algerian administrative docs**: civil-status papers, passport and CNIBE
  procedures, CNAS/CASNOS, with cited answers in Darija.
- Real-model eval rows (Gemini, Groq, OpenRouter, Ollama) and transcripts in this README.
- Streaming responses in the web UI; a public demo on Hugging Face Spaces.
- More tools: Algérie Poste / BaridiMob info, SNTF train times, public holidays.
- A larger, community-sourced eval set with held-out cases.

## License

[MIT](LICENSE) © 2026 Mohamed Ali Saboundji. Prayer times by Aladhan, weather by
Open-Meteo, rates by ExchangeRate-API. Check their terms before heavy use.
