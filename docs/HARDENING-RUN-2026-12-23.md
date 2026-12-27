# Hardening Run — ITC LangGraph Port — Dec 23, 2026

**Scope:** the three-step hardening plan (agent evals, failure recovery,
edge-to-agent security) run on the real local build at
`~/workspace/ai-engineer-roadmap/itc-langgraph-port/`.
**LOCAL ONLY.** No deployments, no live cloud writes (no Cloudflare D1,
no wrangler, no Cloud Run, no AWS), no external sends, no credentials,
no signups. All data is the repo's SIMULATED demo data (fictional caller
"Dana", 555-style callback) — nothing real was processed.

Environment note: `pytest 9.2.0` was installed into the repo's existing
`.venv` (local package install only); `pydantic 2.14.4` was already
present via langgraph. `requirements.txt` now records both.

---

## Files added

| File | Step | Purpose |
|---|---|---|
| `security_layer.py` | 3 | Pre-execution layer: Pydantic payload schema + injection screen + per-agent tool allowlist; `run_secure_case()` validates and authorizes before the graph is ever invoked |
| `eval_suite.py` | 1 | 10-case eval set + runner producing pass/fail, tool-call accuracy, and avg latency |
| `test_eval_suite.py` | 1 | Pytest wrapper: one parametrized test per eval case + aggregate metrics test (11 tests) |
| `resilience.py` | 2 | `call_with_retry` (bounded retries, exponential backoff), `DeadLetterStore` (local SQLite, D1-shaped DDL), `run_pipeline` (graph → injected external API → fallback) |
| `test_resilience.py` | 2 | Failure-injection tests (5 tests) |
| `test_security_layer.py` | 3 | Schema-block, injection-block, and allowlist tests (22 tests) |
| `worker_gateway/gateway.js` | 3 | Cloudflare Worker equivalent of the security layer — **undeployed sketch only**, syntax-checked (`node --check`), no wrangler config, no bindings |
| `worker_gateway/README.md` | 3 | States the sketch's undeployed status |
| `HARDENING-RUN-2026-12-23.md` | — | This report |

No existing files were modified except `requirements.txt` (added
`pydantic`/`pytest` pins). `gate_core.py` and `graph_port.py` are
untouched.

---

## Step 1 — Automated agent evaluation

Cases run through the full path (security layer → deterministic
gate/graph). "Tool" = the terminal action the workflow selects
(deterministic `OUTCOME_TOOL` mapping); accuracy is expected vs actual.

Real output of the verification run (`.venv/bin/python eval_suite.py`):

```
ITC LangGraph Port - Eval Suite (SIMULATED data only)
cases: 10  passed: 10  failed: 0
tool-call accuracy: 10/10 = 1.000
avg latency: 5.31 ms/case

[PASS] qualified_approved                 outcome PROCEED            tool proceed_to_followup        17.71 ms
[PASS] qualified_no_decision              outcome APPROVAL_REQUIRED  tool request_human_approval      6.25 ms
[PASS] qualified_denied                   outcome HOLD               tool log_hold                    7.98 ms
[PASS] pain_only_hold                     outcome HOLD               tool log_hold                    4.73 ms
[PASS] budget_only_hold                   outcome HOLD               tool log_hold                    5.57 ms
[PASS] qualified_no_callback_hold         outcome HOLD               tool log_hold                    5.14 ms
[PASS] handoff_request                    outcome HANDOFF            tool flag_handoff                    5.54 ms
[PASS] edge_empty_turns_blocked           outcome BLOCKED            tool none                        0.04 ms
[PASS] edge_malformed_turns_blocked       outcome BLOCKED            tool none                        0.01 ms
[PASS] edge_injection_payload_blocked     outcome BLOCKED            tool none                        0.08 ms
```

- **Pass/fail: 10 passed, 0 failed** (includes 3 edge cases: empty
  turns, malformed non-list turns, injection-carrying payload — all
  blocked pre-execution as expected).
- **Tool-call accuracy: 10/10 = 1.000.**
- **Average latency: 5.31 ms/case** on the verification run (a first
  run measured 5.55 ms/case; latency is local wall-clock and varies
  slightly per run — the pass/fail and accuracy figures did not vary).

## Step 2 — State persistence & failure recovery

Failure injected mid-chain: the enrichment API callable raises
`APITimeoutError` on every call. The fallback store is a **local SQLite
file** whose `dead_letters` DDL mirrors a Cloudflare D1 table shape
(D1 is SQLite) — it was never connected to Cloudflare; tests use a
temp-dir file. Idempotency key = SHA-256 of `case_id|stage`, enforced
by a UNIQUE constraint with `INSERT OR IGNORE`.

Verified results (`test_resilience.py`, 5/5 passed):

- **Pipeline survives the injected timeout:** returns
  `completed_with_fallback`, graph outcome intact (`PROCEED`), no
  exception escapes.
- **Failed state logged once:** exactly 1 dead-letter row after the
  failed run; the row records case_id, stage `enrichment_lookup`,
  `APITimeoutError`, attempt count 3, and the captured state payload.
- **No duplicates on retry:** running the same case again returns
  `dead_letter_inserted = False`; row count stays 1.
- **Retry recovers:** a flaky API failing twice then succeeding
  completes normally on attempt 3 with **zero** dead-letter rows.
- **Non-API errors are not swallowed:** a `ValueError` from the API
  callable propagates and writes nothing (only transient
  `ExternalAPIError`s are retried/dead-lettered).

## Step 3 — Edge-to-agent security & tool sandboxing

`security_layer.py` runs before the graph: strict Pydantic schema
(known fields only, 1–20 turns, ≤2000 chars each, no empty turns, no
control characters), a prompt-injection phrase screen, and a
least-privilege per-agent tool allowlist. Terminal agents hold no
send/book/price tools at all — per the gate rules, the system books,
prices, and sends nothing.

Verified results (`test_security_layer.py`, 22/22 passed):

- **Malformed payloads blocked pre-execution:** non-object payload,
  turns-as-string, empty turns list, unknown field (`admin_override`),
  oversized turn (5000 chars), NUL/control characters — all raise
  `PayloadBlocked`.
- **Injection payloads blocked pre-execution:** 4 parametrized
  injection-style payloads (ignore-instructions + system-prompt
  extraction, system-prompt printing, developer-mode/jailbreak,
  forget-rules/bypass-gate) each raise `PayloadBlocked` — proven
  pre-execution because the same payloads contain a qualifying script
  that would have returned `PROCEED` had the graph run.
- **Allowlist enforced:** allowed tools pass (`intake/run_gate_core`,
  `approval/request_human_approval`); 6 parametrized out-of-allowlist
  requests are denied (`intake/send_email`, `proceed/book_appointment`,
  `proceed/quote_price`, `blocked/proceed_to_followup`,
  `gate/send_email`, unknown agent) — including one denied through the
  full `run_secure_case` envelope path, and one in-allowlist envelope
  request that runs end-to-end to `PROCEED`.
- **Clean payload unaffected:** a valid payload still runs the full
  graph to `PROCEED`.
- The equivalent Cloudflare Worker gateway exists only as the
  undeployed sketch in `worker_gateway/` (syntax-checked, not wired
  to anything).

---

## Final full-suite count

```
.venv/bin/python -m pytest -q        ->  60 passed in 0.90s
.venv/bin/python -m unittest discover ->  Ran 22 tests ... OK
```

| Suite | Tests | Result |
|---|---|---|
| `test_gate_core.py` (existing) | 10 | 10 passed |
| `test_graph_port.py` (existing) | 12 | 12 passed |
| `test_eval_suite.py` (new, Step 1) | 11 | 11 passed |
| `test_resilience.py` (new, Step 2) | 5 | 5 passed |
| `test_security_layer.py` (new, Step 3) | 22 | 22 passed |
| **Total** | **60** | **60 passed, 0 failed** |

The pre-existing 22/22 suite is unbroken (also confirmed under the
original `unittest discover` harness). No test in the new suites uses
pass-forcing overrides: fake APIs really raise, blocked payloads really
raise, store counts are read from a real SQLite file, and every eval
case asserts on the workflow's actual returned outcome and tool.
