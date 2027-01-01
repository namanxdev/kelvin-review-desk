"""Additional checks at the inbox, export and browser boundaries."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from review_desk.privacy import mask, read_inbox
from review_desk.queue import build_queue
from review_desk.render import render


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "masked-inbox.json"


class DeskBoundaries(unittest.TestCase):
    def setUp(self):
        self.input = read_inbox(EXAMPLE)
        self.export = self.input["open_tickets_export"]
        self.message = self.input["inbox"][4]
        self.input["inbox"] = [self.message]

    def test_redaction_before_matching_and_for_escaped_input(self):
        # The first five digits of a sensitive number must never become
        # a valid ticket, even if the input contains escaped digits.
        sensitive = "4008" + "7" * 8
        self.message["body"] = "Status SR-" + sensitive
        packed = json.dumps(self.input).replace(sensitive, r"\u0034" + sensitive[1:])
        with TemporaryDirectory() as work:
            path = Path(work) / "inbox.json"
            path.write_text(packed, encoding="utf-8")
            redacted = read_inbox(path)
        self.assertEqual(redacted["inbox"][0]["body"], "Status SR-[AADHAAR]")
        result = build_queue(redacted)["messages"][0]
        self.assertIsNone(result["source_row"])
        self.assertIsNone(result["draft"])

    def test_common_sensitive_formats_and_idempotence(self):
        for sep in ["", " ", "-", "\u00a0", ".", "/", ",", "_", " / "]:
            aadhaar = sep.join(["0012", "3456", "7890"])
            local = sep.join(["91234", "56789"])
            value = mask(f"{aadhaar} / {local} / +91{sep}{local}")
            self.assertEqual(value, "[AADHAAR] / [PHONE] / [PHONE]")
            self.assertEqual(value, mask(value))

    def test_masking_includes_integer_values_and_field_names(self):
        identity = "1234" * 3
        mobile = "90876" * 2
        with TemporaryDirectory() as work:
            path = Path(work) / "input.json"
            path.write_text(json.dumps({identity: [int(mobile)], mobile: int(identity)}))
            masked = read_inbox(path)
        self.assertEqual(masked, {"[AADHAAR]": ["[PHONE]"], "[PHONE]": "[AADHAAR]"})

    def test_status_subject_cannot_override_unfamiliar_or_risky_content(self):
        for body, intent in [
            ("Fridge chhune par current lagta hai", "safety"),
            ("Unit se dhuan nikal raha hai", "safety"),
            ("plug is sparkng and there is smoek", "safety"),
            ("zaroorat nahi hai, technician mat bhejna", "cancellation"),
            ("not home that day, come on the 16th instead", "reschedule"),
            ("Paisa wapas karo warna upbhokta forum", "legal_threat"),
            ("technician ne gaali di aur 500 rupaye maange", "misconduct"),
            ("Please check this unexpected issue", "unknown"),
            ("Do you sell a spare remote?", "unknown"),
        ]:
            with self.subTest(body=body):
                self.message.update(subject="Status SR-40087", body=body)
                result = build_queue(self.input)["messages"][0]
                self.assertIsNone(result["draft"])
                self.assertEqual(result["intent"], intent)
                if intent == "safety":
                    self.assertEqual(result["priority"], "urgent")

    def test_short_hinglish_query_is_actionable(self):
        self.message.update(subject="Technician kb ayega", body="sr40087")
        result = build_queue(self.input)["messages"][0]
        self.assertEqual(result["language"], "hi-Latn")
        self.assertIn("Namaste", result["draft"])

    def test_ambiguous_or_invalid_export_never_leads_to_a_draft(self):
        row = self.export["tickets"][0]
        for records in [
            [row, row],
            [dict(row, slot=None)],
            [dict(row, slot="14:00-11:00")],
            [dict(row, visit_date="2026-02-30")],
            [dict(row, status="unknown")],
        ]:
            with self.subTest(records=records):
                self.export["tickets"] = records
                result = build_queue(self.input)["messages"][0]
                self.assertEqual(result["decision"], "human")
                self.assertIsNone(result["draft"])

    def test_never_match_a_ticket_prefix_with_an_attached_suffix(self):
        for suffix in ("#9", "+9", "–7", ".6", "/5", "_9", " 4", "X"):
            with self.subTest(suffix=suffix):
                self.message["body"] = f"Status SR-40087{suffix}?"
                result = build_queue(self.input)["messages"][0]
                self.assertIsNone(result["source_row"])
                self.assertIsNone(result["draft"])
        self.message["body"] = "Please check the status (sr 40087)."
        self.assertIsNotNone(build_queue(self.input)["messages"][0]["draft"])

    def test_timezones_and_future_export(self):
        self.message["received"] = "2026-12-11T01:29:00Z"  # One minute before export
        result = build_queue(self.input)["messages"][0]
        self.assertEqual(result["export_age_minutes"], -1)
        self.assertIsNone(result["draft"])
        self.message["received"] = "2026-12-11T01:31:00Z"
        result = build_queue(self.input)["messages"][0]
        self.assertEqual(result["export_age_minutes"], 1)
        self.assertIsNotNone(result["draft"])

    def test_untrusted_message_cannot_close_data_element(self):
        payload = '</script><script>throw "bad";</script>'
        self.message["subject"] = payload
        queue = build_queue(self.input)
        html, report = render(queue)
        self.assertNotIn(payload, html)
        self.assertEqual(json.loads(report)["messages"][0]["subject"], payload)
        self.assertIn("default-src 'none'", html)
        self.assertIn("form-action 'none'", html)
        self.assertNotIn("mailto:", html.lower())

    def test_ids_and_order_are_stable_on_rerun(self):
        queue = build_queue(self.input)
        self.assertEqual(build_queue(self.input), queue)
        self.message["body"] += " Thanks!"
        self.assertNotEqual(build_queue(self.input)["dataset_id"], queue["dataset_id"])
