"""Compile the review rules for local, one-message trials in the HTML file."""

from datetime import datetime

from . import routing
from .privacy import NUMBER


def _plan(message: dict, exported: datetime) -> dict:
    """Build time-dependent outcomes only for eligible, matched records.

    A trial is independent of the inbox. An existing handoff stays blocked.
    All wording, eligibility and time limits come from the Python router.
    """
    row = message["source_row"]
    if not row or message["decision"] != "draft":
        return {"blocked": message["reason"]}

    def at(instant):
        priority, reason, english = routing.status_reply(row, instant, exported, False)
        hinglish = routing.status_reply(row, instant, exported, True)[2]
        return {"priority": priority, "reason": reason, "en": english, "hi-Latn": hinglish}

    plan = {"initial": at(exported)}
    if row["status"] == "scheduled":
        # A scheduled draft has already passed date and slot validation.
        for event, clock in zip(("start", "end"), row["slot"].split("-")):
            stamp = datetime.fromisoformat(row["visit_date"] + "T" + clock).replace(tzinfo=exported.tzinfo)
            plan[event] = {"at": stamp.isoformat(), "outcome": at(stamp)}
    return plan


def browser_rules(queue: dict) -> dict:
    exported = datetime.fromisoformat(queue["exported_at"])
    latest = {case["latest_id"] for case in queue["cases"]}
    return {
        "number": NUMBER.pattern,
        "marker": routing.SR_MARKER.pattern,
        "reference": routing.REFERENCE.pattern,
        "handoffs": routing.HANDOFFS,
        "hinglish": routing.HINGLISH.pattern,
        "status": routing.STATUS.pattern,
        "vocabulary": routing.ROUTINE_WORDS,
        "unknown": routing.UNKNOWN,
        "unfamiliar": routing.UNFAMILIAR,
        "plans": {
            m["id"]: _plan(m, exported) for m in queue["messages"]
            if m["id"] in latest and m["source_row"]
        },
    }
