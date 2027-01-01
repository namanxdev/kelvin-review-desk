"""Conservative, local routing for an already masked message."""

import re
from datetime import datetime


# Find *every* SR mention before accepting a number. A malformed second
# reference must not quietly turn a multi-ticket email into an exact match.
SR_MARKER = re.compile(r"\bsr(?![a-z])")
REFERENCE = re.compile(
    r"(?<![\w/-])sr[ \t]*-?[ \t]*([0-9]{5})"
    # Only sentence punctuation can intervene before the next word boundary.
    # An attached suffix (including #9 or +9) is part of a malformed ID.
    r"""(?=[.,:;!?\])}"'”’]*(?:\s|$))(?![ \t]+\d)"""
)


def _match(text: str, tickets: list[dict]) -> tuple[str | None, dict | None, str]:
    ids = set()
    for marker in SR_MARKER.finditer(text):
        match = REFERENCE.match(text, marker.start())
        if not match:
            return None, None, "Malformed ticket number. Ask for the complete SR reference."
        ids.add("SR-" + match[1])
    if not ids:
        return None, None, "No ticket number. Ask for the complete SR reference."
    if len(ids) != 1:
        return None, None, "Multiple ticket numbers. Check which service request is meant."

    ticket = ids.pop()
    rows = [row for row in tickets if row["ticket"] == ticket]
    if not rows:
        return ticket, None, f"{ticket} is missing from the export. Verify it with service operations."
    if len(rows) > 1:
        return ticket, None, "Duplicate rows in the export. Check which record is current."
    return ticket, rows[0], ""


# Ordered handoffs take precedence over *any* indication of a status request,
# including a forwarded subject line or an otherwise valid ticket number.
HANDOFFS = (
    (
        "safety", "urgent",
        r"safe(?:ty)?|unsafe|danger\w*|fire|sparks?|sparking|smok\w*|burn\w*|shock\w*|"
        r"electrocut\w*|overheat\w*|short[ -]?circuit\w*|gas[ -]leak\w*|leaking gas|"
        r"smell of gas|injur\w*|explo(?:d|s)\w*|hazard\w*|aag|sparkn?g|smoek|"
        r"dhua+n?|current lag\w*|kar[ae]nt|jhatk\w*|chingaari|jalne ki",
        "Possible safety hazard. Escalate immediately to the safety team.",
    ),
    (
        "legal_threat", "high",
        r"(?:consumer|upbhokta) (?:forum|court|commission|helpline|protection)|legal|court|lawyer|advocate|"
        r"sue|suing|lawsuit|litigation|police|file a case|take action against",
        "Possible legal escalation. Refer to a lead before responding.",
    ),
    (
        "misconduct", "high",
        r"misconduct|misbehav\w*|behaviou?r|harass\w*|rude|abus\w*|bribe\w*|cash|"
        r"extra (?:charge\w*|money|payment)|unprofessional|threaten\w*|theft|fraud\w*|"
        r"assault\w*|intimidat\w*|disrespectful|insult\w*|badmash|badtameezi|ga+li|rupaye maang\w*",
        "Possible staff misconduct. Refer the complaint to a supervisor.",
    ),
    (
        "cancellation", "high",
        r"cancel\w*|call off|stop (?:my |the )?(?:service|visit)|radd|mat (?:aana|bhejo|bhejna)",
        "Cancellation request. Verify and handle it in the service system.",
    ),
    (
        "documents", "high",
        r"aadh?aar|aadhar|identity document\w*|documents?|attachment\w*|warranty",
        "Documents or warranty claim. Check privately before acknowledging receipt.",
    ),
    (
        "refund", "normal", r"refund\w*|money back|reimburse\w*|pais[ae] wapas",
        "Refund request. Check the order and payment records separately.",
    ),
    (
        "billing", "normal", r"invoices?|payment|billing",
        "Billing enquiry. Route to accounts for verification.",
    ),
    (
        "sales", "normal", r"partnership|sales pitch|book a demo",
        "Sales outreach. Review separately from service requests.",
    ),
    (
        "booking", "normal", r"book (?:a |an |my )?(?:install\w*|service|visit|appointment)|new installation",
        "New booking. Check installation or service options with the team.",
    ),
    (
        "reschedule", "normal", r"reschedul\w*|postpone\w*|not home|instead|change (?:my |the )?(?:date|slot|time)",
        "Schedule change. Check available slots and confirm the request manually.",
    ),
)

HINGLISH = re.compile(
    r"\b(?:ka?b|aa?ye?ga|aayenge|hoga|hogi|hai|hain|mera|meri|mere|kya|batao|bataye|"
    r"bataiye|bhaiya|nahi|kal|karna|karo|kahan|mujhe|abhi)\b"
)
STATUS = re.compile(
    r"\b(?:status|any update|eta|(?:visit|service) date|where is (?:my |the )?technician|"
    r"when .{0,60}?(?:visit|service|technician|arriv\w*|scheduled|come)|"
    r"confirm (?:the )?(?:date|slot)|is it (?:confirmed for )?tomorrow|"
    r"ka?b (?:aa?ye?ga|aayenge|hoga|hogi))\b"
)

# A subject like "Status" is weak evidence. Keep this small and default to a
# person if any words fall outside routine service enquiries and follow-ups.
ROUTINE_WORDS = """
a about ac again and any appointment are arrive arrival at be between booked call called
can check come confirm confirmed could customer date day disappointed do earlier email
eta following for from give happen has he hello hi i is it kindly latest leave let live
mail me my need no nobody not now of off on or please plz provide repair request schedule
scheduled service share slot status still take technician tell thanks that the third ticket
this time to today tomorrow took up update very visit wait waiting was when where will
window work would you your know expected send support team dear here what help
fridge refrigerator microwave washer dishwasher washing machine chimney purifier water
abhi aaega aayega aayenge ayega ayga aayga batao bataye bataiye bhaiya hai hain hoga
hogi ka kab kal kar karna karo kb ki ko kya mera mere meri mujhe nahi rahe se kahan
""".split()
UNKNOWN = "Unclear intent. Read the message and decide how to respond."
UNFAMILIAR = "This request includes unfamiliar wording. Check the whole message before replying."


def _routine(text: str) -> bool:
    without_ref = REFERENCE.sub(" ", text)
    without_ref = re.sub(r"\bre:", " ", without_ref)
    return all(word in ROUTINE_WORDS for word in re.findall(r"[^\W\d_]+", without_ref))


def status_reply(
    row: dict, received: datetime, exported: datetime, hinglish: bool
) -> tuple[str, str, str | None]:
    """Return review priority, reason and an optional export-grounded draft."""
    if exported > received:
        return "normal", "Export is newer than this email. Verify the timeline.", None

    ticket = row["ticket"]
    status = row["status"]
    date, slot = row["visit_date"], row["slot"]
    if status == "scheduled":
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date or "") or not re.fullmatch(
            r"[0-9]{2}:[0-9]{2}-[0-9]{2}:[0-9]{2}", slot or ""
        ):
            return "normal", "Missing or malformed visit details. Check the appointment.", None
        try:
            # Service slots are local to the export's timezone.
            start, end = [
                datetime.strptime(f"{date} {t}", "%Y-%m-%d %H:%M").replace(tzinfo=exported.tzinfo)
                for t in slot.split("-")
            ]
        except ValueError:
            return "normal", "Invalid visit details. Check the appointment.", None
        if end <= start or received >= end:
            return "high", "The visit window is invalid or has passed. Check with dispatch.", None

        active = received >= start
        if hinglish:
            intro = "Intezaar ke liye maaf kijiye." if active else "Namaste!"
            draft = (
                f"{intro} Hamare record ke hisaab se {ticket} ki visit {date} ko "
                f"{slot} ke slot mein scheduled hai. Exact arrival time record mein nahi hai."
            )
        else:
            intro = "I'm sorry for the wait." if active else "Hello!"
            draft = (
                f"{intro} Our service record lists your visit for {ticket} on {date} "
                f"({slot}). The record doesn't show a live arrival estimate."
            )
        if active:
            return "high", "Visit window was underway at receipt. Check with dispatch.", draft
        return "normal", "Visit window was upcoming at receipt. Check the recorded slot.", draft

    if date is None and slot is None:
        if status == "unassigned":
            draft = (
                f"Namaste! Intezaar ke liye maaf kijiye. Hamare record mein {ticket} par abhi "
                "technician assign nahi hua hai. Visit ki date aur time bhi listed nahi hain."
                if hinglish else
                f"Hello, our service record for {ticket} shows no technician assigned yet. "
                "There is no visit date or time listed."
            )
            return "normal", "Technician unassigned. No appointment time to share.", draft
        if status == "awaiting_part":
            draft = (
                f"Namaste! Hamare record ke hisaab se {ticket} ke liye ek part ka intezaar hai. "
                "Visit ki date aur time abhi listed nahi hain."
                if hinglish else
                f"Hello, our service record shows we're waiting for a part for {ticket}. "
                "There is no visit date or time listed yet."
            )
            return "normal", "Awaiting a part. No appointment time to share.", draft
    return "normal", "Check the ticket manually before sharing this status.", None


def analyze(message: dict, tickets: list[dict], exported_at: str) -> dict:
    text = f"{message['subject']}\n{message['body']}".lower()
    ticket, row, issue = _match(text, tickets)
    # Collapse line wrapping only after strict ticket parsing.
    text = " ".join(text.split())
    hinglish = bool(HINGLISH.search(text))
    result = {
        "ticket_id": ticket,
        "source_row": row,
        "language": "hi-Latn" if hinglish else "en",
        "intent": "unknown",
        "priority": "normal",
        "reason": UNKNOWN,
        "draft": None,
    }
    for intent, priority, pattern, reason in HANDOFFS:
        if re.search(rf"\b(?:{pattern})\b", text):
            return {**result, "intent": intent, "priority": priority, "reason": reason}

    if not STATUS.search(text):
        return result
    result["intent"] = "status"
    if row is None:
        result["reason"] = issue
        return result
    if not _routine(text):
        return {**result, "intent": "unknown", "reason": UNFAMILIAR}

    result["priority"], result["reason"], result["draft"] = status_reply(
        row, datetime.fromisoformat(message["received"]), datetime.fromisoformat(exported_at), hinglish
    )
    return result
