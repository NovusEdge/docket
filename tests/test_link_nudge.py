import unittest

from docket import link_nudge


def decision(ident, scope, **links):
    return {"id": ident, "kind": "decision", "scope": scope, "state": "adopted", **links}


FILES = ["docket/ledger.py", "docket/rebase.py", "docs/commands.md", "web/src/lib/model.ts"]


class WantsNudgeTests(unittest.TestCase):
    def test_unlinked_scoped_decision_wants_one(self):
        self.assertTrue(link_nudge.wants_nudge(decision("d9", ["docket/ledger.py"])))

    def test_any_link_or_no_scope_or_other_kind_does_not(self):
        for record in (
            decision("d9", ["docket/ledger.py"], supports=[["d1"]]),
            decision("d9", ["docket/ledger.py"], depends_on=["d1"]),
            decision("d9", ["docket/ledger.py"], supersedes=["d1"]),
            decision("d9", ["docket/ledger.py"], answers=["q1"]),
            decision("d9", []),
            {"id": "c9", "kind": "claim", "scope": ["docket/ledger.py"]},
        ):
            self.assertFalse(link_nudge.wants_nudge(record), record)


class SuggestTests(unittest.TestCase):
    def test_overlapping_current_decisions_newest_first(self):
        current = [
            decision("d1", ["docket/ledger.py"]),
            decision("d2", ["docket/*.py"]),
            decision("d3", ["docs/commands.md"]),
            decision("d4", ["docket/ledger.py"]),
        ]
        got = link_nudge.suggest(decision("d9", ["docket/ledger.py"]), current, FILES)
        self.assertEqual(got, ["d4", "d2", "d1"])
        self.assertNotIn("d3", got)

    def test_skips_itself_claims_and_retired(self):
        current = [
            decision("d9", ["docket/ledger.py"]),
            {"id": "c1", "kind": "claim", "scope": ["docket/ledger.py"], "state": "accepted"},
            {**decision("d2", ["docket/ledger.py"]), "retired_by": "d2.x1"},
        ]
        self.assertEqual(
            link_nudge.suggest(decision("d9", ["docket/ledger.py"]), current, FILES), []
        )

    def test_caps_at_limit(self):
        current = [decision(f"d{n}", ["docket/ledger.py"]) for n in range(1, 8)]
        got = link_nudge.suggest(decision("d9", ["docket/ledger.py"]), current, FILES)
        self.assertEqual(len(got), 3)

    def test_scope_matching_no_tracked_file_suggests_nothing(self):
        current = [decision("d1", ["docket/ledger.py"])]
        self.assertEqual(link_nudge.suggest(decision("d9", ["gone/file.py"]), current, FILES), [])


if __name__ == "__main__":
    unittest.main()
