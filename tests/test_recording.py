import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from docket.ledger import LedgerError
from docket.recording import normalize_batch_line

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
        [sys.executable, DOCKET, *args], cwd=cwd, env=env, input=stdin,
        capture_output=True, text=True,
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
        line = normalize_batch_line({"answers": "q1, q2", "supersedes": "d3", "depends_on": "c1,d2"})
        self.assertEqual(line["answers"], ["q1", "q2"])
        self.assertEqual(line["supersedes"], ["d3"])
        self.assertEqual(line["depends_on"], ["c1", "d2"])

    def test_supports_as_a_string_or_flat_list_is_one_and_set(self):
        self.assertEqual(normalize_batch_line({"supports": "c1,c2"})["supports"], [["c1", "c2"]])
        self.assertEqual(normalize_batch_line({"supports": ["c1", "@2"]})["supports"], [["c1", "@2"]])
        self.assertEqual(normalize_batch_line({"supports": [["c1"], ["c2"]]})["supports"], [["c1"], ["c2"]])

    def test_scope_and_evidence_strings_become_lists(self):
        line = normalize_batch_line({"scope": "a.py", "evidence": {"ref": "https://x.test"}})
        self.assertEqual(line["scope"], ["a.py"])
        self.assertEqual(line["evidence"], [{"ref": "https://x.test"}])
        self.assertEqual(normalize_batch_line({"evidence": "doc.md"})["evidence"], ["doc.md"])


class BatchAliasCliTests(unittest.TestCase):
    def test_a_batch_in_flag_spellings_records(self):
        with tempfile.TemporaryDirectory() as root:
            lines = [
                {"kind": "question", "text": "Which cache should we use?"},
                {"kind": "decision", "text": "Sessions live in Redis now.", "choice": "Redis",
                 "cost": "A later move needs a data migration.", "scope": "src/session.py",
                 "alternative": "Memcached", "answers": "@1"},
            ]
            done = run(root, "record", "-", "--json", stdin="\n".join(map(json.dumps, lines)))
            self.assertEqual(done.returncode, 0, done.stderr)
            decision = json.loads(done.stdout.splitlines()[1])
            self.assertEqual(decision["cost_if_wrong"], "A later move needs a data migration.")
            self.assertEqual(decision["alternatives"], ["Memcached"])
            self.assertEqual(decision["answers"], [json.loads(done.stdout.splitlines()[0])["id"]])


if __name__ == "__main__":
    unittest.main()
