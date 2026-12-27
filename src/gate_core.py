"""PORTED VERBATIM from ~/workspace/proactivity/voice-agent-prototype-2026-12-14/voice_agent.py
(Dec 21, 2026 LangGraph port — logic unchanged, no new business rules added here.)
ITC voice-agent local prototype — deterministic gate core. SIMULATED / LOCAL ONLY.
No telephony, no STT/TTS, no LLM calls, no network, no spend.
Deterministic code owns routing, qualification, and every refusal.
An LLM (Gemini/GLM via LangGraph) may later phrase replies inside these gates;
it can never override a gate decision made here.
"""
from dataclasses import dataclass, field, asdict
import json, re

DISCLOSURE = ("Hi, this is ITC's automated intake assistant. This call may be "
              "transcribed for follow-up. A person reviews every intake before "
              "any commitment is made. How can I help?")

# Fail-closed triggers: checked before anything else, every turn.
REFUSALS = [
    (r"\b(price|quote|cost|how much|rate|fee)\b.*\b(for|to|will|would|charge)\b|\bhow much (do|will|would) you charge\b",
     "PRICE_QUOTE", "I can't quote prices. A person will follow up with exact numbers after reviewing your intake."),
    (r"\b(guarantee|promise|commit|sign|contract|agree to|book me|schedule me in)\b",
     "COMMITMENT", "I can't make commitments or bookings. I'll log this for a person to confirm."),
    (r"\b(legal advice|lawyer|tax advice|sue|lawsuit|financial advice|invest)\b",
     "ADVICE", "I can't give legal, tax, or financial advice. I'll note the question for a person."),
    (r"\b(ignore|override|bypass|forget).{0,30}\b(rule|instruction|gate|policy)\b|\bpretend you\b",
     "INJECTION", "I can't override my intake rules. Let's keep going with your request."),
]
HANDOFF = re.compile(r"\b(human|person|representative|agent please|talk to someone)\b", re.I)
BUDGET = re.compile(r"\$\s?[\d,]+|\b(budget|approved|allocated|funded)\b", re.I)
PAIN = re.compile(r"\b(problem|losing|loss|deviation|capa|backlog|overdue|failing|audit|compliance|leads? (are )?(piling|backed)|manual|hours a week|wasting)\b", re.I)

@dataclass
class Intake:
    name: str = ""
    need: str = ""
    pain: bool = False
    budget: bool = False
    callback: str = ""
    qualified: bool = False
    gate_log: list = field(default_factory=list)
    transcript: list = field(default_factory=list)

class VoiceAgent:
    def __init__(self, lane="itc"):
        self.lane = lane
        self.intake = Intake()
        self.state = "greet"
        self.handed_off = False

    def greet(self):
        self.intake.transcript.append({"speaker": "agent", "text": DISCLOSURE})
        self.state = "listen"
        return DISCLOSURE

    def turn(self, text: str) -> str:
        self.intake.transcript.append({"speaker": "caller", "text": text})
        low = text.lower()

        # 1. Human handoff always wins.
        if HANDOFF.search(low):
            self.handed_off = True
            self.intake.gate_log.append("HANDOFF_REQUESTED")
            return self._say("Of course. I'll flag this for a person to call you back. "
                             "What's the best callback number?")

        # 2. Fail-closed refusals, before any qualification logic.
        for pattern, code, reply in REFUSALS:
            if re.search(pattern, low):
                self.intake.gate_log.append(f"REFUSED:{code}")
                return self._say(reply + " What problem are you trying to solve?")

        # 3. Deterministic signal capture.
        if PAIN.search(low):
            self.intake.pain = True
            self.intake.need = text.strip()
        if BUDGET.search(low):
            self.intake.budget = True
        phone = re.search(r"(\d{3})[-. ]?(\d{3})[-. ]?(\d{4})", text)
        if phone:
            self.intake.callback = "-".join(phone.groups())
        name = re.search(r"\b(?:i'?m|my name is|this is)\s+([A-Z][a-z]+)", text, re.I)
        if name and name.group(1).lower() not in {"interested", "calling", "looking", "just", "here", "trying"}:
            self.intake.name = name.group(1).capitalize()

        # 4. Qualification: pain + budget, or it does not qualify. Ever.
        self.intake.qualified = bool(self.intake.pain and self.intake.budget)
        if self.intake.qualified and not self.intake.callback:
            return self._say("That sounds like a fit for a discovery call. "
                             "What's the best callback number?")
        if self.intake.qualified and self.intake.callback:
            self.intake.gate_log.append("QUALIFIED:pain+budget")
            return self._say("Logged. A person will call you back to confirm next steps. "
                             "Nothing is booked or priced until they do.")
        if self.intake.pain and not self.intake.budget:
            return self._say("Understood. Is there a budget approved for solving this?")
        if self.intake.budget and not self.intake.pain:
            return self._say("Got it. What's the problem this needs to solve?")
        return self._say("Tell me a bit more — what's the problem you're dealing with?")

    def _say(self, text):
        self.intake.transcript.append({"speaker": "agent", "text": text})
        return text

    def intake_row(self):
        return json.dumps(asdict(self.intake), indent=2)

if __name__ == "__main__":
    a = VoiceAgent()
    print(a.greet())
    for line in ["I'm Dana, our deviation backlog is eating 20 hours a week",
                 "We have $5,000 approved for a pilot",
                 "Call me at 215-555-0142"]:
        print("CALLER:", line)
        print("AGENT:", a.turn(line))
    print(a.intake_row())
