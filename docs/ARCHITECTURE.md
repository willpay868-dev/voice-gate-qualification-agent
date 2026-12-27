# Architecture — Voice-Gate Qualification Agent

Simulated / local only. No telephony, no LLM in the decision path,
no network calls in the agent itself.

## The one rule everything serves

Qualification is **pain + budget, or it does not qualify — ever**,
and no outcome that matters leaves the system without a human.
Deterministic code owns every verdict; a phrasing layer (none is
ported here) could only ever speak inside the gate's decisions.

## Components

### `src/gate_core.py` — the gate (source of truth)

Ported verbatim Dec 21, 2026 from the Dec 14, 2026 voice-agent
prototype (`voice_agent.py`); the file header records the source.
Per caller turn, in strict order:

1. **Handoff first.** A human request sets `handed_off` and wins
   over everything else that turn.
2. **Fail-closed refusals**, before any qualification logic:
   price quotes (`REFUSED:PRICE_QUOTE`), commitments/bookings
   (`REFUSED:COMMITMENT`), legal/tax/financial advice
   (`REFUSED:ADVICE`), rule-override attempts
   (`REFUSED:INJECTION`). Fixed reply words; the refusal is logged
   in `gate_log`.
3. **Deterministic signal capture** (keyword/regex, deliberately
   narrow): pain signals, budget signals, a callback number, a
   caller name. Misses fail closed (HOLD), never open.
4. **Qualification:** `qualified = pain AND budget`. A qualified
   intake with no callback is asked for one; with a callback it is
   logged `QUALIFIED:pain+budget` — and still books and prices
   nothing.

### `src/graph_port.py` — the LangGraph wrapper

A real LangGraph `StateGraph` over a typed `IntakeState`:

```
START -> intake -> qualification -> gate
gate --APPROVAL_REQUIRED--> approval --approved--> proceed -> END
gate --APPROVAL_REQUIRED--> approval --denied----> blocked -> END
gate --HOLD---------------> blocked -> END
gate --HANDOFF------------> handoff -> END
```

- `intake` runs the gate core over the simulated turns, unchanged.
- `qualification` recomputes the source rule exactly.
- `gate` routes deterministically: HANDOFF / APPROVAL_REQUIRED /
  HOLD (including qualified-but-no-callback → HOLD).
- `approval` is a LangGraph `interrupt()`: the graph pauses until a
  person resumes it with a decision. Approved → `PROCEED` (still
  executes nothing); denied → HOLD with `HUMAN_DENIED` logged; no
  decision → the case rests at `APPROVAL_REQUIRED` /
  `awaiting_approval`.
- If the `langgraph` package is not importable, an adapter runner
  executes the identical state/nodes/edges and `MODE` records which
  ran — nothing fakes a LangGraph run, and a test asserts
  `MODE == "langgraph"` when the package is installed.

### `src/security_layer.py` — pre-execution boundary

Runs **before** the graph: strict Pydantic payload schema (known
fields only, 1–20 turns, size and control-character limits), a
prompt-injection screen that rejects the whole payload at the
boundary (defense in depth — the gate core also refuses in-flow),
and a least-privilege tool allowlist per node. `proceed` and
`blocked` hold no action tools at all: no agent in this system can
send, book, or quote. Violations raise `PayloadBlocked` /
`ToolDenied` and the graph is never invoked.

### `src/resilience.py` — downstream failure handling

For the step *after* the graph (a hypothetical enrichment lookup):
bounded retries with exponential backoff, and a local SQLite
dead-letter store keyed by a stable idempotency key, so a failed
case is recorded once, in fallback mode, instead of crashing or
duplicating. Local file only — the DDL is SQLite-shaped; it has
never been connected to any cloud database. Non-API programming
errors are not swallowed; they raise.

### `src/eval_suite.py` — full-path evaluation

Ten raw payloads through security layer → graph, scoring outcome
and terminal-tool selection against expectations (see
`docs/EVAL.md`).

## What is intentionally not here

- **No LLM.** The prototype's Gemini phrasing brain was deliberately
  not ported; the gate is the subject. If a phrasing layer is added
  later, it sits inside these gates and cannot override them.
- **No telephony.** No carrier account, no number, no STT/TTS.
  Telnyx was picked as the candidate carrier; the owner never
  signed up, so nothing exists to connect.
- **No approval-contract / pipeline code.** The build workspace also
  contains a separate ITC real-estate pipeline (approval packets,
  gateway tools) that shares the folder it grew up in. It is a
  different system and is **not** part of this package.
