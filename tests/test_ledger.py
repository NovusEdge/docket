import contextlib
import io
import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import docket.ledger as ledger
from docket import corrections


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ledger.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, kind, text, **kwargs):
        return ledger.append(self.path, ledger.make_record(kind, text, author="test", **kwargs))

    def test_line_separator_characters_in_text_survive_a_round_trip(self):
        texts = ["before after", "before\u0085after", "a b\x0b\x0c\x1c\x1d\x1e"]
        for text in texts:
            self.add("claim", text)
        self.assertEqual([e["text"] for e in ledger.read(self.path)], texts)

    def test_json_scalars_as_evidence_become_a_reference(self):
        for value in ("1234", "true", "null", "42", '"x"', "[1]"):
            self.assertEqual(ledger.parse_evidence(value), {"ref": value})
        self.assertEqual(ledger.parse_evidence('{"ref": "a"}'), {"ref": "a"})

    def test_a_dry_run_leaves_the_filesystem_alone(self):
        path = Path(self.tmp.name) / "missing" / "ledger.jsonl"
        record = ledger.make_record("claim", "x", author="test")
        ledger.append_many(path, [record], dry_run=True)
        self.assertFalse(path.parent.exists())

    def test_each_kind_counts_from_one(self):
        self.assertEqual(self.add("claim", "one")["id"], "c1")
        self.assertEqual(self.add("question", "two")["id"], "q1")
        self.assertEqual(self.add("decision", "three", choice="yes")["id"], "d1")
        self.assertEqual(self.add("claim", "four")["id"], "c2")

    def test_invalid_state_kind_and_references_are_rejected(self):
        with self.assertRaises(ledger.LedgerError):
            ledger.make_record("claim", "bad", state="adopted")
        self.add("claim", "premise")
        with self.assertRaisesRegex(ledger.LedgerError, "unknown or later"):
            self.add("decision", "pick", choice="yes", depends_on=["c99"])
        with self.assertRaisesRegex(ledger.LedgerError, "not a question"):
            self.add("claim", "answer", answers=["c1"])

    def test_sequence_increases_within_a_kind_and_ignores_other_kinds(self):
        first = ledger.make_record("claim", "first", author="test", record_id="c2")
        other_kind = ledger.make_record(
            "decision", "second", choice="yes", author="test", record_id="d1"
        )
        ledger.validate_entries([first, other_kind])
        same_kind = ledger.make_record("claim", "third", author="test", record_id="c1")
        with self.assertRaisesRegex(ledger.LedgerError, "per-kind sequence must increase"):
            ledger.validate_entries([first, other_kind, same_kind])
        again = ledger.make_record("claim", "again", author="test", record_id="c2")
        with self.assertRaisesRegex(ledger.LedgerError, "duplicate ID"):
            ledger.validate_entries([first, again])

    def test_unknown_fields_and_invalid_falsy_shapes_are_rejected(self):
        for field, value in (
            ("scope", ""),
            ("supports", ""),
            ("depends_on", ""),
            ("answers", ""),
            ("supersedes", ""),
            ("evidence", ""),
        ):
            with self.assertRaises(ledger.LedgerError, msg=field):
                ledger.make_record("claim", "invalid", author="test", **{field: value})
        claim = ledger.make_record("claim", "claim", author="test", record_id="c1")
        claim["depend_on"] = []
        with self.assertRaisesRegex(ledger.LedgerError, "unknown field"):
            ledger.validate_record(claim)
        with self.assertRaisesRegex(ledger.LedgerError, "decision-only"):
            ledger.make_record("claim", "claim", author="test", decided_by="someone")

    def test_legacy_audit_metadata_is_an_opaque_object(self):
        claim = ledger.make_record("claim", "claim", author="test", record_id="c1")
        claim["legacy"] = {"source_id": "d1", "relation_map": {"mapped_answers": ["q99"]}}
        self.assertEqual(ledger.validate_record(claim)["legacy"]["source_id"], "d1")
        claim["legacy"] = "not an object"
        with self.assertRaisesRegex(ledger.LedgerError, "legacy must be an object"):
            ledger.validate_record(claim)

    def test_migrated_from_names_a_record_id(self):
        claim = ledger.make_record("claim", "claim", author="test", record_id="c1")
        claim["migrated_from"] = "c184"
        self.assertEqual(ledger.validate_record(claim)["migrated_from"], "c184")
        for bad in ("184", "x1", "", 7, ["c1"], "c01"):
            claim["migrated_from"] = bad
            with self.assertRaisesRegex(ledger.LedgerError, "migrated_from", msg=repr(bad)):
                ledger.validate_record(claim)

    def test_migrated_from_is_an_audit_field(self):
        self.assertEqual(ledger.AUDIT_FIELDS, frozenset({"legacy", "migrated_from"}))
        self.assertLessEqual(ledger.AUDIT_FIELDS, ledger.ALLOWED_FIELDS)

    def test_next_id_counts_within_one_kind(self):
        records = [
            ledger.make_record("claim", "a", author="t", record_id="c4"),
            ledger.make_record("decision", "b", choice="x", author="t", record_id="d9"),
        ]
        self.assertEqual(ledger.next_id(records, "claim"), "5")
        self.assertEqual(ledger.next_id(records, "decision"), "10")
        self.assertEqual(ledger.next_id(records, "question"), "1")
        self.assertEqual(ledger.allocate_id(records, "question"), "q1")

    def test_supersession_and_resolution_are_derived(self):
        question = self.add("question", "which?")
        claim = self.add("claim", "yes", state="accepted", answers=[question["id"]])
        projected = ledger.project(ledger.read(self.path))
        self.assertEqual(
            {entry["id"]: entry for entry in projected}[question["id"]]["state"], "resolved"
        )
        replacement = self.add("claim", "better", state="accepted", supersedes=[claim["id"]])
        projected = ledger.project(ledger.read(self.path))
        by_id = {entry["id"]: entry for entry in projected}
        self.assertEqual(by_id[claim["id"]]["retired_by"], replacement["id"])
        self.assertEqual(by_id[question["id"]]["state"], "open")
        self.assertEqual(by_id[question["id"]]["recorded_state"], "open")
        with self.assertRaisesRegex(ledger.LedgerError, "already retired"):
            self.add("claim", "third", supersedes=[claim["id"]])

    def test_decision_applicability_and_blockers(self):
        premise = self.add("claim", "premise", state="unassessed")
        decision = self.add("decision", "pick", choice="yes", depends_on=[premise["id"]])
        projected = {entry["id"]: entry for entry in ledger.project(ledger.read(self.path))}
        self.assertFalse(projected[decision["id"]]["applicable"])
        self.assertEqual(projected[decision["id"]]["blocked_by"], [premise["id"]])

    def test_corrupt_and_schema_one_files_fail_loudly(self):
        self.path.write_text("not json\n")
        with self.assertRaisesRegex(ledger.LedgerError, "invalid JSON"):
            ledger.read(self.path)
        self.path.write_text(json.dumps({"schema": 1}) + "\n")
        with self.assertRaisesRegex(ledger.LedgerError, "migrate"):
            ledger.read(self.path)

    def test_an_older_schema_raises_schema_too_old_with_its_version(self):
        claim = ledger.make_record("claim", "one", author="test", record_id="c1")
        correction = {
            "schema": 2,
            "kind": "correction",
            "id": "c1.1",
            "corrects": "c1",
            "fields": {"scope": []},
            "reason": "",
            "ts": "",
            "author": "",
            "session": "",
            "branch": "",
        }
        cases = {
            "schema one": ([{"schema": 1}], 1),
            "no schema": ([{"id": "d1", "question": "Q"}], 1),
            "schema two record": ([dict(claim, schema=2)], 2),
            "schema two correction": ([claim, correction], 2),
        }
        for name, (lines, version) in cases.items():
            with self.subTest(name):
                self.path.write_text("".join(json.dumps(line) + "\n" for line in lines))
                with self.assertRaises(ledger.SchemaTooOld) as caught:
                    ledger.read(self.path)
                self.assertEqual(caught.exception.version, version)
                self.assertIn("docket migrate", str(caught.exception))
                with self.assertRaises(ledger.SchemaTooOld):
                    ledger.validate_entries(lines)

    def test_the_line_validators_of_corrections_and_reviews_refuse_old_schemas(self):
        from docket import corrections, reviews

        old_fix = {"schema": 2, "id": "c1.1", "corrects": "c1", "fields": {"scope": []}}
        with self.assertRaises(ledger.SchemaTooOld):
            corrections.validate(old_fix, None)
        old_review = {"schema": 2, "id": "c1.r1", "reviews": "c1", "grounds": {"c1": "c1"}}
        with self.assertRaises(ledger.SchemaTooOld):
            reviews.validate(old_review, None)

    def test_corruption_is_not_schema_too_old(self):
        self.path.write_text("not json\n")
        with self.assertRaises(ledger.LedgerError) as caught:
            ledger.read(self.path)
        self.assertNotIsInstance(caught.exception, ledger.SchemaTooOld)
        claim = ledger.make_record("claim", "one", author="test", record_id="c1")
        self.path.write_text(json.dumps(dict(claim, schema=9)) + "\n")
        with self.assertRaises(ledger.LedgerError) as caught:
            ledger.read(self.path)
        self.assertNotIsInstance(caught.exception, ledger.SchemaTooOld)

    def test_append_repairs_missing_final_newline_without_merging_records(self):
        first = ledger.make_record("claim", "one", author="test")
        first["id"] = "c1"
        self.path.write_text(json.dumps(first))
        second = ledger.append(self.path, ledger.make_record("question", "two", author="test"))
        self.assertEqual(second["id"], "q1")
        self.assertEqual([entry["id"] for entry in ledger.read(self.path)], ["c1", "q1"])

    def test_torn_final_line_is_skipped_on_read_and_dropped_on_append(self):
        first = ledger.make_record("claim", "one", author="test")
        first["id"] = "c1"
        whole = json.dumps(first) + "\n"
        self.path.write_text(whole + '{"id":"q2","kind":"quest')
        from contextlib import redirect_stderr
        from io import StringIO

        err = StringIO()
        with redirect_stderr(err):
            self.assertEqual([e["id"] for e in ledger.read(self.path)], ["c1"])
        self.assertIn("torn", err.getvalue())
        with redirect_stderr(StringIO()):
            second = ledger.append(self.path, ledger.make_record("question", "two", author="t"))
        self.assertEqual(second["id"], "q1")
        self.assertEqual(self.path.read_text().count("\n"), 2)
        self.assertEqual([e["id"] for e in ledger.read(self.path)], ["c1", "q1"])

    def test_bad_line_with_a_newline_is_not_treated_as_torn(self):
        self.path.write_text('{"id":"c1"\n')
        with self.assertRaisesRegex(ledger.LedgerError, "invalid JSON"):
            ledger.read(self.path)

    def test_a_newer_writers_fields_and_kinds_read_leniently_but_block_writes(self):
        from contextlib import redirect_stderr
        from io import StringIO

        claim = ledger.make_record("claim", "one", author="test", record_id="c1")
        claim["confidence"] = 0.9
        future = {"schema": ledger.SCHEMA, "kind": "assumption", "id": "a2", "text": "later kind"}
        self.path.write_text(json.dumps(claim) + "\n" + json.dumps(future) + "\n")
        err = StringIO()
        with redirect_stderr(err):
            entries = ledger.read(self.path)
        self.assertEqual([e["id"] for e in entries], ["c1"])
        self.assertNotIn("confidence", entries[0])
        self.assertIn("newer docket", err.getvalue())
        with self.assertRaisesRegex(ledger.LedgerError, "unknown field"):
            ledger.read(self.path, strict=True)
        with self.assertRaisesRegex(ledger.LedgerError, "newer docket"):
            self.add("claim", "two")

    def test_a_nested_repository_does_not_use_its_parents_ledger(self):
        import os
        from unittest import mock

        import docket.env as env

        outer = Path(self.tmp.name) / "outer"
        inner = outer / "vendor" / "inner"
        (outer / ".git").mkdir(parents=True)
        (outer / ".docket").mkdir()
        (outer / ".docket" / "ledger.jsonl").write_text("")
        (inner / ".git").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"DOCKET_HOME": str(Path(self.tmp.name) / "home")}):
            self.assertEqual(env.ledger_path(outer / "vendor"), outer / ".docket" / "ledger.jsonl")
            self.assertTrue(
                str(env.ledger_path(inner)).startswith(str(Path(self.tmp.name) / "home"))
            )

    def test_rebind_follows_a_renumbered_record_by_its_key(self):
        mine = self.add("claim", "ours")
        moved = dict(mine, id="c7")
        other = dict(mine, id="c1", ts="2020-01-01T00:00:00+00:00")
        keys = {"c1": ledger.record_key(mine)}
        self.assertEqual(ledger.rebind(["c1"], keys, [other, moved]), ["c7"])
        self.assertEqual(ledger.rebind(["c1"], keys, [mine]), ["c1"])
        self.assertEqual(ledger.rebind(["c1"], {}, [other, moved]), ["c1"])
        self.assertEqual(ledger.rebind(["c1"], keys, [other]), ["c1"])

    def test_read_waits_for_an_exclusive_lock(self):
        import threading
        import time

        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / "ledger.jsonl"
            ledger.append(
                path, ledger.make_record("claim", "A premise", state="accepted", author="t")
            )
            holding = threading.Event()
            release = threading.Event()
            observed = []

            def hold():
                with ledger._ledger_lock(path, exclusive=True):
                    holding.set()
                    release.wait(5)

            def reader():
                holding.wait(5)
                start = time.monotonic()
                ledger.read(path)
                observed.append(time.monotonic() - start)

            writer = threading.Thread(target=hold)
            consumer = threading.Thread(target=reader)
            writer.start()
            consumer.start()
            holding.wait(5)
            time.sleep(0.3)
            release.set()
            writer.join(5)
            consumer.join(5)

        self.assertTrue(observed)
        self.assertGreater(observed[0], 0.2)

    def test_read_without_the_lock_does_not_wait(self):
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / "ledger.jsonl"
            ledger.append(
                path, ledger.make_record("claim", "A premise", state="accepted", author="t")
            )
            with ledger._ledger_lock(path, exclusive=True):
                # append() calls read(lock=False) while holding this lock.
                # flock conflicts across file descriptions in one process, so a
                # locking read here would deadlock the writer.
                self.assertEqual(len(ledger.read(path, lock=False)), 1)

    def test_concurrent_appends_keep_ids_unique_within_each_kind(self):
        def write(index):
            kind = ("claim", "question", "decision")[index % 3]
            kwargs = {"choice": "yes"} if kind == "decision" else {}
            return self.add(kind, f"record {index}", **kwargs)["id"]

        with ThreadPoolExecutor(max_workers=8) as workers:
            ids = list(workers.map(write, range(18)))
        self.assertEqual(len(set(ids)), 18)
        for letter in "cqd":
            numbers = {int(item[1:]) for item in ids if item[0] == letter}
            self.assertEqual(numbers, set(range(1, 7)), letter)


class ValidationScalingTests(unittest.TestCase):
    def entries(self, count):
        made = []
        for number in range(1, count + 1):
            record = ledger.make_record("claim", f"premise {number}", author="test")
            record["id"] = f"c{number}"
            made.append(record)
        return made

    def prefix_builds(self, entries):
        """How many times validation derives its index from a whole prefix."""

        original = ledger.Prefix
        builds = []

        class Counted(original):
            def __init__(self, records):
                builds.append(len(records))
                super().__init__(records)

        ledger.Prefix = Counted
        try:
            ledger.validate_entries(entries)
        finally:
            ledger.Prefix = original
        return builds

    def test_validation_builds_one_index_for_the_whole_ledger(self):
        # validate_record once rebuilt the id map, the sequence maximum, and the
        # retirement map from the whole prefix, so reading n records cost n^2.
        self.assertEqual(self.prefix_builds(self.entries(400)), [0])

    def test_validation_tracks_retirement_across_a_supersede_chain(self):
        # _Prefix maintains the retirement map incrementally. A chain is the
        # case that map exists for, and the timing test never built one.
        made = []
        for number in range(1, 41):
            record = ledger.make_record(
                "claim",
                f"premise {number}",
                state="accepted",
                author="test",
                supersedes=[f"c{number - 1}"] if number > 1 else [],
            )
            record["id"] = f"c{number}"
            made.append(record)
        self.assertEqual(self.prefix_builds(made), [0])
        entries = ledger.validate_entries(made)
        self.assertEqual(ledger.retired_by(entries)["c39"], "c40")
        again = ledger.make_record(
            "claim", "late", state="accepted", author="test", supersedes=["c39"]
        )
        again["id"] = "c41"
        with self.assertRaisesRegex(ledger.LedgerError, "already retired"):
            ledger.validate_entries(made + [again])


class ReasoningTests(unittest.TestCase):
    def decision(self, text="Pick a database.", **kwargs):
        fields = {"state": "adopted", "choice": "Postgres", "author": "test"}
        fields.update(kwargs)
        return ledger.make_record("decision", text, **fields)

    def test_alternatives_that_only_echo_the_choice_are_refused(self):
        for alternatives in (["Postgres"], ["postgres"], ["  Postgres  ", "Postgres"]):
            with self.subTest(alternatives=alternatives):
                with self.assertRaisesRegex(ledger.LedgerError, "an option the choice beat"):
                    self.decision(alternatives=alternatives)

    def test_one_alternative_echoing_the_choice_is_refused(self):
        with self.assertRaisesRegex(ledger.LedgerError, "alternatives must name an option"):
            ledger.make_record(
                "decision",
                "Docket keeps one ledger file.",
                choice="One file.",
                alternatives=["One file.", "A SQLite database: git cannot merge it."],
                author="test",
            )

    def test_migrated_records_with_echoed_alternatives_still_read(self):
        record = ledger.make_record(
            "decision",
            "Docket keeps one ledger file.",
            choice="One file.",
            author="test",
            record_id="d1",
        )
        record["alternatives"] = ["One file."]
        self.assertEqual(ledger.validate_entries([record])[0]["id"], "d1")

    def test_a_real_alternative_is_kept_and_the_choice_is_not_added(self):
        record = self.decision(alternatives=["SQLite"])
        self.assertEqual(record["alternatives"], ["SQLite"])

    def test_no_alternative_is_allowed(self):
        self.assertEqual(self.decision()["alternatives"], [])

    def test_a_rationale_that_restates_the_choice_is_refused(self):
        with self.assertRaisesRegex(ledger.LedgerError, "why the choice won"):
            self.decision(rationale="Postgres")

    def test_a_rationale_that_restates_the_text_is_refused(self):
        with self.assertRaisesRegex(ledger.LedgerError, "why the choice won"):
            self.decision(rationale="pick a database.")

    def test_a_real_rationale_passes(self):
        record = self.decision(rationale="The team already runs it in production.")
        self.assertEqual(record["rationale"], "The team already runs it in production.")

    def test_an_old_record_with_the_echo_still_reads(self):
        # validate_record guards structure only. A ledger written before this
        # rule must stay readable.
        record = self.decision(alternatives=["SQLite"])
        record["id"] = "d1"
        record["alternatives"] = ["Postgres", "SQLite"]
        record["rationale"] = "Postgres"
        ledger.validate_record(record)

    def test_a_decision_written_as_a_question_is_refused(self):
        with self.assertRaisesRegex(ledger.LedgerError, "state the commitment"):
            self.decision(text="Which database should we use?")

    def test_a_claim_written_as_a_question_is_refused(self):
        with self.assertRaisesRegex(ledger.LedgerError, "state the commitment"):
            ledger.make_record("claim", "Does the cache evict on write?")

    def test_a_question_may_end_in_a_question_mark(self):
        record = ledger.make_record("question", "Which cache should we use?")
        self.assertEqual(record["text"], "Which cache should we use?")

    def test_trailing_whitespace_does_not_hide_a_question(self):
        with self.assertRaisesRegex(ledger.LedgerError, "state the commitment"):
            ledger.make_record("claim", "Does the cache evict on write?   \n")

    def test_a_question_mark_inside_the_text_is_allowed(self):
        record = ledger.make_record("claim", "The 'why?' column is unused.")
        self.assertEqual(record["text"], "The 'why?' column is unused.")

    def test_an_old_question_shaped_record_still_reads(self):
        record = self.decision()
        record["id"] = "d1"
        record["text"] = "Which database should we use?"
        ledger.validate_record(record)

    def test_a_decision_text_that_restates_the_choice_is_refused(self):
        with self.assertRaisesRegex(ledger.LedgerError, "carry more than the choice"):
            self.decision(text="Postgres")

    def test_case_and_spacing_do_not_hide_the_echo(self):
        with self.assertRaisesRegex(ledger.LedgerError, "carry more than the choice"):
            self.decision(text="  postgres  ")

    def test_a_text_that_extends_the_choice_passes(self):
        record = self.decision(text="The primary store is Postgres.")
        self.assertEqual(record["text"], "The primary store is Postgres.")

    def test_hints_name_the_empty_fields_with_scope_first(self):
        hints = ledger.reasoning_hints(self.decision())
        self.assertEqual(
            [hint.split(":")[0] for hint in hints],
            ["no --scope", "no --alternative", "no --rationale", "no --cost"],
        )

    def test_a_complete_record_draws_no_hints(self):
        record = self.decision(
            scope=["db/**"],
            alternatives=["SQLite"],
            rationale="The team already runs it in production.",
            cost_if_wrong="A migration off Postgres costs a release.",
        )
        self.assertEqual(ledger.reasoning_hints(record), [])

    def test_a_field_stated_by_escape_gets_no_hint(self):
        record = ledger.make_record("claim", "A premise with no cost", author="test")
        self.assertTrue(any("--cost" in h for h in ledger.reasoning_hints(record)))
        stated = frozenset({"scope", "cost"})
        hints = ledger.reasoning_hints(record, stated)
        self.assertFalse(any("--cost" in h or "--scope" in h for h in hints))


class ScopeSplitTests(unittest.TestCase):
    def test_split_scope_splits_outside_brackets_only(self):
        from docket.scopes import split_scope

        self.assertEqual(split_scope(["a.py, b/c.py"]), ["a.py", "b/c.py"])
        self.assertEqual(split_scope(["src/[a,b].py,docs/x.md"]), ["src/[a,b].py", "docs/x.md"])
        self.assertEqual(split_scope(["a.py", " ", ",b.py,"]), ["a.py", "b.py"])

    def test_projection_splits_a_comma_joined_scope_without_touching_the_raw_record(self):
        record = ledger.make_record(
            "claim",
            "Two files share this rule",
            scope=["installer/**,docs/installation.md"],
            author="test",
            record_id="c1",
        )
        # validated=True is the path that shares nested lists with the caller.
        projected = ledger.project([record], validated=True)
        self.assertEqual(projected[0]["scope"], ["installer/**", "docs/installation.md"])
        self.assertEqual(record["scope"], ["installer/**,docs/installation.md"])

    def test_projection_leaves_a_plain_scope_list_alone(self):
        record = ledger.make_record(
            "claim", "One file has this rule", scope=["a.py"], author="test", record_id="c1"
        )
        self.assertEqual(ledger.project([record], validated=True)[0]["scope"], ["a.py"])


if __name__ == "__main__":
    unittest.main()


class NewerCorrectionTests(unittest.TestCase):
    def write(self, lines):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "ledger.jsonl"
        path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        return path

    def decision(self):
        return ledger.make_record(
            "decision", "Docket keeps one file.", choice="One file.", author="t", record_id="d1"
        )

    def correction(self, fields):
        line = corrections.make("d1", fields, reason="later docket")
        line["id"] = "d1.1"
        return line

    def test_an_uncorrectable_field_is_stripped_and_the_rest_applies(self):
        path = self.write([self.decision(), self.correction({"built": True, "rationale": "Why."})])
        with contextlib.redirect_stderr(io.StringIO()) as err:
            entries = ledger.read(path)
        self.assertEqual(entries[-1]["fields"], {"rationale": "Why."})
        self.assertIn("newer docket", err.getvalue())

    def test_a_correction_left_empty_is_skipped(self):
        path = self.write([self.decision(), self.correction({"built": True})])
        with contextlib.redirect_stderr(io.StringIO()):
            entries = ledger.read(path)
        self.assertEqual([e["id"] for e in entries], ["d1"])

    def test_strict_read_refuses_it(self):
        path = self.write([self.decision(), self.correction({"built": True})])
        with self.assertRaisesRegex(ledger.LedgerError, "newer docket"):
            ledger.read(path, strict=True)

    def test_a_decision_only_field_on_a_claim_still_fails(self):
        claim = ledger.make_record("claim", "Docket reads fast.", author="t", record_id="c1")
        line = corrections.make("c1", {"decided_by": "user"}, reason="")
        line["id"] = "c1.1"
        with self.assertRaisesRegex(ledger.LedgerError, "decision-only"):
            ledger.read(self.write([claim, line]))


class BuiltTests(unittest.TestCase):
    def decision(self, ident="d1", **kwargs):
        return ledger.make_record(
            "decision",
            "Docket subsumes dominated sets.",
            choice="Subsume.",
            author="t",
            record_id=ident,
            **kwargs,
        )

    def test_unbuilt_is_written_only_when_false(self):
        self.assertNotIn("built", self.decision())
        self.assertIs(self.decision(built=False)["built"], False)

    def test_a_non_boolean_is_refused(self):
        record = self.decision()
        record["built"] = "no"
        with self.assertRaisesRegex(ledger.LedgerError, "built must be false"):
            ledger.validate_entries([record])

    def test_true_is_refused_on_the_line(self):
        record = self.decision()
        record["built"] = True
        with self.assertRaisesRegex(ledger.LedgerError, "built must be false"):
            ledger.validate_entries([record])

    def test_built_is_decision_only(self):
        with self.assertRaisesRegex(ledger.LedgerError, "decision-only"):
            ledger.make_record("claim", "Docket reads fast.", author="t", built=False)

    def test_projection_adds_no_default(self):
        projected = ledger.project([self.decision()])
        self.assertNotIn("built", projected[0])

    def test_an_unbuilt_adopted_decision_still_answers(self):
        question = ledger.make_record(
            "question", "How are labels bounded?", author="t", record_id="q1"
        )
        answer = self.decision(built=False, answers=["q1"])
        projected = {e["id"]: e for e in ledger.project([question, answer])}
        self.assertEqual(projected["q1"]["state"], "resolved")
        self.assertTrue(projected["d1"]["applicable"])

    def test_superseding_an_unbuilt_decision_must_say_built_or_not(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            first = self.decision(built=False)
            first["id"] = ""
            ledger.append(path, first)
            successor = ledger.make_record(
                "decision",
                "Docket subsumes dominated sets eagerly.",
                choice="Subsume now.",
                author="t",
                supersedes=["d1"],
                supersede_reason="restate",
            )
            successor["id"] = ""
            with self.assertRaisesRegex(ledger.LedgerError, "--built or --not-built"):
                ledger.append(path, successor)
            successor["built_stated"] = True
            ledger.append(path, successor)

    def test_the_marker_never_reaches_disk_even_pre_numbered_or_dry(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            numbered = self.decision("d1")
            numbered["built_stated"] = True
            self.assertNotIn("built_stated", ledger.append_many(path, [numbered], dry_run=True)[0])
            ledger.append_many(path, [numbered])
            self.assertNotIn("built_stated", path.read_text())
