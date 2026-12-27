"""State persistence & failure recovery for the ITC LangGraph port.

PROTOTYPE / SIMULATED / LOCAL ONLY. No network, no deploy, no cloud
writes of any kind.

Scenario: mid-chain, after the deterministic graph has run, a pipeline
step calls an external "enrichment lookup" API. That call can fail or
time out. This module provides:

  - call_with_retry: bounded retries with exponential backoff for
    transient external-API failures.
  - DeadLetterStore: a LOCAL SQLite file whose table mirrors the shape
    a Cloudflare D1 table would use (D1 is SQLite; the DDL below is
    D1-compatible). It is never connected to Cloudflare — no wrangler,
    no remote database, just a file on this machine.
  - run_pipeline: graph -> enrichment call (injected) -> finalize. If
    the API fails after all retries, the failed state is recorded in
    the dead-letter store under a stable idempotency key and the
    pipeline completes in fallback mode instead of crashing. Re-running
    the same case never creates a duplicate dead-letter row.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from datetime import datetime, timezone

from graph_port import run_case


class ExternalAPIError(Exception):
    """A call to the (simulated) external API failed."""


class APITimeoutError(ExternalAPIError):
    """A call to the (simulated) external API timed out."""


# ------------------------------------------------------------- retry

def call_with_retry(fn, attempts=3, base_delay_s=0.01, sleep=time.sleep):
    """Call fn(), retrying transient ExternalAPIError up to `attempts`
    total tries with exponential backoff. Re-raises the last error."""
    last = None
    for i in range(attempts):
        try:
            return fn()
        except ExternalAPIError as exc:
            last = exc
            if i < attempts - 1:
                sleep(base_delay_s * (2 ** i))
    raise last


# ------------------------------------------------------ dead-letter store

# DDL mirrors a Cloudflare D1 table shape (D1 speaks SQLite). Executed
# only against a local file by sqlite3 — never against Cloudflare.
DEAD_LETTER_DDL = """
CREATE TABLE IF NOT EXISTS dead_letters (
    id              TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    case_id         TEXT NOT NULL,
    stage           TEXT NOT NULL,
    error           TEXT NOT NULL,
    payload         TEXT NOT NULL,
    attempts        INTEGER NOT NULL,
    created_at      TEXT NOT NULL
);
"""


def idempotency_key(case_id: str, stage: str) -> str:
    """Stable key for one case at one stage: retries of the same failed
    step map to the same key, so the store can dedupe them."""
    return hashlib.sha256(f"{case_id}|{stage}".encode("utf-8")).hexdigest()


class DeadLetterStore:
    """Local SQLite dead-letter store (file on this machine only)."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._conn = sqlite3.connect(db_path)
        self._conn.execute(DEAD_LETTER_DDL)
        self._conn.commit()

    def record(self, *, idempotency_key: str, case_id: str, stage: str,
               error: str, payload: str, attempts: int) -> bool:
        """Insert a dead-letter row. Returns True if inserted, False if
        a row with this idempotency key already existed (no duplicate)."""
        row_id = hashlib.sha256(
            f"dl|{idempotency_key}".encode("utf-8")).hexdigest()[:32]
        cur = self._conn.execute(
            "INSERT OR IGNORE INTO dead_letters "
            "(id, idempotency_key, case_id, stage, error, payload, "
            " attempts, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (row_id, idempotency_key, case_id, stage, error, payload,
             attempts, datetime.now(timezone.utc).isoformat()))
        self._conn.commit()
        return cur.rowcount == 1

    def count(self, case_id: str = None) -> int:
        if case_id is None:
            cur = self._conn.execute("SELECT COUNT(*) FROM dead_letters")
        else:
            cur = self._conn.execute(
                "SELECT COUNT(*) FROM dead_letters WHERE case_id = ?",
                (case_id,))
        return cur.fetchone()[0]

    def rows(self, case_id: str):
        cur = self._conn.execute(
            "SELECT case_id, stage, error, payload, attempts "
            "FROM dead_letters WHERE case_id = ?", (case_id,))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def close(self):
        self._conn.close()


# ------------------------------------------------------------- pipeline

ENRICHMENT_STAGE = "enrichment_lookup"
MAX_ATTEMPTS = 3


def run_pipeline(case_id, turns, enrichment_api, store,
                 human_approved=None, thread_id=None, sleep=time.sleep):
    """Run the graph, then a mid-chain external enrichment call.

    enrichment_api(case_id, state) -> dict is injected by the caller
    (in production-shaped code this would be an HTTP lookup; here it is
    a local callable, and in tests a failure-injecting fake).

    On total API failure: the failed state is dead-lettered once (per
    idempotency key) and the pipeline returns completed_with_fallback
    instead of raising.
    """
    state = run_case(turns, human_approved,
                     thread_id=thread_id or f"pipe-{case_id}")
    try:
        enrichment = call_with_retry(
            lambda: enrichment_api(case_id, state),
            attempts=MAX_ATTEMPTS, sleep=sleep)
        return {
            "case_id": case_id,
            "status": "completed",
            "outcome": state.get("outcome"),
            "enrichment": enrichment,
            "dead_lettered": False,
            "dead_letter_inserted": False,
        }
    except ExternalAPIError as exc:
        key = idempotency_key(case_id, ENRICHMENT_STAGE)
        inserted = store.record(
            idempotency_key=key,
            case_id=case_id,
            stage=ENRICHMENT_STAGE,
            error=f"{type(exc).__name__}: {exc}",
            payload=json.dumps({
                "turns": turns,
                "outcome": state.get("outcome"),
                "qualified": state.get("qualified"),
            }),
            attempts=MAX_ATTEMPTS)
        return {
            "case_id": case_id,
            "status": "completed_with_fallback",
            "outcome": state.get("outcome"),
            "enrichment": None,
            "dead_lettered": True,
            "dead_letter_inserted": inserted,
        }
