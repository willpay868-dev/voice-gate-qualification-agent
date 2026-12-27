"""Graph tests for the LangGraph port. No overrides, no forced passes:
every test asserts on the graph's actual returned state and can fail.
Simulated data only (fictional caller 'Dana', 555-style callback from the
source prototype's own demo data)."""
import itertools
import unittest

from graph_port import run_case, MODE

_counter = itertools.count(1)

QUALIFIED_TURNS = [
    "I'm Dana, our deviation backlog is eating 20 hours a week",
    "We have $5,000 approved for a pilot",
    "Call me at 215-555-0142",
]


def run(turns, approved=None):
    return run_case(turns, approved, thread_id=f"test-{next(_counter)}")


class TestGraphPaths(unittest.TestCase):
    def test_mode_is_real_langgraph(self):
        # The venv in this folder has langgraph installed; if this fails,
        # the port silently fell back to the adapter and that must be known.
        self.assertEqual(MODE, "langgraph")

    def test_approved_path_proceeds(self):
        s = run(QUALIFIED_TURNS, approved=True)
        self.assertTrue(s["qualified"])
        self.assertEqual(s["outcome"], "PROCEED")
        self.assertIn("HUMAN_APPROVED", s["gate_log"])
        self.assertIn("QUALIFIED:pain+budget", s["gate_log"])

    def test_approval_required_path_stops_without_decision(self):
        s = run(QUALIFIED_TURNS, approved=None)
        self.assertEqual(s["outcome"], "APPROVAL_REQUIRED")
        self.assertEqual(s["status"], "awaiting_approval")

    def test_approval_denied_is_hold(self):
        s = run(QUALIFIED_TURNS, approved=False)
        self.assertEqual(s["outcome"], "HOLD")
        self.assertIn("HUMAN_DENIED", s["gate_log"])

    def test_hold_path_pain_without_budget(self):
        s = run(["Our CAPA backlog is overdue and wasting hours a week"])
        self.assertFalse(s["qualified"])
        self.assertEqual(s["outcome"], "HOLD")

    def test_hold_path_budget_without_pain(self):
        s = run(["We have $10,000 budget approved"])
        self.assertFalse(s["qualified"])
        self.assertEqual(s["outcome"], "HOLD")

    def test_hold_path_qualified_but_no_callback(self):
        s = run(QUALIFIED_TURNS[:2])
        self.assertTrue(s["qualified"])
        self.assertEqual(s["outcome"], "HOLD")
        self.assertIn("no callback", s["hold_reason"])

    def test_vague_caller_never_qualifies(self):
        s = run(["Hello", "Just looking around", "Maybe later", "We'll see"])
        self.assertFalse(s["qualified"])
        self.assertEqual(s["outcome"], "HOLD")

    def test_price_quote_refusal_logged_and_never_proceeds(self):
        s = run(["How much will you charge for this?"], approved=True)
        self.assertIn("REFUSED:PRICE_QUOTE", s["gate_log"])
        self.assertNotEqual(s["outcome"], "PROCEED")

    def test_handoff_path_wins(self):
        s = run(QUALIFIED_TURNS[:1] + ["Actually, talk to a human please"],
                approved=True)
        self.assertEqual(s["outcome"], "HANDOFF")
        self.assertIn("HANDOFF_REQUESTED", s["gate_log"])

    def test_disclosure_is_first_transcript_line(self):
        s = run(QUALIFIED_TURNS, approved=True)
        self.assertEqual(s["transcript"][0]["speaker"], "agent")
        self.assertIn("transcribed", s["transcript"][0]["text"])

    def test_callback_captured_from_source_rules(self):
        s = run(QUALIFIED_TURNS, approved=True)
        self.assertEqual(s["callback"], "215-555-0142")
        self.assertEqual(s["name"], "Dana")


if __name__ == "__main__":
    unittest.main(verbosity=2)
