"""Exercise the real CLI, including the two artifacts the reviewers receive."""

from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "masked-inbox.json"
ORIGINAL = ROOT / "client-inbox.json"
AADHAAR = re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def run_desk(source):
    with TemporaryDirectory() as work:
        output = Path(work) / "out"
        if isinstance(source, dict):
            fixture = Path(work) / "sample.json"
            fixture.write_text(json.dumps(source), encoding="utf-8")
            source = fixture
        proc = subprocess.run(
            [sys.executable, "-m", "review_desk", "--input", source, "--output", output],
            cwd=ROOT, capture_output=True, timeout=15,
        )
        # Avoid echoing leaked values to test reports, even on assertion failures.
        streams = [proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")]
        files = {f.name: f.read_text(encoding="utf-8") for f in output.rglob("*") if f.is_file()}
        for text in [*streams, *files.values()]:
            if AADHAAR.search(text) or PHONE.search(text):
                raise AssertionError("Unmasked identity or phone number in CLI output or files")
        proc.check_returncode()
        return json.loads(files["review.json"]), files["index.html"]


class DeskAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(SAMPLE.read_text(encoding="utf-8"))
        cls.export = cls.fixture["open_tickets_export"]
        cls.data, cls.html = run_desk(ORIGINAL if ORIGINAL.exists() else SAMPLE)
        cls.messages = {msg["id"]: msg for msg in cls.data["messages"]}

    def probe(self, *messages):
        data, _ = run_desk({**self.fixture, "inbox": messages})
        return data["messages"]

    def test_both_artifacts_cover_all_messages_once(self):
        embedded = re.search(
            r'<script type="application/json" id="review-data">(.*?)</script>', self.html, re.S,
        )
        self.assertIsNotNone(embedded)
        self.assertEqual(json.loads(embedded[1]), self.data)
        expected = [f"m{i:02d}" for i in range(1, 25)]
        self.assertCountEqual((m["id"] for m in self.data["messages"]), expected)
        cases = self.data["cases"]
        self.assertEqual(len(cases), 21)
        self.assertCountEqual([mid for c in cases for mid in c["message_ids"]], expected)
        self.assertEqual({c["reviewer"] for c in cases}, {f"Reviewer {i}" for i in range(1, 4)})
        threads = {c["id"]: c["message_ids"] for c in cases}
        self.assertEqual(threads["SR-40112"], ["m01", "m07", "m15"])
        self.assertEqual(threads["SR-40099"], ["m12", "m22"])
        for case in cases:
            self.assertEqual(case["latest_id"], case["message_ids"][-1])
            for mid in case["message_ids"]:
                self.assertEqual(self.messages[mid]["case_id"], case["id"])
                if mid != case["latest_id"]:
                    self.assertIsNone(self.messages[mid]["draft"])

    def test_redaction_in_subject_and_body_without_checksum_filter(self):
        # Of two 12-digit values differing only in the last digit, at least one
        # must have an invalid checksum. Both require identical treatment.
        base = "3827" * 2 + "125"
        phone = "91378" * 2
        [msg] = self.probe({
            **self.fixture["inbox"][0],
            "subject": f"Aadhaar {base}0 or {base}1",
            "body": f"Call +91 {phone[:5]} {phone[5:]} or {phone}.",
        })
        self.assertEqual(msg["subject"].count("[AADHAAR]"), 2)
        self.assertEqual(msg["body"].count("[PHONE]"), 2)
        self.assertIn("[PHONE]", self.messages["m03"]["body"])
        self.assertIn("[AADHAAR]", self.messages["m08"]["body"])

    def test_each_export_age_uses_the_original_message_clock(self):
        self.assertEqual(self.data["exported_at"], self.export["exported_at"])
        snapshot = datetime.fromisoformat(self.export["exported_at"])
        for original in self.fixture["inbox"]:
            msg = self.messages[original["id"]]
            age = datetime.fromisoformat(original["received"]) - snapshot
            self.assertEqual(msg["received"], original["received"])
            self.assertEqual(msg["export_age_minutes"], age.total_seconds() // 60)

    def test_drafts_only_use_the_matching_export_row(self):
        drafted = {mid for mid, msg in self.messages.items() if msg["draft"]}
        self.assertEqual(drafted, {"m04", "m05", "m09", "m10", "m15", "m17", "m19", "m22", "m24"})
        for mid in drafted:
            with self.subTest(message=mid):
                msg = self.messages[mid]
                self.assertEqual(msg["decision"], "draft")
                self.assertGreater(msg["source_row_number"], 0)
                row = self.export["tickets"][msg["source_row_number"] - 1]
                self.assertEqual(msg["source_row"], row)
                self.assertEqual(msg["ticket_id"], row["ticket"])
                self.assertIn(row["ticket"][3:], msg["body"])
                expected = {row["visit_date"]} if row["visit_date"] else set()
                self.assertEqual(set(ISO_DATE.findall(msg["draft"])), expected)
                if row["slot"]:
                    self.assertIn(row["slot"], msg["draft"])

    def test_customer_date_cannot_override_an_updated_export(self):
        msg = {**self.fixture["inbox"][4], "body": "Is SR-40087 scheduled on 2026-12-23?"}
        rows = [dict(self.export["tickets"][0], visit_date="2026-12-20")]
        data, _ = run_desk({
            **self.fixture, "inbox": [msg],
            "open_tickets_export": {**self.export, "tickets": rows},
        })
        self.assertEqual(ISO_DATE.findall(data["messages"][0]["draft"]), ["2026-12-20"])

    def test_hinglish_and_normalization(self):
        self.assertEqual(self.messages["m24"]["ticket_id"], "SR-40133")
        for mid in ("m04", "m24"):
            self.assertEqual(self.messages[mid]["language"], "hi-Latn")
            self.assertRegex(self.messages[mid]["draft"].lower(), r"\b(hai|hain|aapka|aapke|abhi)\b")

    def test_human_only_and_unmatched_requests(self):
        for mid in ("m03", "m11", "m13", "m14", "m20", "m21"):
            msg = self.messages[mid]
            self.assertEqual(msg["decision"], "human")
            self.assertIsNone(msg["draft"])
            self.assertTrue(msg["reason"].strip())
        for mid in ("m14", "m21"):
            self.assertIsNone(self.messages[mid]["source_row"])
            self.assertIsNone(self.messages[mid]["source_row_number"])

    def test_risk_overrides_status_even_with_a_valid_appointment(self):
        original = self.fixture["inbox"][0]
        for text in ("Burning smell", "Going to consumer forum", "Technician was rude", "Cancel"):
            with self.subTest(text=text):
                [msg] = self.probe({**original, "subject": text, "body": "Status SR-40112?"})
                self.assertEqual(msg["decision"], "human")
                self.assertIsNone(msg["draft"])

    def test_unknown_intent_and_invalid_references_fail_closed(self):
        original = self.fixture["inbox"][0]
        for body in ("Purple umbrella SR-40112", "Status SR-401120?", "Status SR-40112X?",
                     "Status SR-40112 and SR-40133?"):
            with self.subTest(body=body):
                [msg] = self.probe({**original, "subject": "Question", "body": body})
                self.assertEqual(msg["decision"], "human")
                self.assertTrue(msg["reason"].strip())
                self.assertIsNone(msg["draft"])

    def test_earlier_risk_blocks_later_status_even_when_input_is_reversed(self):
        original = self.fixture["inbox"][0]
        risk = {**original, "subject": "Cancel", "body": "Please cancel SR-40112."}
        later = {**original, "id": "m02", "received": "2026-12-11T09:00:00+05:30"}
        messages = self.probe(later, risk)
        self.assertEqual(len({m["case_id"] for m in messages}), 1)
        self.assertTrue(all(m["draft"] is None for m in messages))

    def test_visit_window_depends_on_when_the_request_arrived(self):
        original = self.fixture["inbox"][0]
        [before] = self.probe(original)
        [after] = self.probe({**original, "received": "2026-12-11T13:01:00+05:30"})
        self.assertTrue(before["draft"])
        self.assertIsNone(after["draft"])
