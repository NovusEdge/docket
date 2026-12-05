import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DOCKET = str(Path(__file__).resolve().parent.parent / "bin" / "docket")


def run(cwd, *args):
    env = dict(os.environ)
    env["DOCKET_HOME"] = str(Path(cwd) / "global")
    env["DOCKET_AUTHOR"] = "test"
    env["DOCKET_NO_UPDATE_CHECK"] = "1"
    env["XDG_STATE_HOME"] = str(Path(cwd) / "state")
    return subprocess.run(
        [sys.executable, DOCKET, *args], cwd=cwd, env=env, capture_output=True, text=True
    )


class SupersedeReasonCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = self.tmp.name
        for args in (
            ("claim", "Writes are always durable.", "--state", "accepted", "--scope", "."),
            (
                "claim",
                "The queue is always safe.",
                "--state",
                "accepted",
                "--supports",
                "c1",
                "--scope",
                ".",
            ),
        ):
            out = run(self.cwd, *args)
            self.assertEqual(out.returncode, 0, out.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def show(self, ident):
        out = run(self.cwd, "show", ident, "--json")
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def supersede(self, *extra):
        return run(
            self.cwd,
            "claim",
            "Writes are durable after fsync.",
            "--state",
            "accepted",
            "--supersedes",
            "c1",
            "--scope",
            ".",
            *extra,
        )

    def test_a_reason_is_recorded(self):
        out = self.supersede("--supersede-reason", "restate")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.show("c3")["supersede_reason"], "restate")
        self.assertEqual(self.show("c2")["support"], "clean")

    def test_a_missing_reason_hints_and_flags(self):
        out = self.supersede()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("recorded as revise", out.stderr)
        self.assertEqual(self.show("c2")["support"], "flagged")

    def test_a_superseding_question_gets_no_hint(self):
        self.assertEqual(run(self.cwd, "question", "Is it durable?").returncode, 0)
        out = run(self.cwd, "question", "Is it durable on ext4?", "--supersedes", "q1")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("recorded as revise", out.stderr)

    def test_a_reason_without_supersedes_is_refused(self):
        out = run(
            self.cwd,
            "claim",
            "Another claim is made.",
            "--supersede-reason",
            "restate",
            "--scope",
            ".",
        )
        self.assertEqual(out.returncode, 1)
        self.assertIn("--supersede-reason needs --supersedes", out.stderr)

    def test_review_clears_the_flag(self):
        self.supersede()
        out = run(self.cwd, "review", "c2", "--note", "fsync wording only")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("c2.r1", out.stdout)
        self.assertEqual(self.show("c2")["support"], "clean")

    def test_check_counts_reviews_apart_from_corrections(self):
        self.supersede()
        run(self.cwd, "review", "c2")
        out = run(self.cwd, "check")
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertIn("3 records and 1 review", out.stdout)
        self.assertNotIn("correction", out.stdout)

    def test_review_of_nothing_is_refused(self):
        before = (Path(self.cwd) / "global").rglob("ledger.jsonl")
        ledger_path = next(before)
        lines = ledger_path.read_text().count("\n")
        out = run(self.cwd, "review", "c2")
        self.assertEqual(out.returncode, 1)
        self.assertIn("nothing to review", out.stderr)
        self.assertEqual(ledger_path.read_text().count("\n"), lines)

    def ledger_path(self):
        return next((Path(self.cwd) / "global").rglob("ledger.jsonl"))

    def test_a_record_owing_only_flagged_grounds_is_refused(self):
        run(
            self.cwd,
            "claim",
            "The service is safe.",
            "--state",
            "accepted",
            "--supports",
            "c2",
            "--scope",
            ".",
        )
        self.supersede()
        path = self.ledger_path()
        before = path.read_text()
        out = run(self.cwd, "review", "c3")
        self.assertEqual(out.returncode, 1)
        self.assertIn(
            "nothing to review on c3: its flags come from c2; review or fix those", out.stderr
        )
        self.assertEqual(path.read_text(), before)

    def test_review_pins_only_the_grounds_the_record_owns(self):
        run(self.cwd, "claim", "Replication is turned on.", "--state", "accepted", "--scope", ".")
        run(
            self.cwd,
            "claim",
            "The service is safe.",
            "--state",
            "accepted",
            "--supports",
            "c2",
            "--scope",
            ".",
        )
        out = run(
            self.cwd,
            "claim",
            "Failover works as designed.",
            "--state",
            "accepted",
            "--supports",
            "c3,c4",
            "--scope",
            ".",
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        out = run(
            self.cwd,
            "claim",
            "Replication is on in two regions.",
            "--state",
            "accepted",
            "--supersedes",
            "c3",
            "--supersede-reason",
            "revise",
            "--scope",
            ".",
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.supersede()
        out = run(self.cwd, "review", "c5")
        self.assertEqual(out.returncode, 0, out.stderr)
        line = json.loads(self.ledger_path().read_text().splitlines()[-1])
        self.assertEqual(line["grounds"], {"c3": "c6"})

    def test_review_of_an_unknown_id_is_refused(self):
        out = run(self.cwd, "review", "c9")
        self.assertEqual(out.returncode, 1)

    def test_correct_relabels_the_reason(self):
        self.supersede()
        out = run(self.cwd, "correct", "c3", "--supersede-reason", "restate", "--reason", "wording")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.show("c2")["support"], "clean")


if __name__ == "__main__":
    unittest.main()
