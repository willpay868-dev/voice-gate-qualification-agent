"""Failure-injection tests for resilience.py. No overrides, no forced
passes: the fake APIs really raise, the store is a real local SQLite
file in a temp dir, and every assertion is on real returned state or
real rows. Simulated data only."""
import pytest

from resilience import (APITimeoutError, DeadLetterStore, ExternalAPIError,
                        run_pipeline)

QUALIFIED_TURNS = [
    "I'm Dana, our deviation backlog is eating 20 hours a week",
    "We have $5,000 approved for a pilot",
    "Call me at 215-555-0142",
]

NO_SLEEP = lambda s: None  # delays do not affect any assertion


@pytest.fixture()
def store(tmp_path):
    s = DeadLetterStore(str(tmp_path / "dead_letters.db"))
    yield s
    s.close()


def always_timeout(case_id, state):
    raise APITimeoutError("simulated enrichment API timed out")


def test_pipeline_survives_injected_timeout(store):
    result = run_pipeline("case-timeout", QUALIFIED_TURNS, always_timeout,
                          store, human_approved=True, sleep=NO_SLEEP)
    # Pipeline did not crash; it completed in fallback mode, and the
    # graph's own outcome is intact.
    assert result["status"] == "completed_with_fallback"
    assert result["outcome"] == "PROCEED"
    assert result["dead_lettered"] is True
    assert result["dead_letter_inserted"] is True
    assert store.count("case-timeout") == 1


def test_no_duplicate_dead_letter_on_retry(store):
    r1 = run_pipeline("case-dupe", QUALIFIED_TURNS, always_timeout,
                      store, human_approved=True, sleep=NO_SLEEP)
    r2 = run_pipeline("case-dupe", QUALIFIED_TURNS, always_timeout,
                      store, human_approved=True, sleep=NO_SLEEP)
    assert r1["dead_letter_inserted"] is True
    # Same case + same stage -> same idempotency key -> no second row.
    assert r2["dead_letter_inserted"] is False
    assert store.count("case-dupe") == 1


def test_retry_recovers_without_dead_letter(store):
    calls = {"n": 0}

    def flaky(case_id, state):
        calls["n"] += 1
        if calls["n"] < 3:
            raise APITimeoutError("simulated transient timeout")
        return {"enriched": True, "source": "simulated"}

    result = run_pipeline("case-flaky", QUALIFIED_TURNS, flaky, store,
                          human_approved=True, sleep=NO_SLEEP)
    assert calls["n"] == 3  # two failures, third attempt succeeded
    assert result["status"] == "completed"
    assert result["enrichment"] == {"enriched": True, "source": "simulated"}
    assert result["dead_lettered"] is False
    assert store.count("case-flaky") == 0


def test_dead_letter_records_failed_state(store):
    run_pipeline("case-record", QUALIFIED_TURNS, always_timeout, store,
                 human_approved=True, sleep=NO_SLEEP)
    rows = store.rows("case-record")
    assert len(rows) == 1
    row = rows[0]
    assert row["stage"] == "enrichment_lookup"
    assert "APITimeoutError" in row["error"]
    assert row["attempts"] == 3
    assert "PROCEED" in row["payload"]  # failed state captured, not lost


def test_non_api_errors_are_not_swallowed(store):
    def boom(case_id, state):
        raise ValueError("programming error, not an API failure")

    with pytest.raises(ValueError):
        run_pipeline("case-boom", QUALIFIED_TURNS, boom, store,
                     human_approved=True, sleep=NO_SLEEP)
    assert store.count("case-boom") == 0
