import unittest
from unittest import mock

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

    def test_more_shared_files_beat_a_newer_id(self):
        current = [
            decision("d1", ["docket/*.py"]),
            decision("d5", ["docket/ledger.py"]),
        ]
        got = link_nudge.suggest(decision("d9", ["docket/*.py"]), current, FILES)
        self.assertEqual(got, ["d1", "d5"])

    def test_ids_rank_numerically_at_equal_overlap(self):
        current = [decision("d9", ["docket/ledger.py"]), decision("d12", ["docket/ledger.py"])]
        got = link_nudge.suggest(decision("d20", ["docket/ledger.py"]), current, FILES)
        self.assertEqual(got, ["d12", "d9"])


class SuggestManyTests(unittest.TestCase):
    def test_a_batch_record_counts_for_later_records_only_and_once(self):
        first = decision("d8", ["docket/ledger.py"])
        second = decision("d9", ["docket/ledger.py"])
        current = [decision("d1", ["docket/ledger.py"]), first, second]
        got = link_nudge.suggest_many([first, second], current, FILES)
        self.assertEqual(got, {"d8": ["d1"], "d9": ["d8", "d1"]})

    def test_a_record_missing_from_current_still_counts_for_later_ones(self):
        first = decision("d8", ["docket/ledger.py"])
        second = decision("d9", ["docket/ledger.py"])
        got = link_nudge.suggest_many([first, second], [], FILES)
        self.assertEqual(got, {"d8": [], "d9": ["d8"]})

    def test_each_decision_scope_is_resolved_once(self):
        current = [decision("d1", ["docket/ledger.py"]), decision("d2", ["docket/*.py"])]
        batch = [decision("d8", ["docket/ledger.py"]), decision("d9", ["docket/*.py"])]
        with mock.patch.object(link_nudge, "_governed", wraps=link_nudge._governed) as governed:
            link_nudge.suggest_many(batch, current, FILES)
        self.assertEqual(governed.call_count, 5)

    def test_candidates_are_tested_only_against_the_new_records_files(self):
        many = [f"pkg/mod{n}.py" for n in range(500)] + FILES
        current = [decision(f"d{n}", ["pkg/*.py"]) for n in range(1, 21)]
        with mock.patch.object(
            link_nudge, "scope_strength", wraps=link_nudge.scope_strength
        ) as strength:
            got = link_nudge.suggest(decision("d99", ["docket/ledger.py"]), current, many)
        self.assertEqual(got, [])
        # One pass over the files for the new record; the 20 candidates see only its single file.
        self.assertLessEqual(strength.call_count, len(many) + len(current))

    def test_revoked_decisions_are_not_suggested(self):
        current = [
            {**decision("d1", ["docket/ledger.py"]), "state": "revoked"},
            decision("d2", ["docket/ledger.py"]),
        ]
        got = link_nudge.suggest(decision("d9", ["docket/ledger.py"]), current, FILES)
        self.assertEqual(got, ["d2"])


if __name__ == "__main__":
    unittest.main()
