"""Pytest wrapper for eval_suite.py. No overrides, no forced passes:
each parametrized test asserts on the eval runner's real measured
outcome/tool for that case, and the metrics test asserts on the real
aggregate report. Simulated data only."""
import pytest

from eval_suite import CASES, run_eval, run_one


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_eval_case(case):
    r = run_one(case)
    assert r["actual_outcome"] == case["expected_outcome"], r
    assert r["actual_tool"] == case["expected_tool"], r
    assert r["passed"], r


def test_eval_report_metrics(capsys):
    report = run_eval()
    print()  # keep the summary readable under -s
    from eval_suite import format_report
    print(format_report(report))
    assert report["total"] == len(CASES)
    assert report["failed"] == 0
    assert report["passed"] == report["total"]
    assert report["tool_accuracy"] == 1.0
    assert report["avg_latency_ms"] > 0
