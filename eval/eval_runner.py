"""Local golden-set eval for the ITC LangGraph voice-gate port.

SIMULATED / LOCAL ONLY. No signup, no API key, no network, no deploy.
Scores the port against golden_dataset.jsonl (12 cases distilled from the
port's 22 unit tests; each case names its source test). Deterministic code
owns the score — a case passes only if outcome, qualified flag, any named
captured fields, and every expected gate_log entry match the graph's actual
returned state.

LangSmith readiness: once Will signs up (free) and provides a key through
the secure route, set the three variables in .env.example and re-run this
same command — LangGraph traces each run automatically, and
golden_dataset.jsonl is the upload-ready dataset. Nothing here uploads
anything on its own.

Run (from the repository root):
    PYTHONPATH=src python eval/eval_runner.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from graph_port import run_case, MODE  # noqa: E402


def score_case(case: dict) -> tuple[bool, list[str]]:
    inputs = case["inputs"]
    state = run_case(
        inputs["turns"],
        inputs.get("human_approved"),
        thread_id=f"eval-{case['id']}",
    )
    expected = case["expected"]
    problems: list[str] = []
    for field in ("outcome", "qualified", "callback", "name"):
        if field in expected and state.get(field) != expected[field]:
            problems.append(
                f"{field}: expected {expected[field]!r}, got {state.get(field)!r}"
            )
    gate_log = state.get("gate_log", [])
    for entry in expected.get("gate_log_contains", []):
        if entry not in gate_log:
            problems.append(f"gate_log missing {entry!r} (has {gate_log!r})")
    return (not problems), problems


def main() -> int:
    cases = [
        json.loads(line)
        for line in (HERE / "golden_dataset.jsonl").read_text().splitlines()
        if line.strip()
    ]
    tracing = os.environ.get("LANGSMITH_TRACING", "").lower() == "true"
    has_key = bool(os.environ.get("LANGSMITH_API_KEY"))
    print(f"MODE: {MODE} (real LangGraph required; adapter would be flagged)")
    print(f"LangSmith tracing env: {'ON' if tracing and has_key else 'OFF (local only)'}")
    passed = 0
    for case in cases:
        ok, problems = score_case(case)
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']}")
        for problem in problems:
            print(f"      {problem}")
    print(f"SCORE: {passed}/{len(cases)}")
    if MODE != "langgraph":
        print("WARNING: not running on real LangGraph — score does not count.")
        return 2
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
