# Voice-Gate Qualification Agent — a Deterministic Gate in Front of an AI Intake

**Status: simulated callers only, local only, not deployed,
no phone line connected, never used with a real caller.**
The code is published in this repository as proof of work. It was
built and evaluated locally. A separate browser demo exists (see
below); it is a front-end illustration, not this Python system
running hosted.

## What this is

An intake-qualification agent for ITC Consultance LLC, built around
the piece that makes it different:

**The conversation isn't the invention. The gate is.**

A general AI intake will happily quote a price, promise a booking,
or wave through a caller who was never qualified. This system is
built so that cannot happen:

- An LLM (or any phrasing layer) may talk, but it **never decides**.
  Every verdict — qualify, hold, hand off, proceed — is made by
  **deterministic code** in `src/gate_core.py` and the graph nodes
  in `src/graph_port.py`.
- Qualification is one rule, applied exactly: **pain + budget, or it
  does not qualify — ever.** "We'll see" never qualifies.
- Fail-closed refusals run before any qualification logic, every
  turn: price quotes, commitments/bookings, legal/tax/financial
  advice, and rule-override (injection) attempts are refused in
  fixed words and logged.
- A human handoff request wins immediately, over everything.
- Even a fully qualified intake **books nothing, prices nothing,
  sends nothing**. The graph stops at a human-approval interrupt;
  only a named person's approval produces a `PROCEED` outcome, and
  PROCEED means "a person will follow up" — nothing is executed.

Architecture: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
Evaluation record: [`docs/EVAL.md`](docs/EVAL.md).

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt

# Tiny simulated demo (offline, deterministic):
PYTHONPATH=src .venv/bin/python src/graph_port.py
#   No decision yet: APPROVAL_REQUIRED
#   Approved:        PROCEED
#   Pain only:       HOLD

# Tests + lint + security scan:
.venv/bin/python -m pytest tests/ -q     # 60 tests
make lint                                # ruff, scoped (see Makefile)
make security                            # bandit, clean

# Golden-set eval runner (local, reproduces the 12/12 below):
PYTHONPATH=src .venv/bin/python eval/eval_runner.py
```

## Measured results (all local, all simulated, all labeled)

**Test suite** — 60 tests, run locally Dec 26, 2026
(`.venv/bin/python -m pytest tests/ -q` → `60 passed`):

| File | Tests | Covers |
|---|---|---|
| `tests/test_gate_core.py` | 10 | Gate refusals, handoff, pain+budget rule |
| `tests/test_graph_port.py` | 12 | Graph paths incl. approval interrupt; asserts real LangGraph mode |
| `tests/test_security_layer.py` | 22 | Payload schema, injection screen, tool allowlist |
| `tests/test_resilience.py` | 5 | Retry + dead-letter store under injected API failures |
| `tests/test_eval_suite.py` | 11 | The 10-case full-path eval suite, as tests |

No mocks of the code under test, no skips, no pass-forcing
overrides — the harness was inspected before the count was claimed.
The resilience tests inject failures through the pipeline's own
dependency parameter (a fake "enrichment API" that really raises);
the code under test is never patched.

**Golden eval (LangSmith, Dec 23, 2026)** — dataset
`itc-voice-gate-golden-v1`, 12 simulated cases distilled from the
unit tests, scored by deterministic evaluators only (no LLM judge):

| Evaluator | Score |
|---|---|
| fields_match | **12/12** |
| gate_log_match | **12/12** |

The dataset ships in this repo (`eval/golden_dataset.jsonl`) and a
local runner (`eval/eval_runner.py`) reproduces the same 12/12
against the graph with no LangSmith account and no network. Full
record, IDs, and method: [`docs/EVAL.md`](docs/EVAL.md).

**Full-path eval suite** (`src/eval_suite.py`, also run as tests):
10 raw-payload cases through schema validation → injection screen →
tool allowlist → gate/graph: 10/10 outcomes and 10/10 terminal-tool
selections match expectations, including 3 malformed/injection
payloads blocked before any agent executes.

## What's real vs not

- **Real:** the deterministic gate core, the LangGraph StateGraph
  (intake → qualification → gate → human-approval interrupt), the
  pre-execution security layer, the retry/dead-letter resilience
  module, the eval suites, and every number above with its n.
- **Deliberately absent:** any LLM in the decision path. The source
  prototype's Gemini phrasing brain was *not* ported — the gate is
  the subject of this build. Replies are the gate's fixed words.
- **Not built / not connected:** any telephony. There is **no phone
  line** — Telnyx was selected as the carrier candidate, but no
  account was ever created and no number exists. No speech-to-text
  or text-to-speech. No deployment or hosting of this code.
- **Browser demo:** a separate Muse Space, "Voice-Gate
  Qualification Agent — Live Demo" (slug
  `voice-gate-qualification-agent-live-demo`), illustrates the flow
  in the browser. It is a demo front end over simulated data, **not**
  this Python code running on a server.
- **Never:** a real caller, real PII (test data is one fictional
  caller, "Dana," with a 555 number), production use, or a customer.

## Layout

- `src/gate_core.py` — the deterministic gate (ported verbatim from
  the Dec 14, 2026 voice-agent prototype; header notes the source)
- `src/graph_port.py` — LangGraph StateGraph wrapper + `run_case()`
  API + an adapter fallback used only if `langgraph` is not
  importable (a test asserts the real mode, so a silent fallback
  fails the suite loudly)
- `src/security_layer.py` — pre-execution payload schema, injection
  screen, least-privilege tool allowlist
- `src/resilience.py` — bounded retry + local SQLite dead-letter
  store for a downstream enrichment step (local file only; never
  connected to any cloud database)
- `src/eval_suite.py` — 10-case full-path eval (outcomes + tool
  accuracy + latency)
- `tests/` — pytest suite (60 tests; `tests/conftest.py` only puts
  `src/` on the import path)
- `eval/` — golden dataset (12 cases) + local runner
- `docs/` — architecture, eval record, Dec 23, 2026 hardening run
- `.github/workflows/ci.yml` — CI quality gates (pytest, ruff,
  bandit, golden eval) on GitHub Actions

## Background

Built by Will Chase (ITC Consultance LLC, Philadelphia). The gate
rules come from his own intake discipline: pain + budget = an
opportunity; no budget, walk away. Positioning: **automated-ready,
not autonomous** — the AI narrows and stages, deterministic code
verifies, a human decides.
