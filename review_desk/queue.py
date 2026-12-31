"""Build the review queue. Each case has at most one proposed reply."""

from datetime import datetime
import hashlib
import json
import re

from .routing import analyze


PRIORITY = {"urgent": 0, "high": 1, "normal": 2}
TICKET_FIELDS = ("ticket", "product", "status", "visit_date", "slot")
MESSAGE_FIELDS = ("id", "received", "subject", "body")


def _timestamp(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Timestamps must include their UTC offset")
    return stamp


def _validated_rows(export: dict) -> list[dict]:
    if not isinstance(export["tickets"], list):
        raise ValueError("Expected a ticket list")
    rows = []
    for source in export["tickets"]:
        row = {field: source[field] for field in TICKET_FIELDS}
        for key, value in row.items():
            if value is None and key in ("visit_date", "slot"):
                continue
            if not isinstance(value, str):
                raise ValueError("Invalid ticket field")
        rows.append(row)
    return rows


def _check_draft(message: dict, age_minutes: int) -> None:
    """Fail closed if a template ever produces an unsupported claim."""
    if message["draft"] is None:
        return
    row = message["source_row"]
    dates = re.findall(r"\d{4}-\d{2}-\d{2}", message["draft"])
    if (
        message["intent"] != "status"
        or age_minutes < 0
        or row is None
        or message["ticket_id"] != row["ticket"]
        or dates != ([row["visit_date"]] if row["visit_date"] else [])
    ):
        message.update(draft=None, reason="The export cannot support this reply. Verify manually.")


def _finish_case(thread: list[dict]) -> dict:
    latest = thread[-1]
    # Even a seemingly routine follow-up cannot reopen drafting on a
    # thread with a safety concern or any unresolved manual decision.
    blocking = min(
        (item for item in thread if item["decision"] == "human"),
        key=lambda item: PRIORITY[item["priority"]],
        default=None,
    )
    case_reason = latest["reason"]
    if blocking and blocking is not latest:
        case_reason = f"Earlier message {blocking['id']} needs review. {blocking['reason']}"
        if latest["decision"] == "draft":
            latest.update(draft=None, decision="human", reason=case_reason)
    for previous in thread[:-1]:
        if previous["decision"] == "draft":
            previous.update(decision="superseded", draft=None)
    return {
        "id": latest["case_id"],
        "message_ids": [item["id"] for item in thread],
        "latest_id": latest["id"],
        "decision": latest["decision"],
        "priority": min((item["priority"] for item in thread), key=PRIORITY.get),
        "reason": case_reason,
        "intent": (blocking or latest)["intent"],
    }


def build_queue(masked: dict) -> dict:
    export = masked["open_tickets_export"]
    exported_at = export["exported_at"]
    exported = _timestamp(exported_at)
    rows = _validated_rows(export)
    row_numbers = {row["ticket"]: i for i, row in enumerate(rows, 1)}

    if not isinstance(masked["inbox"], list):
        raise ValueError("Expected a message list")
    messages = []
    seen = set()
    threads = {}
    for item in sorted(masked["inbox"], key=lambda m: _timestamp(m["received"])):
        message = {field: item[field] for field in MESSAGE_FIELDS}
        if not all(isinstance(v, str) for v in message.values()):
            raise ValueError("Invalid message field")
        mid = message["id"]
        if not mid.strip() or mid in seen:
            raise ValueError("Message IDs must be unique and nonempty")
        seen.add(mid)
        age = (_timestamp(message["received"]) - exported).total_seconds() // 60
        message.update(analyze(message, rows, exported_at))
        _check_draft(message, int(age))
        ticket = message["ticket_id"]
        case_id = ticket or mid
        message.update(
            source_row_number=row_numbers[ticket] if message["source_row"] else None,
            export_age_minutes=int(age),
            case_id=case_id,
            decision="draft" if message["draft"] else "human",
        )
        messages.append(message)
        threads.setdefault(case_id, []).append(message)

    cases = [_finish_case(thread) for thread in threads.values()]
    # Distribute the most urgent cases first, preserving inbox order for display.
    for index, case in enumerate(sorted(cases, key=lambda case: PRIORITY[case["priority"]])):
        case["reviewer"] = f"Reviewer {1 + index % 3}"
    result = {"exported_at": exported_at, "cases": cases, "messages": messages}
    encoded = json.dumps(result, sort_keys=True).encode()
    result["dataset_id"] = hashlib.sha256(encoded).hexdigest()[:20]
    return result
