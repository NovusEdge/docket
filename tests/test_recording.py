import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from docket.ledger import LedgerError
from docket.recording import (
    check_headline,
    normalize_batch_line,
    require_stated,
    resolve_cost,
    resolve_scope,
)

DOCKET = str(Path(__file__).parent.parent / "bin" / "docket")


def run(cwd, *args, stdin=None):
    env = {
        **os.environ,
        "DOCKET_HOME": str(Path(cwd) / "global"),
        "DOCKET_AUTHOR": "test",
        "DOCKET_NO_UPDATE_CHECK": "1",
        "XDG_STATE_HOME": str(Path(cwd) / "state"),
    }
    return subprocess.run(
        [sys.executable, DOCKET, *args],
        cwd=cwd,
        env=env,
        input=stdin,
        capture_output=True,
        text=True,
    )


class AliasTests(unittest.TestCase):
    def test_flag_spellings_map_to_stored_names(self):
        line = normalize_batch_line(
            {"kind": "decision", "cost": "x", "alternative": "SQLite", "pin": True}
        )
        self.assertEqual(line["cost_if_wrong"], "x")
        self.assertEqual(line["alternatives"], ["SQLite"])
        self.assertIs(line["pinned"], True)
        self.assertNotIn("cost", line)

    def test_an_alias_beside_its_stored_name_is_refused(self):
        with self.assertRaisesRegex(LedgerError, "cost or cost_if_wrong, not both"):
            normalize_batch_line({"cost": "a", "cost_if_wrong": "b"})

    def test_id_strings_split_on_commas_like_the_flags(self):
        line = normalize_batch_line(
            {"answers": "q1, q2", "supersedes": "d3", "depends_on": "c1,d2"}
        )
        self.assertEqual(line["answers"], ["q1", "q2"])
        self.assertEqual(line["supersedes"], ["d3"])
        self.assertEqual(line["depends_on"], ["c1", "d2"])

    def test_supports_as_a_string_or_flat_list_is_one_and_set(self):
        self.assertEqual(normalize_batch_line({"supports": "c1,c2"})["supports"], [["c1", "c2"]])
        self.assertEqual(
            normalize_batch_line({"supports": ["c1", "@2"]})["supports"], [["c1", "@2"]]
        )
        self.assertEqual(
            normalize_batch_line({"supports": [["c1"], ["c2"]]})["supports"], [["c1"], ["c2"]]
        )

    def test_scope_and_evidence_strings_become_lists(self):
        line = normalize_batch_line({"scope": "a.py", "evidence": {"ref": "https://x.test"}})
        self.assertEqual(line["scope"], ["a.py"])
        self.assertEqual(line["evidence"], [{"ref": "https://x.test"}])
        self.assertEqual(normalize_batch_line({"evidence": "doc.md"})["evidence"], ["doc.md"])


class RuleTests(unittest.TestCase):
    def test_dot_alone_means_the_whole_repository(self):
        self.assertEqual(resolve_scope(["."]), ([], True))
        self.assertEqual(resolve_scope([" . "]), ([], True))

    def test_dot_beside_another_path_is_refused(self):
        with self.assertRaisesRegex(LedgerError, "whole repository"):
            resolve_scope([".", "src/a.py"])
        with self.assertRaisesRegex(LedgerError, "whole repository"):
            resolve_scope(["., src/a.py"])

    def test_scope_splits_and_reports_whether_stated(self):
        self.assertEqual(resolve_scope(["a.py,b.py"]), (["a.py", "b.py"], True))
        self.assertEqual(resolve_scope([]), ([], False))
        self.assertEqual(resolve_scope([" "]), ([], False))

    def test_none_in_any_case_is_the_cost_escape(self):
        self.assertEqual(resolve_cost("none"), ("", True))
        self.assertEqual(resolve_cost(" None "), ("", True))
        self.assertEqual(resolve_cost("Breaks the API."), ("Breaks the API.", True))
        self.assertEqual(resolve_cost(""), ("", False))
        self.assertEqual(resolve_cost("  "), ("", False))

    def test_headlines_need_four_words_except_questions(self):
        check_headline("claim", "The project is named Atelier.")
        check_headline("question", "Which cache?")
        with self.assertRaisesRegex(LedgerError, "The project is named Atelier"):
            check_headline("decision", "Use Redis")

    def test_decisions_need_cost_and_scope_and_claims_need_scope(self):
        require_stated("decision", scope_stated=True, cost_stated=True)
        require_stated("claim", scope_stated=True, cost_stated=False)
        require_stated("question", scope_stated=False, cost_stated=False)
        with self.assertRaisesRegex(LedgerError, r"--cost none"):
            require_stated("decision", scope_stated=True, cost_stated=False)
        with self.assertRaisesRegex(LedgerError, r"--scope \."):
            require_stated("claim", scope_stated=False, cost_stated=False)

    def test_the_refusal_names_the_json_field_beside_the_flag(self):
        with self.assertRaisesRegex(LedgerError, r'--scope PATH \(JSON "scope"\)') as ctx:
            require_stated("decision", scope_stated=False, cost_stated=False)
        self.assertIn('--cost TEXT (JSON "cost")', str(ctx.exception))


class BatchAliasCliTests(unittest.TestCase):
    def test_a_batch_in_flag_spellings_records(self):
        with tempfile.TemporaryDirectory() as root:
            lines = [
                {"kind": "question", "text": "Which cache should we use?"},
                {
                    "kind": "decision",
                    "text": "Sessions live in Redis now.",
                    "choice": "Redis",
                    "cost": "A later move needs a data migration.",
                    "scope": "src/session.py",
                    "alternative": "Memcached",
                    "answers": "@1",
                },
            ]
            done = run(root, "record", "-", "--json", stdin="\n".join(map(json.dumps, lines)))
            self.assertEqual(done.returncode, 0, done.stderr)
            decision = json.loads(done.stdout.splitlines()[1])
            self.assertEqual(decision["cost_if_wrong"], "A later move needs a data migration.")
            self.assertEqual(decision["alternatives"], ["Memcached"])
            self.assertEqual(decision["answers"], [json.loads(done.stdout.splitlines()[0])["id"]])


class EnforcementCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name

    def test_a_decision_without_cost_is_refused_and_names_the_escape(self):
        done = run(
            self.root,
            "decision",
            "Sessions live in Redis now.",
            "--choice",
            "Redis",
            "--scope",
            "src/session.py",
        )
        self.assertEqual(done.returncode, 1)
        self.assertIn("--cost none", done.stderr)

    def test_a_claim_without_scope_is_refused(self):
        done = run(self.root, "claim", "Redis already runs in production.")
        self.assertEqual(done.returncode, 1)
        self.assertIn("--scope .", done.stderr)

    def test_the_escapes_store_empty_values_and_draw_no_hint(self):
        done = run(
            self.root,
            "decision",
            "Sessions live in Redis now.",
            "--choice",
            "Redis",
            "--scope",
            ".",
            "--cost",
            "none",
            "--json",
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        record = json.loads(done.stdout)
        self.assertEqual(record["scope"], [])
        self.assertEqual(record["cost_if_wrong"], "")
        self.assertNotIn("--scope", done.stderr)
        self.assertNotIn("--cost", done.stderr)

    def test_a_short_headline_is_refused_but_a_short_question_is_not(self):
        self.assertEqual(run(self.root, "claim", "Use Redis", "--scope", ".").returncode, 1)
        self.assertEqual(run(self.root, "question", "Which cache?").returncode, 0)

    def test_scope_flags_split_on_commas(self):
        done = run(
            self.root, "claim", "Two files share one rule.", "--scope", "a.py,b.py", "--json"
        )
        self.assertEqual(json.loads(done.stdout)["scope"], ["a.py", "b.py"])

    def test_a_batch_line_missing_cost_writes_nothing(self):
        lines = [
            {"kind": "claim", "text": "Redis already runs in production.", "scope": "."},
            {
                "kind": "decision",
                "text": "Sessions live in Redis now.",
                "choice": "Redis",
                "scope": ".",
            },
        ]
        done = run(self.root, "record", "-", stdin="\n".join(map(json.dumps, lines)))
        self.assertEqual(done.returncode, 1)
        self.assertIn("line 2", done.stderr)
        self.assertIn("--cost none", done.stderr)
        listing = run(self.root, "list")
        self.assertNotIn("Redis already runs", listing.stdout + listing.stderr)

    def test_a_batch_accepts_both_escapes_in_json(self):
        line = {
            "kind": "decision",
            "text": "Sessions live in Redis now.",
            "choice": "Redis",
            "scope": ["."],
            "cost_if_wrong": "NONE",
        }
        done = run(self.root, "record", "-", "--json", stdin=json.dumps(line))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["cost_if_wrong"], "")


if __name__ == "__main__":
    unittest.main()
