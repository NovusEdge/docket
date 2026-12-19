import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import docket.ledger as ledger
from docket import retirements


# Copied from tests/test_retirements.py: tests/ is not a package, so discover
# cannot import one test module from another.
def claim(ident, **kwargs):
    kwargs.setdefault("state", "accepted")
    return ledger.make_record(
        "claim", f"Claim {ident} holds.", author="t", record_id=ident, **kwargs
    )


def retire(ident, target, reason="Redundant with the code.", **extra):
    line = retirements.make(target, reason, **extra)
    line["id"] = ident
    return line


def question(ident="q1"):
    return ledger.make_record("question", "How are labels bounded?", author="t", record_id=ident)


def decision(ident, **kwargs):
    return ledger.make_record(
        "decision",
        f"Decision {ident} bounds labels.",
        choice=f"Choice {ident}.",
        author="t",
        record_id=ident,
        **kwargs,
    )


class ConflictTests(unittest.TestCase):
    def project(self, *lines):
        return {e["id"]: e for e in ledger.project(list(lines))}

    def test_two_current_answers_conflict(self):
        out = self.project(
            question(), decision("d1", answers=["q1"]), decision("d2", answers=["q1"])
        )
        self.assertEqual(out["q1"]["state"], "conflicted")
        self.assertEqual(out["q1"]["conflict"], ["d1", "d2"])
        self.assertEqual(out["d1"]["in_conflict"], ["q1"])

    def test_a_conflict_is_not_a_review_flag(self):
        c = claim("c9", supports=[["d1"]])
        out = self.project(
            question(), decision("d1", answers=["q1"]), decision("d2", answers=["q1"]), c
        )
        self.assertEqual(out["d1"]["support"], "clean")
        self.assertEqual(out["c9"]["support"], "clean")
        self.assertEqual(out["d1"]["review_owed"], [])

    def test_one_answer_is_no_conflict_and_adds_no_keys(self):
        out = self.project(question(), decision("d1", answers=["q1"]))
        self.assertEqual(out["q1"]["state"], "resolved")
        self.assertNotIn("conflict", out["q1"])
        self.assertNotIn("in_conflict", out["d1"])

    def test_unassessed_revoked_and_retired_answers_do_not_count(self):
        for extra in (
            [claim("c1", state="unassessed", answers=["q1"])],
            [decision("d2", state="revoked", answers=["q1"])],
            [decision("d2", answers=["q1"]), retire("d2.x1", "d2")],
        ):
            with self.subTest(extra=extra[0]["id"]):
                out = self.project(question(), decision("d1", answers=["q1"]), *extra)
                self.assertEqual(out["q1"]["state"], "resolved")

    def test_a_retired_or_superseded_question_is_never_conflicted(self):
        answers = [decision("d1", answers=["q1"]), decision("d2", answers=["q1"])]
        out = self.project(question(), *answers, retire("q1.x1", "q1"))
        self.assertNotEqual(out["q1"]["state"], "conflicted")
        out = self.project(
            question(),
            *answers,
            ledger.make_record(
                "question",
                "How are labels bounded now?",
                author="t",
                record_id="q2",
                supersedes=["q1"],
            ),
        )
        self.assertNotEqual(out["q1"]["state"], "conflicted")

    def test_diverging_resolutions_read_conflicted(self):
        out = self.project(
            question(),
            decision("d1", answers=["q1"]),
            decision("d2", answers=["q1"]),
            retire("d2.x1", "d2", question="q1", kept="d1"),
            retire("d1.x1", "d1", question="q1", kept="d2"),
        )
        self.assertEqual(out["q1"]["state"], "conflicted")
        self.assertEqual(out["q1"]["conflict"], ["d1", "d2"])

    def test_sequential_resolves_are_not_a_divergence(self):
        out = self.project(
            question(),
            decision("d1", answers=["q1"]),
            decision("d2", answers=["q1"]),
            decision("d3", answers=["q1"]),
            retire("d2.x1", "d2", question="q1", kept="d1"),
            retire("d1.x1", "d1", question="q1", kept="d3"),
        )
        self.assertEqual(out["q1"]["state"], "resolved")
        self.assertNotIn("conflict", out["q1"])

    def test_a_divergence_merges_with_a_current_conflict(self):
        out = self.project(
            question(),
            decision("d1", answers=["q1"]),
            decision("d2", answers=["q1"]),
            decision("d3", answers=["q1"]),
            decision("d4", answers=["q1"]),
            retire("d2.x1", "d2", question="q1", kept="d1"),
            retire("d1.x1", "d1", question="q1", kept="d2"),
        )
        self.assertEqual(out["q1"]["conflict"], ["d1", "d2", "d3", "d4"])

    def test_conflicted_is_a_known_state(self):
        self.assertIn("conflicted", ledger.STATES["question"])


class ResolveTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "ledger.jsonl"
        for record in (
            question(),
            decision("d1", answers=["q1"]),
            decision("d2", answers=["q1"]),
            claim("c1", answers=["q1"]),
        ):
            record["id"] = ""
            ledger.append(self.path, record)

    def resolve(self, keep):
        return ledger.append_many(self.path, retirements.resolution_lines("q1", keep, None))

    def test_keep_retires_every_other_answer(self):
        written = self.resolve("d1")
        self.assertEqual(sorted(line["retires"] for line in written), ["c1", "d2"])
        out = {e["id"]: e for e in ledger.project(ledger.read(self.path), validated=True)}
        self.assertEqual(out["q1"]["state"], "resolved")
        self.assertEqual(out["q1"]["resolved_by"], ["d1"])
        self.assertNotIn("in_conflict", out["d1"])

    def test_a_second_resolve_is_refused(self):
        self.resolve("d1")
        with self.assertRaisesRegex(ledger.LedgerError, "q1 is not conflicted"):
            self.resolve("d2")

    def test_the_keeper_must_be_a_current_answer(self):
        with self.assertRaisesRegex(ledger.LedgerError, "d9 does not answer q1"):
            self.resolve("d9")

    def test_a_retired_keeper_of_a_diverged_conflict_is_told_to_supersede(self):
        for line in (
            retire("d2.x1", "d2", question="q1", kept="d1"),
            retire("d1.x1", "d1", question="q1", kept="d2"),
            retire("c1.x1", "c1"),
        ):
            ledger.append(self.path, line)
        with self.assertRaisesRegex(
            ledger.LedgerError, "supersede one of d1, d2 to revive it, and q1 reads resolved"
        ):
            self.resolve("d1")


if __name__ == "__main__":
    unittest.main()
