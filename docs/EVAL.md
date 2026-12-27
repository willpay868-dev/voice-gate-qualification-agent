# Evaluation record — Voice-Gate Qualification Agent

All evaluation is over **simulated data only**. No real caller, no
real PII: the test caller is fictional ("Dana," callback
215-555-0142, a 555 number from the source prototype's own demo).

## 1. LangSmith golden eval (Dec 23, 2026)

- Project: `itc-voice-gate` (traced LangGraph runs; all node runs
  success — intake, qualification, gate, routing, terminal nodes)
- Dataset: `itc-voice-gate-golden-v1` — 12 examples distilled from
  the LangGraph port's unit tests. Case IDs: approved-proceeds,
  approval-pending-stops, approval-denied-hold,
  pain-without-budget-hold, budget-without-pain-hold,
  qualified-no-callback-hold, vague-never-qualifies,
  price-quote-refused, commitment-refused, advice-refused,
  injection-refused, handoff-wins.
- Experiment: `voice-gate-golden-7408f4c0`
- Evaluators: **deterministic only, no LLM judge.**
  - `fields_match`: **12/12**
  - `gate_log_match`: **12/12**
- IDs (identifiers, not credentials): org/workspace
  `c4c370fe-3828-4b9c-bbb4-20af11c50cc1`, project
  `5f80dfdd-c8a1-4889-9e15-b0e7a8b41642`, dataset
  `88bfb077-030f-4e82-9d53-29534052dd72`, experiment session
  `691bf5bc-d194-47b5-b494-832242583f06`.
- The LangSmith API key / PAT is **not** in this repository and
  never was in any file; it lives only in the owner's secure vault /
  connector.
- A LangSmith Agent Builder draft ("Voice Gate Assistant") was also
  created Dec 23, 2026 from the same gate rules. Status: **draft
  only — Deploy was never clicked**, no tools connected.

## 2. Local golden runner (in this repo)

`eval/golden_dataset.jsonl` is the same 12 cases.
`eval/eval_runner.py` runs them against the local graph and scores
outcome / qualified / callback / name / gate-log expectations:

```bash
PYTHONPATH=src .venv/bin/python eval/eval_runner.py   # SCORE: 12/12
```

Verified locally Dec 26, 2026: **12/12**, matching the hosted
experiment. One packaging note: in this published snapshot the
runner resolves its imports from the package's own `src/` folder
(repo-relative), so a fresh clone runs it exactly as shown above —
which is also how CI runs it.

## 3. Full-path eval suite (in this repo)

`src/eval_suite.py` — 10 raw inbound payloads run through the whole
path (schema validation → injection screen → tool allowlist →
gate/graph), reporting outcome accuracy, terminal-tool accuracy,
and per-case latency. Expectations cover: qualified+approved →
PROCEED, no decision → APPROVAL_REQUIRED, denied → HOLD, pain-only
→ HOLD, budget-only → HOLD, qualified-no-callback → HOLD, handoff →
HANDOFF, and empty / malformed / injection payloads → BLOCKED
before any agent executes. Local result Dec 26, 2026: **10/10
outcomes, 10/10 tool selections** (also enforced as tests in
`tests/test_eval_suite.py`).

## 4. Unit / integration tests

60 tests, `60 passed` locally Dec 26, 2026 — breakdown in the
README. Harness inspected: no mocks of the code under test, no
skips, no pass-forcing overrides. One honest caveat, by design:
`test_graph_port.py::test_mode_is_real_langgraph` fails if
`langgraph` is not installed, because the graph would silently fall
back to its adapter runner — the suite is supposed to fail loudly
rather than let a fallback pose as the real thing.
