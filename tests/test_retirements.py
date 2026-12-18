import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import docket.ledger as ledger
from docket import retirements


def claim(ident, **kwargs):
    kwargs.setdefault("state", "accepted")
    return ledger.make_record(
        "claim", f"Claim {ident} holds.", author="t", record_id=ident, **kwargs
    )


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
            ledger.validate_entries([claim("c1"), retire("c1.x2", "c1"), retire("c1.x1", "c1")])

    def test_a_second_retire_line_reads_on_read(self):
        entries = ledger.validate_entries(
            [claim("c1"), retire("c1.x1", "c1"), retire("c1.x2", "c1")]
        )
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
            "schema": ledger.SCHEMA,
            "kind": "review",
            "id": "c2.r1",
            "reviews": "c2",
            "grounds": {"c1": "c1.x1"},
            "note": "",
            "ts": "2026-12-19T00:00:00+00:00",
            "author": "t",
            "session": "",
            "branch": "",
        }
        entries = ledger.validate_entries(
            [claim("c1"), claim("c2", supports=[["c1"]]), retire("c1.x1", "c1"), review]
        )
        self.assertEqual(entries[-1]["grounds"], {"c1": "c1.x1"})

    def test_question_and_kept_are_optional_strings(self):
        line = retire("c1.x1", "c1", question="q1", kept="c2")
        self.assertEqual((line["question"], line["kept"]), ("q1", "c2"))
        self.assertNotIn("question", retirements.make("c1", "Why."))


class RetirementProjectionTests(unittest.TestCase):
    def project(self, *lines):
        return {e["id"]: e for e in ledger.project(list(lines))}

    def test_the_target_is_retired_with_its_reason(self):
        out = self.project(claim("c1"), retire("c1.x1", "c1", reason="In the code."))
        self.assertEqual(out["c1"]["retired_by"], "c1.x1")
        self.assertEqual(out["c1"]["retired_reason"], "In the code.")
        self.assertNotIn("c1.x1", out)

    def test_other_records_gain_no_key(self):
        out = self.project(claim("c1"), claim("c2"), retire("c1.x1", "c1"))
        self.assertNotIn("retired_reason", out["c2"])

    def test_a_citer_holds_and_is_flagged_retired(self):
        out = self.project(claim("c1"), claim("c2", supports=[["c1"]]), retire("c1.x1", "c1"))
        self.assertEqual(out["c2"]["support"], "flagged")
        self.assertEqual(
            out["c2"]["review_owed"], [{"ground": "c1", "head": "c1.x1", "because": "retired"}]
        )

    def test_an_answers_link_does_not_flag(self):
        question = ledger.make_record("question", "Is it fast?", author="t", record_id="q1")
        out = self.project(question, claim("c1", answers=["q1"]), retire("q1.x1", "q1"))
        self.assertEqual(out["c1"]["support"], "clean")

    def test_a_review_of_the_retire_line_clears_it(self):
        review = {
            "schema": ledger.SCHEMA,
            "kind": "review",
            "id": "c2.r1",
            "reviews": "c2",
            "grounds": {"c1": "c1.x1"},
            "note": "",
            "ts": "2026-12-19T00:00:00+00:00",
            "author": "t",
            "session": "",
            "branch": "",
        }
        out = self.project(
            claim("c1"), claim("c2", supports=[["c1"]]), retire("c1.x1", "c1"), review
        )
        self.assertEqual(out["c2"]["support"], "clean")

    def test_an_older_pin_on_the_chain_does_not_waive_it(self):
        old = {
            "schema": ledger.SCHEMA,
            "kind": "review",
            "id": "c3.r1",
            "reviews": "c3",
            "grounds": {"c1": "c2"},
            "note": "",
            "ts": "2026-12-19T00:00:00+00:00",
            "author": "t",
            "session": "",
            "branch": "",
        }
        out = self.project(
            claim("c1"),
            claim("c2", supersedes=["c1"]),
            claim("c3", supports=[["c1"]]),
            old,
            retire("c2.x1", "c2"),
        )
        self.assertEqual(out["c3"]["support"], "flagged")
        self.assertEqual(out["c3"]["review_owed"][0]["head"], "c2.x1")

    def test_a_retired_record_passes_on_no_inherited_flag(self):
        out = self.project(
            claim("c1", state="unassessed"),
            claim("c2", supports=[["c1"]]),
            claim("c3", supports=[["c2"]]),
            retire("c2.x1", "c2"),
        )
        self.assertEqual(
            out["c3"]["review_owed"], [{"ground": "c2", "head": "c2.x1", "because": "retired"}]
        )

    def test_a_retired_unsupported_record_still_withdraws_its_ground(self):
        out = self.project(
            claim("c1", state="rejected"),
            claim("c2", supports=[["c1"]]),
            claim("c3", supports=[["c2"]]),
            retire("c2.x1", "c2"),
        )
        self.assertEqual(out["c3"]["support"], "unsupported")

    def test_a_line_retired_answer_stops_resolving(self):
        question = ledger.make_record("question", "Is it fast?", author="t", record_id="q1")
        out = self.project(question, claim("c1", answers=["q1"]), retire("c1.x1", "c1"))
        self.assertEqual(out["q1"]["state"], "open")

    def test_a_line_retired_prerequisite_keeps_the_decision_applicable(self):
        decision = ledger.make_record(
            "decision",
            "Docket ships it.",
            choice="Ship.",
            author="t",
            record_id="d1",
            depends_on=["c1"],
        )
        out = self.project(claim("c1"), decision, retire("c1.x1", "c1"))
        self.assertTrue(out["d1"]["applicable"])
        self.assertEqual(out["d1"]["review_owed"][0]["because"], "retired")

    def test_supersession_wins_when_it_comes_first(self):
        out = self.project(claim("c1"), claim("c2", supersedes=["c1"]), retire("c1.x1", "c1"))
        self.assertEqual(out["c1"]["retired_by"], "c2")
        self.assertNotIn("retired_reason", out["c1"])

    def test_supersession_wins_when_it_comes_after(self):
        out = self.project(
            claim("c1"),
            claim("c2", supports=[["c1"]]),
            retire("c1.x1", "c1"),
            claim("c3", supersedes=["c1"], supersede_reason="restate"),
        )
        self.assertEqual(out["c1"]["retired_by"], "c3")
        self.assertNotIn("retired_reason", out["c1"])
        self.assertEqual(out["c3"]["retired_by"], "")
        self.assertEqual(out["c2"]["support"], "clean")

    def test_the_first_retire_line_wins(self):
        out = self.project(
            claim("c1"), retire("c1.x1", "c1", reason="A."), retire("c1.x2", "c1", reason="B.")
        )
        self.assertEqual((out["c1"]["retired_by"], out["c1"]["retired_reason"]), ("c1.x1", "A."))

    def test_an_older_reader_skips_the_line_and_warns(self):
        import contextlib
        import io
        import json
        import tempfile
        from unittest import mock

        lines = [claim("c1"), retire("c1.x1", "c1")]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.jsonl"
            path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
            with mock.patch.dict(ledger._LINE_FIELDS):
                del ledger._LINE_FIELDS[retirements.KIND]
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    entries = ledger.read(path)
        self.assertEqual([e["id"] for e in entries], ["c1"])
        self.assertIn("newer docket", err.getvalue())


class RetireWriteTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "ledger.jsonl"
        for record in (claim("c1"), claim("c2", supports=[["c1"]]), claim("c3", supersedes=["c1"])):
            record["id"] = ""
            ledger.append(self.path, record)

    def test_append_allocates_the_id(self):
        line = ledger.append(self.path, retirements.make("c2", "Redundant."))
        self.assertEqual(line["id"], "c2.x1")

    def test_retiring_a_superseded_record_is_refused(self):
        with self.assertRaisesRegex(ledger.LedgerError, "already superseded"):
            ledger.append(self.path, retirements.make("c1", "Gone."))

    def test_retiring_a_retired_record_is_refused(self):
        ledger.append(self.path, retirements.make("c2", "Redundant."))
        with self.assertRaisesRegex(ledger.LedgerError, "already retired"):
            ledger.append(self.path, retirements.make("c2", "Again."))

    def test_a_new_record_citing_a_retired_one_is_refused(self):
        ledger.append(self.path, retirements.make("c2", "Redundant."))
        record = claim("c4", supports=[["c2"]])
        record["id"] = ""
        with self.assertRaisesRegex(ledger.LedgerError, "c2 is retired"):
            ledger.append(self.path, record)

    def test_superseding_a_retired_record_is_allowed(self):
        ledger.append(self.path, retirements.make("c2", "Redundant."))
        record = claim("c4", supersedes=["c2"], supersede_reason="restate")
        record["id"] = ""
        self.assertEqual(ledger.append(self.path, record)["id"], "c4")

    def test_consequences_name_citers_and_stranded_questions(self):
        question = ledger.make_record(
            "question", "Which store do we use?", author="t", record_id=""
        )
        answer = claim("c4", answers=["q1"])
        answer["id"] = ""
        ledger.append(self.path, question)
        ledger.append(self.path, answer)
        entries = ledger.project(ledger.read(self.path), validated=True)
        self.assertEqual(retirements.consequences(entries, "c1"), (["c2"], []))
        self.assertEqual(retirements.consequences(entries, "c4"), ([], ["q1"]))


if __name__ == "__main__":
    unittest.main()
