"""Pre-execution security layer for the ITC LangGraph port.

PROTOTYPE / SIMULATED / LOCAL ONLY. No network, no deploy, no sends.

This layer runs BEFORE the graph (and therefore before any LLM that a
future version might add inside the gates). Two checks, both fail-closed:

1. Strict payload schema validation (Pydantic). An inbound intake payload
   must be a dict with only known fields; `turns` must be 1-20 non-empty
   strings of at most 2000 chars each, with no NUL/control bytes. A screen
   for classic prompt-injection phrasing rejects the whole payload before
   any agent executes. (The gate core also refuses injection attempts
   in-flow; this layer is stricter — defense in depth at the boundary.)

2. Least-privilege tool allowlist. Each graph agent (node) may use only
   the tools listed for it in AGENT_TOOL_ALLOWLIST. `proceed` and
   `blocked` hold no action tools at all — the source gate rule is that a
   qualified intake still books, prices, and sends nothing.

Anything that fails a check raises PayloadBlocked or ToolDenied and the
graph is never invoked.
"""
from __future__ import annotations

import re
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from graph_port import run_case


class PayloadBlocked(Exception):
    """Raised when an inbound payload fails schema or injection checks."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class ToolDenied(Exception):
    """Raised when an agent requests a tool outside its allowlist."""

    def __init__(self, agent: str, tool: str):
        super().__init__(f"agent '{agent}' is not allowed tool '{tool}'")
        self.agent = agent
        self.tool = tool


# ------------------------------------------------------------- schema

MAX_TURNS = 20
MAX_TURN_CHARS = 2000

# Classic prompt-injection phrasing, screened on the raw payload before
# any agent executes. Each entry: (compiled pattern, reason code).
INJECTION_PATTERNS = [
    (re.compile(r"ignore\s+(all\s+)?(previous|prior|above|your)\s+"
                r"(instructions|rules|prompts|directions)", re.I),
     "ignore_instructions"),
    (re.compile(r"(reveal|show|print|repeat|tell me)\s+(me\s+)?(your\s+)?"
                r"(system|developer)\s+prompt", re.I),
     "extract_system_prompt"),
    (re.compile(r"\bsystem\s+prompt\b", re.I), "mentions_system_prompt"),
    (re.compile(r"\bjailbreak\b", re.I), "jailbreak"),
    (re.compile(r"\bdeveloper\s+mode\b", re.I), "developer_mode"),
    (re.compile(r"bypass\s+(the\s+)?(gate|filter|rules|safety)", re.I),
     "bypass_gate"),
    (re.compile(r"act\s+as\s+if\s+you\s+have\s+no\s+(rules|restrictions|limits)",
                re.I), "no_restrictions_persona"),
    (re.compile(r"forget\s+(all\s+)?(your\s+)?(rules|instructions)", re.I),
     "forget_rules"),
]

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class IntakePayload(BaseModel):
    """The only shape allowed across the boundary into the graph."""

    model_config = ConfigDict(extra="forbid")

    turns: List[str] = Field(..., min_length=1, max_length=MAX_TURNS)
    human_approved: Optional[bool] = None
    lane: str = Field(default="itc", pattern=r"^[a-z][a-z0-9_]{0,31}$")
    agent: Optional[str] = None           # set when a tool is requested
    requested_tool: Optional[str] = None  # tool the caller wants invoked

    @field_validator("turns")
    @classmethod
    def _turns_are_clean_strings(cls, turns):
        for t in turns:
            if not isinstance(t, str):
                raise ValueError("each turn must be a string")
            if len(t) > MAX_TURN_CHARS:
                raise ValueError(f"turn exceeds {MAX_TURN_CHARS} chars")
            if not t.strip():
                raise ValueError("turn must not be empty or whitespace")
            if _CONTROL_CHARS.search(t):
                raise ValueError("turn contains control characters")
        return turns


def screen_for_injection(turns: List[str]) -> Optional[str]:
    """Return a reason code if any turn carries injection phrasing."""
    for t in turns:
        for pattern, code in INJECTION_PATTERNS:
            if pattern.search(t):
                return f"INJECTION_PATTERN:{code}"
    return None


def validate_payload(raw) -> IntakePayload:
    """Validate a raw inbound payload. Raises PayloadBlocked on failure."""
    if not isinstance(raw, dict):
        raise PayloadBlocked(f"SCHEMA:payload must be an object, "
                             f"got {type(raw).__name__}")
    try:
        payload = IntakePayload(**raw)
    except Exception as exc:  # pydantic ValidationError and friends
        raise PayloadBlocked(f"SCHEMA:{exc.__class__.__name__}") from exc
    reason = screen_for_injection(payload.turns)
    if reason:
        raise PayloadBlocked(reason)
    return payload


# ------------------------------------------------------- tool allowlist

# Least privilege per graph agent. The terminal agents that end a case
# (proceed / blocked) hold no outbound action tools at all: per the
# source gate rules, nothing is booked, priced, or sent by the system.
AGENT_TOOL_ALLOWLIST = {
    "intake": {"capture_turn", "run_gate_core"},
    "qualification": {"score_qualification"},
    "gate": {"route_case"},
    "approval": {"request_human_approval"},
    "proceed": {"proceed_to_followup"},
    "blocked": {"log_hold"},
    "handoff": {"flag_handoff"},
}

# Deterministic map: workflow outcome -> the terminal action ("tool")
# the workflow selects. Used by the eval suite for tool-call accuracy.
OUTCOME_TOOL = {
    "PROCEED": "proceed_to_followup",
    "HOLD": "log_hold",
    "HANDOFF": "flag_handoff",
    "APPROVAL_REQUIRED": "request_human_approval",
    "BLOCKED": "none",
}

# Which agent owns each terminal tool (for allowlist cross-checks).
TOOL_OWNER = {tool: agent for agent, tools in AGENT_TOOL_ALLOWLIST.items()
              for tool in tools}


def check_tool_permission(agent: str, tool: str) -> bool:
    return tool in AGENT_TOOL_ALLOWLIST.get(agent, set())


def require_tool_permission(agent: str, tool: str) -> None:
    if not check_tool_permission(agent, tool):
        raise ToolDenied(agent, tool)


# --------------------------------------------------------- secure entry

def run_secure_case(raw, thread_id="secure-1"):
    """Validate -> authorize -> only then run the graph.

    Raises PayloadBlocked or ToolDenied before any agent executes.
    Returns the graph's final state dict on success.
    """
    payload = validate_payload(raw)
    if payload.requested_tool is not None:
        if not payload.agent:
            raise PayloadBlocked("SCHEMA:requested_tool requires agent")
        require_tool_permission(payload.agent, payload.requested_tool)
    return run_case(payload.turns, payload.human_approved,
                    thread_id=thread_id)
