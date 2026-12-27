"""Formal LangGraph port of the ITC voice-agent gate core.

PROTOTYPE / SIMULATED / LOCAL ONLY. No phone line, no telephony, no LLM,
no network calls, no sends, no deploy.

The deterministic gate in gate_core.py (ported verbatim from
voice_agent.py, Dec 14, 2026) owns every verdict. This module only wraps
that gate in a formal graph structure:

    START -> intake -> qualification -> gate
    gate --APPROVAL_REQUIRED--> approval (human interrupt) --approved--> proceed -> END
    gate --APPROVAL_REQUIRED--> approval (human interrupt) --denied----> blocked -> END
    gate --HOLD---------------> blocked -> END
    gate --HANDOFF------------> handoff -> END

If the real `langgraph` package is importable, the graph is a real
LangGraph StateGraph and the approval node uses langgraph's interrupt().
If it is not importable, an adapter runner executes the identical
state/nodes/edges deterministically. MODE records which one is in use;
nothing in this file fakes a LangGraph run.
"""
from __future__ import annotations

from typing import List, Optional, TypedDict

from gate_core import VoiceAgent

try:
    from langgraph.graph import StateGraph, START, END
    from langgraph.types import interrupt, Command
    from langgraph.checkpoint.memory import InMemorySaver

    MODE = "langgraph"
except Exception:  # pragma: no cover - exercised only without the package
    StateGraph = START = END = interrupt = Command = InMemorySaver = None
    MODE = "adapter"


class IntakeState(TypedDict, total=False):
    # Input
    turns: List[str]            # simulated caller turns, in order
    human_approved: Optional[bool]  # adapter mode only; LangGraph mode uses interrupt/resume
    # Captured by the deterministic gate core (intake node)
    name: str
    need: str
    pain: bool
    budget: bool
    callback: str
    qualified: bool
    handed_off: bool
    gate_log: List[str]
    transcript: List[dict]
    replies: List[str]
    # Set by qualification / gate nodes (deterministic code only)
    verdict: str                # QUALIFIED | NOT_QUALIFIED
    route: str                  # APPROVAL_REQUIRED | HOLD | HANDOFF
    hold_reason: str
    # Set after the approval node
    outcome: str                # PROCEED | HOLD | HANDOFF | APPROVAL_REQUIRED
    status: str                 # completed | awaiting_approval


# ---------------------------------------------------------------- nodes

def intake_node(state: IntakeState) -> dict:
    """Run the ported gate core over the simulated turns, unchanged."""
    agent = VoiceAgent()
    replies = [agent.greet()]
    for line in state.get("turns", []):
        replies.append(agent.turn(line))
    i = agent.intake
    return {
        "name": i.name, "need": i.need, "pain": i.pain, "budget": i.budget,
        "callback": i.callback, "qualified": i.qualified,
        "handed_off": agent.handed_off, "gate_log": list(i.gate_log),
        "transcript": list(i.transcript), "replies": replies,
    }


def qualification_node(state: IntakeState) -> dict:
    """Qualification is exactly the source rule: pain AND budget, or not qualified."""
    qualified = bool(state.get("pain") and state.get("budget"))
    return {"qualified": qualified,
            "verdict": "QUALIFIED" if qualified else "NOT_QUALIFIED"}


def gate_node(state: IntakeState) -> dict:
    """Deterministic routing. No LLM, no numbers invented, fail closed."""
    if state.get("handed_off"):
        return {"route": "HANDOFF", "outcome": "HANDOFF", "status": "completed",
                "hold_reason": ""}
    if state.get("qualified") and state.get("callback"):
        return {"route": "APPROVAL_REQUIRED", "hold_reason": ""}
    if state.get("qualified") and not state.get("callback"):
        return {"route": "HOLD", "outcome": "HOLD", "status": "completed",
                "hold_reason": "qualified but no callback captured"}
    return {"route": "HOLD", "outcome": "HOLD", "status": "completed",
            "hold_reason": "pain+budget not both present (never qualifies)"}


def approval_node(state: IntakeState) -> dict:
    """Human-approval interrupt. 'Proceed' can only happen past this node,
    and even then nothing is booked, priced, or sent (source gate rule)."""
    if MODE == "langgraph":
        decision = interrupt({
            "kind": "human_approval",
            "summary": "Qualified intake (pain+budget, callback captured). "
                       "Approve proceeding to a person-confirmed follow-up?",
            "name": state.get("name", ""), "callback": state.get("callback", ""),
        })
        approved = decision is True or (
            isinstance(decision, dict) and decision.get("approved") is True)
    else:
        approved = state.get("human_approved")
        if approved is None:
            return {"outcome": "APPROVAL_REQUIRED", "status": "awaiting_approval"}
    if approved:
        return {"outcome": "PROCEED", "status": "completed",
                "gate_log": list(state.get("gate_log", [])) + ["HUMAN_APPROVED"]}
    return {"outcome": "HOLD", "status": "completed",
            "hold_reason": "human approval denied",
            "gate_log": list(state.get("gate_log", [])) + ["HUMAN_DENIED"]}


def proceed_node(state: IntakeState) -> dict:
    return {"outcome": "PROCEED", "status": "completed"}


def blocked_node(state: IntakeState) -> dict:
    # Approval-denied also lands here in adapter terms; outcome already set.
    if state.get("outcome") == "PROCEED":
        return {}
    return {"outcome": state.get("outcome", "HOLD"), "status": "completed"}


def handoff_node(state: IntakeState) -> dict:
    return {"outcome": "HANDOFF", "status": "completed"}


def route_from_gate(state: IntakeState) -> str:
    return state.get("route", "HOLD")


def route_from_approval(state: IntakeState) -> str:
    return "proceed" if state.get("outcome") == "PROCEED" else "blocked"


# ------------------------------------------------------- graph builders

def build_langgraph():
    g = StateGraph(IntakeState)
    g.add_node("intake", intake_node)
    g.add_node("qualification", qualification_node)
    g.add_node("gate", gate_node)
    g.add_node("approval", approval_node)
    g.add_node("proceed", proceed_node)
    g.add_node("blocked", blocked_node)
    g.add_node("handoff", handoff_node)
    g.add_edge(START, "intake")
    g.add_edge("intake", "qualification")
    g.add_edge("qualification", "gate")
    g.add_conditional_edges("gate", route_from_gate, {
        "APPROVAL_REQUIRED": "approval",
        "HOLD": "blocked",
        "HANDOFF": "handoff",
    })
    g.add_conditional_edges("approval", route_from_approval, {
        "proceed": "proceed",
        "blocked": "blocked",
    })
    g.add_edge("proceed", END)
    g.add_edge("blocked", END)
    g.add_edge("handoff", END)
    return g.compile(checkpointer=InMemorySaver())


_GRAPH = None


def _get_graph():
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_langgraph()
    return _GRAPH


def _run_adapter(turns, human_approved):
    """Deterministic local runner: identical state, nodes, and edges."""
    state: IntakeState = {"turns": list(turns), "human_approved": human_approved}
    for node in (intake_node, qualification_node, gate_node):
        state.update(node(state))
    route = route_from_gate(state)
    if route == "APPROVAL_REQUIRED":
        state.update(approval_node(state))
        nxt = route_from_approval(state)
        state.update((proceed_node if nxt == "proceed" else blocked_node)(state))
    elif route == "HANDOFF":
        state.update(handoff_node(state))
    else:
        state.update(blocked_node(state))
    return state


def run_case(turns, human_approved=None, thread_id="case-1"):
    """Run one simulated case. Returns the final state dict.

    human_approved: True = a person approves at the interrupt,
    False = denied, None = no decision yet (stops at APPROVAL_REQUIRED).
    """
    turns = list(turns)
    if MODE != "langgraph":
        return _run_adapter(turns, human_approved)
    graph = _get_graph()
    config = {"configurable": {"thread_id": thread_id}}
    result = graph.invoke({"turns": turns}, config)
    if "__interrupt__" in result:
        if human_approved is None:
            snapshot = graph.get_state(config).values
            snapshot = dict(snapshot)
            snapshot.update({"outcome": "APPROVAL_REQUIRED",
                             "status": "awaiting_approval"})
            return snapshot
        result = graph.invoke(Command(resume=bool(human_approved)), config)
    return dict(result)


if __name__ == "__main__":
    demo = [
        "I'm Dana, our deviation backlog is eating 20 hours a week",
        "We have $5,000 approved for a pilot",
        "Call me at 215-555-0142",
    ]
    print("MODE:", MODE)
    print("No decision yet:", run_case(demo, None, "demo-pending")["outcome"])
    print("Approved:       ", run_case(demo, True, "demo-approved")["outcome"])
    print("Pain only:      ",
          run_case(["Our CAPA backlog is overdue"], None, "demo-hold")["outcome"])
