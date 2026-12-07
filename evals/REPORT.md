# Eval report

38 cases in `evals/cases.yaml` (Darija in Arabic script and Arabizi, MSA, French, English, code-switched, multi-turn). Network tools replay recorded fixtures and the clock is frozen, so every provider sees identical tool outputs.

The **mock** row is a deterministic rule-based baseline that proves the harness and the agent loop end to end; it is not a language model, and its rules were written alongside this set, so its score says nothing about generalisation.

| Provider | Model | Pass | Tool | Args | Script | Grounded | Avg latency |
|---|---|---|---|---|---|---|---|
| mock | `mock-darija-rules` | **100%** | 100% | 100% | 100% | 100% | 3 ms |

## mock / `mock-darija-rules`

Run 2026-12-07T19:48:39+01:00 · 38 cases · pass rate **100%** (38/38) · avg latency 3 ms

| Check | Score |
|---|---|
| Right tool | 100% |
| Right arguments | 100% |
| Reply in user's script | 100% |
| Grounded in tool output | 100% |

| Category | Passed |
|---|---|
| calculator | 4/4 |
| currency | 6/6 |
| date | 4/4 |
| memory | 2/2 |
| no_tool | 3/3 |
| prayer | 8/8 |
| weather | 6/6 |
| wilaya | 5/5 |
