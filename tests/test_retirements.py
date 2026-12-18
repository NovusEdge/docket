import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import docket.ledger as ledger
from docket import retirements


def claim(ident, **kwargs):
    kwargs.setdefault("state", "accepted")
    return ledger.make_record("claim", f"Claim {ident} holds.", author="t", record_id=ident, **kwargs)


def retire(ident, target, reason="Redundant with the code.", **extra):
    line = retirements.make(target, reason, **extra)
    line["id"] = ident
    return line


class RetirementValidationTests(unittest.TestCase):
    def test_a_retire_line_reads(self):
        entries = ledger.validate_entries([claim("c1"), retire("c1.x1", "c1")])
        self.assertEqual(entries[-1]["retires"], "c1")

    def test_the_line_carries_the_schema(self):
        self.assertEqual(retirements.make("c1", "Why.")["schema"], ledger.SCHEMA)

    def test_the_reason_is_required(self):
        with self.assertRaisesRegex(ledger.LedgerError, "reason"):
            ledger.validate_entries([claim("c1"), retire("c1.x1", "c1", reason="  ")])

    def test_the_id_must_start_with_the_target(self):
        with self.assertRaisesRegex(ledger.LedgerError, "must start with"):
            ledger.validate_entries([claim("c1"), claim("c2"), retire("c2.x1", "c1")])

    def test_an_unknown_target_is_refused(self):
        with self.assertRaisesRegex(ledger.LedgerError, "unknown or later"):
            ledger.validate_entries([claim("c1"), retire("c9.x1", "c9")])

    def test_numbers_increase_per_target(self):
        with self.assertRaisesRegex(ledger.LedgerError, "must increase"):
            ledger.validate_entries(
                [claim("c1"), retire("c1.x2", "c1"), retire("c1.x1", "c1")]
            )

    def test_a_second_retire_line_reads_on_read(self):
        entries = ledger.validate_entries([claim("c1"), retire("c1.x1", "c1"), retire("c1.x2", "c1")])
        self.assertEqual(len(entries), 3)

    def test_a_retire_line_on_a_superseded_target_reads(self):
        entries = ledger.validate_entries(
            [claim("c1"), claim("c2", supersedes=["c1"]), retire("c1.x1", "c1")]
        )
        self.assertEqual(len(entries), 3)

    def test_allocate_counts_per_target(self):
        entries = [claim("c1"), retire("c1.x1", "c1")]
        self.assertEqual(retirements.allocate(entries, "c1"), "c1.x2")
        self.assertEqual(retirements.allocate(entries, "c2"), "c2.x1")

    def test_a_review_may_pin_a_retire_line_as_head(self):
        review = {
            "schema": ledger.SCHEMA, "kind": "review", "id": "c2.r1", "reviews": "c2",
            "grounds": {"c1": "c1.x1"}, "note": "", "ts": "2026-12-19T00:00:00+00:00",
            "author": "t", "session": "", "branch": "",
        }
        entries = ledger.validate_entries(
            [claim("c1"), claim("c2", supports=[["c1"]]), retire("c1.x1", "c1"), review]
        )
        self.assertEqual(entries[-1]["grounds"], {"c1": "c1.x1"})

    def test_question_and_kept_are_optional_strings(self):
        line = retire("c1.x1", "c1", question="q1", kept="c2")
        self.assertEqual((line["question"], line["kept"]), ("q1", "c2"))
        self.assertNotIn("question", retirements.make("c1", "Why."))


if __name__ == "__main__":
    unittest.main()
