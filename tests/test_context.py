import re
import unittest
from pathlib import Path

from docket import retirements
from docket.context import build_context, build_delta
from docket.context_model import positions
from docket.context_select import _blocking_paths, _term_weights
from docket.ledger import make_record, project


def entry(
    ident,
    kind,
    text,
    *,
    state=None,
    scope=(),
    supports=(),
    depends_on=(),
    answers=(),
    pinned=False,
    choice="",
    alternatives=(),
    rationale="",
    evidence=(),
    revisit="",
    cost_if_wrong="",
    decided_by="",
    supersedes=(),
    supersede_reason=None,
):
    kwargs = dict(
        supersede_reason=supersede_reason,
        state=state,
        scope=list(scope),
        rationale=rationale,
        supports=[list(group) for group in supports],
        answers=list(answers),
        supersedes=list(supersedes),
        evidence=list(evidence),
        revisit=revisit,
        cost_if_wrong=cost_if_wrong,
        pinned=pinned,
        author="tester",
        session="test-session",
        branch="main",
        ts=f"2026-09-12T00:00:{int(ident[1:]):02d}Z",
        record_id=ident,
    )
    if kind == "decision":
        kwargs.update(
            choice=choice or "chosen",
            alternatives=list(alternatives),
            depends_on=list(depends_on),
            decided_by=decided_by,
        )
    return make_record(kind, text, **kwargs)


def projected(records):
    return project(records)


class ContextTests(unittest.TestCase):
    def test_empty_entries_cost_no_context(self):
        self.assertEqual(build_context([], ledger="project"), "")

    def test_revision_is_deterministic_and_changes_with_history(self):
        records = [entry("c1", "claim", "Use the stable API")]
        first = build_context(projected(records), ledger="project")
        second = build_context(projected(records), ledger="project")
        self.assertEqual(first, second)
        changed = build_context(
            projected(records + [entry("q2", "question", "Why?")]), ledger="project"
        )
        self.assertNotEqual(first, changed)
        self.assertIn("revision", first)
        self.assertIn("project", first)

    def test_pinned_and_task_matches_rank_before_unrelated_records(self):
        records = [
            entry("c1", "claim", "Unrelated deployment detail", scope=("docs/deploy",)),
            entry("d2", "decision", "Choose SQLite for tests", choice="SQLite", pinned=True),
            entry(
                "d3",
                "decision",
                "Choose Postgres for production",
                choice="Postgres",
                scope=("app/db",),
            ),
            entry("c4", "claim", "The database backup is encrypted", scope=("ops/backup",)),
        ]
        # File scope with no query: an explicit query outranks a scope, and
        # test_an_explicit_query_outranks_a_file_scope covers that case.
        rendered = build_context(projected(records), files=("app/db/models.py",), ledger="repo")
        self.assertLess(rendered.index("### d3 "), rendered.index("### d2 "))
        self.assertNotIn("### c1 ", rendered)
        self.assertNotIn("### c4 ", rendered)
        self.assertIn("c1 claim", rendered)
        self.assertIn("c4 claim", rendered)
        self.assertIn("Choose Postgres for production", rendered)

    def test_related_records_keep_complete_formulas_and_warn_on_premises(self):
        records = [
            entry("c1", "claim", "The cache is reliable", state="disputed"),
            entry("c2", "claim", "The service has a health check", state="accepted"),
            entry(
                "d3",
                "decision",
                "Use the cache",
                state="adopted",
                supports=(("c1", "c2"), ("c2",)),
                depends_on=("c1",),
                evidence=({"ref": "issue-7", "checked_at": "2026-09-11"},),
                choice="cache",
                decided_by="self-report",
            ),
        ]
        rendered = build_context(projected(records), query="cache", ledger="repo")
        self.assertIn('["c1", "c2"]', rendered)
        self.assertIn("c1", rendered)
        self.assertIn("disputed", rendered.lower())
        self.assertIn("full text:", rendered.lower())
        self.assertIn("issue-7", rendered)
        self.assertIn("not freshly verified", rendered.lower())
        self.assertIn("applicable: false", rendered)
        self.assertIn('blocked_by: ["c1"]', rendered)
        self.assertIn("decided by: self-report", rendered)

    def test_retired_record_only_appears_as_cited_historical_premise(self):
        records = [
            entry("c1", "claim", "Old premise", state="accepted"),
            entry("c2", "claim", "Current premise"),
            entry("c3", "claim", "Retire old", state="accepted", supersedes=("c1",)),
            entry("d4", "decision", "Keep current premise", supports=(("c1",),)),
        ]
        plain = build_context(projected(records), query="unrelated", ledger="repo")
        self.assertNotIn("Old premise", plain)
        cited = build_context(projected(records), query="Keep current", ledger="repo")
        self.assertIn("Old premise", cited)
        self.assertIn("retired", cited.lower())

    def test_budget_is_hard_unicode_safe_and_never_splits_a_block(self):
        records = [
            entry("c1", "claim", "Unicode premise: café 東京 漢", state="accepted", pinned=True),
            *(
                entry(
                    f"c{n}",
                    "claim",
                    f"A later long premise number {n} that should be omitted",
                    state="accepted",
                    pinned=True,
                )
                for n in range(2, 7)
            ),
        ]
        rendered = build_context(projected(records), ledger="repo", max_chars=1000)
        self.assertLessEqual(len(rendered), 1000)
        # Recency ranks the later records first, so c1 is left to the index.
        self.assertIn("A later long premise number 6", rendered)
        self.assertNotIn("### c1 ", rendered)
        self.assertRegex(rendered, r"(?m)^c1 claim ")
        self.assertIn("index:", rendered)

    def test_all_records_and_task_briefing_have_fixed_fixture_coverage(self):
        records = [
            entry("d1", "decision", "Adopt API versioning", choice="v2", pinned=True),
            entry("c2", "claim", "Billing uses integer cents", scope=("billing",)),
            entry("d3", "decision", "Use Postgres", choice="postgres", scope=("storage",)),
            entry("c4", "claim", "The email copy is approved", scope=("marketing",)),
            entry("q5", "question", "Who owns the on call rotation?", scope=("ops",)),
        ]
        full = build_context(projected(records), ledger="repo", all_records=True)
        task = build_context(projected(records), query="storage", ledger="repo")
        self.assertLess(len(task), len(full))
        self.assertIn("Use Postgres", task)
        self.assertNotIn("### c4 ", task)
        self.assertIn("c4 claim", task)
        self.assertIn("Adopt API versioning", task)

        def ids(output):
            return set(re.findall(r"^### ([cdq]\d+) ", output, re.M))

        self.assertEqual(ids(full), {"d1", "c2", "d3", "c4", "q5"})
        self.assertEqual(ids(task), {"d1", "d3"})

    def test_omitted_root_does_not_leave_orphan_neighbors(self):
        records = [
            entry("c1", "claim", "Small premise", state="accepted"),
            entry("d2", "decision", "Unique task", rationale="x" * 5000, supports=(("c1",),)),
        ]
        output = build_context(projected(records), query="Unique", max_chars=900)
        self.assertNotIn("### c1", output)
        self.assertNotIn("### d2", output)
        self.assertIn("d2 decision", output)
        self.assertIn("docket show", output)
        self.assertLessEqual(len(output), 900)

    def test_resolved_question_and_reverse_prerequisite_retrieve_related_records(self):
        records = [
            entry("q1", "question", "Which backend?"),
            entry("c2", "claim", "Unique prerequisite", state="accepted"),
            entry("d3", "decision", "Adopt storage", answers=("q1",), depends_on=("c2",)),
        ]
        output = build_context(projected(records), query="Which backend")
        self.assertIn("### q1 | question | resolved", output)
        self.assertNotIn("role:", output)
        self.assertIn("### d3 | decision | adopted [related record]", output)
        self.assertNotIn("related premise", output)
        reverse = build_context(projected(records), query="Unique prerequisite")
        self.assertIn("### d3 | decision", reverse)

    def test_stronger_relevance_beats_pin_and_paths_are_normalized(self):
        records = [
            entry("c1", "claim", "Topic", pinned=True),
            entry("c2", "claim", "Topic", scope=("src/*.py",)),
            entry("c3", "claim", "Directory rule", scope=("src/sub",)),
            entry("c4", "claim", "Component rule", scope=("billing",)),
        ]
        history = projected(records)
        output = build_context(history, query="Topic", files=(".\\src\\module.py",))
        self.assertLess(output.index("### c2"), output.index("### c1"))
        directory = build_context(history, files=("./src/sub/file.go",))
        self.assertIn("### c3", directory)
        component = build_context(history, files=("billing",))
        self.assertNotIn("### c4", component)
        self.assertIn("### c4", build_context(history, query="billing"))

    def test_direct_api_budgets_and_large_metadata(self):
        history = projected([entry("c1", "claim", "Full Unicode café 東京", rationale="X" * 10000)])
        for invalid in (511, 0, -1, "900", True, 900.5):
            with self.assertRaises(ValueError):
                build_context(history, max_chars=invalid)
        # None asks for the default target, which task matches may exceed.
        self.assertTrue(build_context(history, max_chars=None))
        for budget in (512, 700, 900, 1500):
            output = build_context(
                history, ledger="z" * 5000, query="Full " * 1000, all_records=True, max_chars=budget
            )
            self.assertLessEqual(len(output), budget)
            self.assertNotIn("### c1", output)
            self.assertIn("c1", output)
            self.assertTrue(output.endswith("\n"))

    def test_record_blocks_compact_repeated_decision_metadata_without_loss(self):
        # Recording refuses these echoes now, so this shape reaches the renderer
        # only from a ledger written before that rule.
        legacy = entry(
            "d1",
            "decision",
            "Select the stable API",
            state="adopted",
            choice="v2",
            alternatives=("v1",),
            rationale="v1 lost on migration cost",
        )
        legacy["alternatives"] = ["v2", "v1"]
        legacy["rationale"] = "v2"
        records = [legacy]
        rendered = build_context(projected(records), ledger="repo")
        self.assertIn('alternatives: ["v1"]', rendered)
        self.assertNotIn('alternatives: ["v2", "v1"]', rendered)
        self.assertNotIn("rationale: v2", rendered)
        self.assertNotIn("effective state:", rendered)
        self.assertTrue(rendered.endswith("\n"))

    def test_every_current_record_appears_in_one_tier(self):
        records = [
            entry("d1", "decision", "Adopt API versioning", choice="v2"),
            entry("c2", "claim", "Billing uses integer cents", scope=("billing",)),
            entry("d3", "decision", "Use Postgres", choice="postgres", scope=("storage",)),
            entry("c4", "claim", "The email copy is approved", scope=("marketing",)),
        ]
        rendered = build_context(projected(records), query="storage", ledger="repo")
        full = set(re.findall(r"^### ([cdq]\d+) ", rendered, re.M))
        index = set(re.findall(r"^([cdq]\d+) (?:claim|decision|question) ", rendered, re.M))
        self.assertIn("d3", full)
        self.assertEqual(full | index, {"d1", "c2", "d3", "c4"})
        self.assertEqual(full & index, set())

    def test_index_line_states_kind_and_state(self):
        records = [
            entry("d1", "decision", "Use Postgres", choice="postgres", scope=("storage",)),
            entry("c2", "claim", "A premise", state="accepted"),
        ]
        rendered = build_context(projected(records), query="storage", ledger="repo")
        line = next(l for l in rendered.splitlines() if l.startswith("c2 "))
        self.assertTrue(line.startswith("c2 claim accepted  A premise"))

    def test_index_detail_follows_the_score(self):
        long_text = (
            "A premise whose text runs a long way past any clip point at all, going on and on"
        )
        records = [
            entry("c1", "claim", long_text, state="accepted"),
            entry("c2", "claim", long_text, state="accepted"),
            entry("d3", "decision", "Use Postgres", choice="postgres", scope=("storage",)),
        ]
        rendered = build_context(projected(records), query="postgres", ledger="repo")
        older = next(l for l in rendered.splitlines() if l.startswith("c1 "))
        newer = next(l for l in rendered.splitlines() if l.startswith("c2 "))
        self.assertGreater(len(newer), len(older))
        self.assertTrue(older.endswith("..."))

    def test_precise_scope_outranks_a_glob_match(self):
        records = [
            entry("d1", "decision", "Old storage decision", choice="x", scope=("storage/**",)),
            entry(
                "d2", "decision", "Recent storage decision", choice="y", scope=("storage/db.py",)
            ),
        ]
        rendered = build_context(projected(records), files=("storage/db.py",), ledger="repo")
        self.assertLess(rendered.index("### d2 "), rendered.index("### d1 "))

    def test_recency_orders_records_of_equal_scope_strength(self):
        records = [
            entry("d1", "decision", "Older renderer decision", choice="x", scope=("docket/**",)),
            entry("d2", "decision", "Newer renderer decision", choice="y", scope=("docket/**",)),
        ]
        rendered = build_context(projected(records), files=("docket/context.py",), ledger="repo")
        self.assertLess(rendered.index("### d2 "), rendered.index("### d1 "))

    def test_selection_reason_names_the_score_and_components(self):
        records = [entry("d1", "decision", "Renderer budget", choice="y", scope=("docket/**",))]
        history = projected(records)
        rendered = build_context(history, files=("docket/context.py",), ledger="repo", explain=True)
        self.assertRegex(rendered, r"selection: score \d+ \| ")
        self.assertIn("scope=", rendered)
        quiet = build_context(history, files=("docket/context.py",), ledger="repo")
        self.assertNotIn("selection:", quiet)
        self.assertNotIn("scope=", quiet)

    def test_rare_term_outranks_a_term_present_in_most_records(self):
        records = [
            entry("d1", "decision", "decision about caching", choice="a"),
            entry("d2", "decision", "decision about logging", choice="b"),
            entry("d3", "decision", "decision about supersession", choice="c"),
            entry("d4", "decision", "decision about routing", choice="d"),
        ]
        rendered = build_context(projected(records), query="decision supersession", ledger="repo")
        # d3 holds the rare term; the others share only the common one.
        self.assertLess(rendered.index("### d3 "), rendered.index("### d1 "))
        self.assertLess(rendered.index("### d3 "), rendered.index("### d2 "))

    def test_a_term_in_every_record_carries_little_weight(self):
        common = [
            entry("d1", "decision", "decision about caching", choice="a"),
            entry("d2", "decision", "decision about logging", choice="b"),
        ]
        rare = common + [entry("c3", "claim", "supersession", state="accepted")]
        # Present everywhere: worth something on a tiny ledger, and less as the
        # ledger grows. Zero would make a focused query match nothing.
        self.assertEqual(_term_weights(projected(common), "decision"), {"decision": 333})
        weights = _term_weights(projected(rare), "decision supersession")
        self.assertLess(weights["decision"], weights["supersession"])

    def test_a_focused_query_matches_a_focused_ledger(self):
        records = [
            entry("c1", "claim", "Postgres handles the write path", state="accepted"),
            entry("c2", "claim", "Postgres holds the billing rows", state="accepted"),
            entry("d3", "decision", "Use Postgres everywhere", choice="postgres"),
        ]
        rendered = build_context(projected(records), query="postgres", ledger="repo")
        self.assertEqual(rendered.count("### "), 3)
        self.assertNotIn("No task matches", rendered)

    def test_expansion_admits_neighbours_in_score_order(self):
        records = [
            entry("c1", "claim", "Older premise", state="accepted"),
            entry("c2", "claim", "Newer premise", state="accepted"),
            entry(
                "d3",
                "decision",
                "Renderer budget",
                choice="y",
                scope=("lib/**",),
                supports=(("c1",), ("c2",)),
            ),
        ]
        rendered = build_context(projected(records), files=("lib/render.py",), ledger="repo")
        self.assertLess(rendered.index("### c2 "), rendered.index("### c1 "))

    def test_expansion_stops_below_the_score_floor(self):
        records = [
            entry("c1", "claim", "Distant premise", state="accepted"),
            entry(
                "d2",
                "decision",
                "Renderer budget",
                choice="y",
                scope=("lib/**",),
                supports=(("c1",),),
            ),
        ]
        rendered = build_context(
            projected(records), files=("lib/render.py",), ledger="repo", max_chars=1000
        )
        self.assertIn("### d2 ", rendered)
        self.assertLessEqual(len(rendered), 1000)

    def test_same_inputs_at_one_revision_are_byte_identical(self):
        records = [
            entry("d1", "decision", "Renderer budget", choice="y", scope=("lib/**",)),
            entry("c2", "claim", "A premise", state="accepted"),
        ]
        history = projected(records)
        first = build_context(history, files=("lib/x.py",), ledger="repo")
        second = build_context(history, files=("lib/x.py",), ledger="repo")
        self.assertEqual(first, second)

    def test_header_names_the_latest_record_and_the_real_selection(self):
        records = [entry("c1", "claim", "A premise", state="accepted")]
        rendered = build_context(projected(records), ledger="repo", explain=True)
        self.assertRegex(rendered, r"\| latest: c1@[0-9a-f]{12}")
        self.assertIn("no task scope given", rendered)

    def test_admission_survives_a_large_ledger(self):
        # Every context fixture here holds a handful of records, which hid a
        # collapse: the admission gate charged the full index against each
        # candidate, so past about 150 records nothing after the first was
        # admitted.
        records = [
            entry(
                f"c{n}",
                "claim",
                f"Premise {n} about area{n % 6}",
                state="accepted",
                scope=(f"area{n % 6}/**",),
            )
            for n in range(1, 201)
        ]
        history = projected(records)
        self.assertGreater(
            build_context(history, all_records=True, ledger="repo").count("### "), 20
        )
        self.assertGreater(
            build_context(history, files=("area1/x.py",), ledger="repo").count("### "), 20
        )

    def test_a_long_file_scope_is_identified_by_digest(self):
        records = [entry("c1", "claim", "A premise", state="accepted")]
        many = tuple(f"src/module_{n}/file.py" for n in range(20))
        rendered = build_context(projected(records), files=many, ledger="repo")
        self.assertRegex(rendered, r"# files: 20 paths, [0-9a-f]{8}: ")
        same = build_context(projected(records), files=many, ledger="repo")
        other = build_context(projected(records), files=many[:-1], ledger="repo")
        self.assertEqual(rendered, same)
        self.assertNotEqual(rendered, other)

    def test_an_explicit_query_outranks_a_file_scope(self):
        records = [
            entry("d1", "decision", "Unrelated renderer decision", choice="x", scope=("lib/**",)),
            entry("d2", "decision", "Supersession semantics", choice="y", scope=("docs/**",)),
        ]
        rendered = build_context(
            projected(records), query="supersession", files=("lib/render.py",), ledger="repo"
        )
        self.assertLess(rendered.index("### d2 "), rendered.index("### d1 "))

    def test_an_exact_file_scope_outranks_an_incidental_query_word(self):
        records = [
            entry("d1", "decision", "Renderer budget rule", choice="x", scope=("lib/render.py",)),
            entry(
                "c2",
                "claim",
                "The installer mentions the cache in passing",
                state="accepted",
                scope=("installer/**",),
            ),
        ]
        rendered = build_context(
            projected(records), query="cache", files=("lib/render.py",), ledger="repo"
        )
        # The query beats a glob scope. It must not beat the record scoped to
        # the file in hand, even with the full recency bonus added.
        self.assertLess(rendered.index("### d1 "), rendered.index("### c2 "))

    def test_index_caps_and_counts_the_remainder(self):
        from docket.config import merge

        records = [entry(f"c{n}", "claim", f"Premise {n}", state="accepted") for n in range(1, 401)]
        settings = merge({"index": {"max_lines": 10}})
        rendered = build_context(projected(records), ledger="repo", settings=settings)
        listed = [l for l in rendered.splitlines() if re.match(r"^c\d+ claim ", l)]
        self.assertEqual(len(listed), 10)
        self.assertIn("more; docket list", rendered)

    def test_the_capped_index_keeps_the_highest_scoring_records(self):
        from docket.config import merge

        records = [entry(f"c{n}", "claim", f"Premise {n}", state="accepted") for n in range(1, 401)]
        settings = merge({"index": {"max_lines": 5}})
        rendered = build_context(projected(records), ledger="repo", settings=settings)
        listed = [int(n) for n in re.findall(r"^c(\d+) claim ", rendered, re.M)]
        full = [int(n) for n in re.findall(r"^### c(\d+) ", rendered, re.M)]
        # Recency is the only live component here, so the index holds the newest
        # records the full-text tier could not fit.
        self.assertEqual(len(listed), 5)
        self.assertLess(max(listed), min(full))
        self.assertNotIn("c1 claim", rendered)

    def test_every_record_is_accounted_for_in_the_footer(self):
        records = [
            entry("c1", "claim", "Old premise", state="accepted"),
            entry("c2", "claim", "Current premise", state="accepted"),
            entry("c3", "claim", "Retire old", state="accepted", supersedes=("c1",)),
            entry("d4", "decision", "Uses the old premise", choice="x", depends_on=("c1",)),
        ]
        rendered = build_context(projected(records), query="premise", ledger="repo", max_chars=900)
        counts = re.search(r"full text: (\d+); index: (\d+); retired: (\d+)", rendered)
        self.assertIsNotNone(counts)
        self.assertEqual(sum(int(value) for value in counts.groups()), 4)

    def test_a_cited_retired_record_still_reaches_the_briefing(self):
        records = [
            entry("c1", "claim", "Old premise", state="accepted"),
            entry("c2", "claim", "Replacement", state="accepted", supersedes=("c1",)),
            entry(
                "d3",
                "decision",
                "Cites the old premise",
                choice="x",
                scope=("lib/**",),
                supports=(("c1",),),
            ),
        ]
        rendered = build_context(projected(records), files=("lib/x.py",), ledger="repo")
        # A retired record carries no score, so expansion must reach it through
        # the parent's decayed score.
        self.assertIn("### c1 ", rendered)
        self.assertIn("historical", rendered)

    def test_retired_records_stay_out_of_both_tiers(self):
        records = [
            entry("c1", "claim", "Old premise", state="accepted"),
            entry("c2", "claim", "Current premise"),
            entry("c3", "claim", "Retire old", state="accepted", supersedes=("c1",)),
        ]
        rendered = build_context(projected(records), query="Current", ledger="repo")
        self.assertNotIn("Old premise", rendered)

    def test_blocking_path_names_the_chain_and_the_reason(self):
        records = [
            entry("c1", "claim", "The premise is unproven", state="disputed"),
            entry("d2", "decision", "Trust it", choice="trust", depends_on=("c1",)),
            entry(
                "d3",
                "decision",
                "Serve from it",
                choice="serve",
                scope=("lib/**",),
                depends_on=("d2",),
            ),
        ]
        rendered = build_context(projected(records), files=("lib/cache.py",), ledger="repo")
        self.assertIn("blocked: d2 -> c1 disputed", rendered)

    def test_a_line_retired_prerequisite_does_not_block_and_warns_with_the_reason(self):
        line = retirements.make("c1", "Redundant with the code.", author="t")
        line["id"] = "c1.x1"
        records = [
            entry("c1", "claim", "Prerequisite", state="accepted"),
            entry("d2", "decision", "Uses it", choice="x", scope=("lib/**",), depends_on=("c1",)),
            line,
        ]
        rendered = build_context(projected(records), files=("lib/cache.py",), ledger="repo")
        self.assertNotIn("blocked:", rendered)
        self.assertIn("warning: retired by c1.x1: Redundant with the code.", rendered)
        self.assertNotIn("not current support", rendered)

    def test_blocking_path_names_retirement_rather_than_recorded_state(self):
        records = [
            entry("c1", "claim", "Superseded premise", state="accepted"),
            entry(
                "c2",
                "claim",
                "Replacement",
                state="accepted",
                supersedes=("c1",),
                supersede_reason="reverse",
            ),
            entry(
                "d3",
                "decision",
                "Depends on the old premise",
                choice="x",
                scope=("lib/**",),
                depends_on=("c1",),
            ),
        ]
        rendered = build_context(projected(records), files=("lib/cache.py",), ledger="repo")
        # c1's effective state is still "accepted"; the reason it cannot be used
        # is that c2 reversed it.
        self.assertIn("blocked: c1 reversed", rendered)

    def test_blocking_path_stops_on_a_cycle(self):
        records = [
            entry("c1", "claim", "Premise", state="disputed"),
            entry("d2", "decision", "First", choice="a", depends_on=("c1",)),
        ]
        by_id = {r["id"]: dict(r) for r in projected(records)}
        # Validation forbids a cycle, so no real ledger contains one. Build it
        # by hand to prove the walk terminates anyway.
        by_id["d2"]["depends_on"] = ["c1", "d2"]
        self.assertEqual(_blocking_paths("d2", by_id), [["c1"]])

    def test_blocking_chain_is_admitted_before_an_unrelated_neighbour(self):
        records = [
            entry("c1", "claim", "The cache is reliable", state="disputed"),
            entry("c2", "claim", "An unrelated supporting premise", state="accepted"),
            entry(
                "d3",
                "decision",
                "Serve from the cache",
                choice="serve",
                scope=("lib/**",),
                depends_on=("c1",),
                supports=(("c2",),),
            ),
        ]
        rendered = build_context(projected(records), files=("lib/cache.py",), ledger="repo")
        self.assertIn("### c1 ", rendered)
        self.assertLess(rendered.index("### c1 "), rendered.index("### c2 "))
        self.assertIn("[blocking prerequisite]", rendered)

    def test_coverage_reports_no_matches(self):
        records = [entry("c1", "claim", "A premise", state="accepted")]
        rendered = build_context(projected(records), query="nothing matches this", ledger="repo")
        self.assertIn("# Coverage: no matches found", rendered)

    def test_coverage_reports_covered(self):
        records = [
            entry("c1", "claim", "The premise is unproven", state="disputed"),
            entry(
                "d2",
                "decision",
                "Serve from it",
                choice="serve",
                scope=("lib/**",),
                depends_on=("c1",),
            ),
        ]
        rendered = build_context(projected(records), files=("lib/cache.py",), ledger="repo")
        self.assertIn("# Coverage: task matches and their prerequisites covered", rendered)

    def test_coverage_reports_partial_when_a_task_match_is_index_only(self):
        records = [
            entry("d1", "decision", "First", choice="a", scope=("lib/**",), rationale="x" * 900),
            entry("d2", "decision", "Second", choice="b", scope=("lib/**",), rationale="y" * 900),
        ]
        # 2200 admits one 900-character record and refuses the second, so one
        # task match reaches the index only. 1400 refuses both.
        rendered = build_context(
            projected(records), files=("lib/cache.py",), ledger="repo", max_chars=2200
        )
        self.assertIn("# Coverage: partial, 1 in the index only", rendered)


class GoldenBriefingTests(unittest.TestCase):
    """Byte-for-byte output, so the budget gate can be rewritten safely.

    tests/golden/regenerate.py rebuilds the file. Regenerate it only when a
    change is meant to alter what a briefing says.
    """

    def test_briefings_match_the_recorded_output(self):
        import importlib.util
        import json
        from pathlib import Path

        # Loaded by path, so the test adds nothing to sys.path and claims no
        # top-level module name.
        spec = importlib.util.spec_from_file_location(
            "_docket_golden", Path(__file__).parent / "golden" / "regenerate.py"
        )
        regenerate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(regenerate)

        expected = json.loads(
            (Path(__file__).parent / "golden" / "context_snapshots.json").read_text()
        )
        actual = regenerate.snapshots()
        self.assertEqual(sorted(actual), sorted(expected))
        for key in sorted(expected):
            with self.subTest(case=key):
                self.assertEqual(actual[key], expected[key])


class LargeLedgerTests(unittest.TestCase):
    def ledger(self, count):
        records = []
        for number in range(1, count + 1):
            records.append(
                entry(
                    f"d{number}",
                    "decision",
                    f"Cache layer {number} caches reads.",
                    choice="Cache it",
                    scope=("lib/**",),
                )
            )
        return projected(records)

    def test_a_large_ledger_still_renders_record_content(self):
        # The gate charged one bare name per current record before admitting
        # any content, so past about 1100 records the names consumed the
        # whole budget and the briefing carried no records at all.
        rendered = build_context(
            self.ledger(2000), files=("lib/cache.py",), ledger="repo", max_chars=8000
        )
        full_text = int(re.search(r"# full text: (\d+)", rendered).group(1))
        self.assertGreater(full_text, 0)

    def test_the_budget_still_binds_on_a_large_ledger(self):
        rendered = build_context(
            self.ledger(2000), files=("lib/cache.py",), ledger="repo", max_chars=8000
        )
        self.assertLessEqual(len(rendered), 8000)


class TrialLengthTests(unittest.TestCase):
    """The admission trial computes a length it used to measure by rendering.

    Its footer terms are invisible to the golden briefings, so they get a
    differential check against the renderer itself.
    """

    def ledger(self, count):
        """A ledger that produces both conditional footer lines under a budget.

        Odd-numbered claims are unassessed premises, so the decisions that
        depend on them are blocked and contribute prerequisites. Claims sit on
        a scope the caller never names, so they score low enough to stay in the
        index while an admitted decision still cites them.
        """

        records = []
        for number in range(1, count + 1):
            if number % 2:
                records.append(
                    entry(
                        f"c{number}",
                        "claim",
                        f"Premise {number} on caching",
                        state="unassessed" if number % 4 == 1 else "accepted",
                        scope=("docs/notes.md",),
                    )
                )
            else:
                records.append(
                    entry(
                        f"d{number}",
                        "decision",
                        f"Choice {number} on caching",
                        choice=f"option {number}",
                        scope=("lib/**",),
                        depends_on=(f"c{number - 1}",),
                    )
                )
        return projected(records)

    def test_every_trial_length_matches_the_rendered_length(self):
        import docket.context as context

        context._VERIFY_TRIAL = True
        try:
            for count in (30, 120, 400):
                records = self.ledger(count)
                for query, files in (("", ()), ("caching", ()), ("", ("lib/cache.py",))):
                    for budget in (900, 2500, 8000, None):
                        rendered = build_context(
                            records, query=query, files=files, ledger="repo", max_chars=budget
                        )
                        self.assertLessEqual(len(rendered), budget or 24000)
        finally:
            context._VERIFY_TRIAL = False

    def test_related_and_missing_counts_reach_the_footer(self):
        # Deleting either counter's increment in _trial_length left every test
        # passing. These two footer lines are the only place they surface.
        records = [
            entry(
                "c1", "claim", "A premise about caching", state="accepted", scope=("lib/cache.py",)
            ),
            entry("q2", "question", "Which cache?", scope=("lib/cache.py",)),
            entry(
                "d3",
                "decision",
                "Pick a cache",
                choice="redis",
                scope=("lib/cache.py",),
                supports=(("c1",),),
                answers=("q2",),
            ),
            entry(
                "c4", "claim", "An unassessed premise", state="unassessed", scope=("lib/cache.py",)
            ),
            entry(
                "d5",
                "decision",
                "Blocked choice",
                choice="maybe",
                scope=("lib/cache.py",),
                depends_on=("c4",),
            ),
        ]
        rendered = build_context(
            projected(records), files=("lib/cache.py",), ledger="repo", max_chars=900
        )
        self.assertIn("# Coverage: partial,", rendered)
        self.assertRegex(rendered, r"# full text: \d+; index: \d+")


class DegreeTests(unittest.TestCase):
    def test_degree_counts_every_relation_field(self):
        records = [
            entry("c1", "claim", "The premise", state="accepted"),
            entry("q2", "question", "The question"),
            # d3 names c1 twice, through supports and depends_on. _relation_ids
            # de-duplicates, so the pair counts once.
            entry("d3", "decision", "First", choice="a", supports=(("c1",),), depends_on=("c1",)),
            entry("d4", "decision", "Second", choice="b", depends_on=("c1",)),
            entry("d5", "decision", "Third", choice="c", answers=("q2",)),
            entry("d6", "decision", "Fourth", choice="d", supersedes=("d3",)),
        ]
        rendered = build_context(
            projected(records), query="premise", ledger="repo", all_records=True, explain=True
        )
        degrees = {}
        for block in rendered.split("### ")[1:]:
            found = re.search(r"degree=(\d+)", block)
            degrees[block.split(" |", 1)[0]] = found.group(1) if found else "0"
        # The line reports weighted points, at weights.degree = 50 per in-edge.
        self.assertEqual(degrees.get("c1"), "100")
        self.assertEqual(degrees.get("q2"), "50")
        # supersedes is not a scoring relation, so d6 retiring d3 adds nothing.
        self.assertEqual(degrees.get("d3"), "0")

    def test_relation_scan_stays_linear_in_ledger_size(self):
        # _degree once scanned the whole history per record, so a briefing cost
        # n^2 relation scans: 1000 records took 5.8s and 10000 did not finish.
        import docket.context as context

        records = [entry("c1", "claim", "Root premise", state="accepted")]
        for index in range(2, 202):
            records.append(
                entry(f"d{index}", "decision", f"Choice {index}", choice="x", depends_on=("c1",))
            )

        original = context._relation_ids
        calls = 0

        def counted(item):
            nonlocal calls
            calls += 1
            return original(item)

        context._relation_ids = counted
        try:
            build_context(projected(records), query="premise", ledger="repo")
        finally:
            context._relation_ids = original

        self.assertLess(calls, 4 * len(records))


def _bulky(scope, text="Premise"):
    return projected(
        [
            entry(
                f"c{n}", "claim", f"{text} {n}", state="accepted", scope=scope, rationale="r" * 400
            )
            for n in range(1, 61)
        ]
    )


class OverTargetAllowanceTests(unittest.TestCase):
    def test_a_glob_scope_match_cannot_pass_the_target(self):
        for scope in (("lib/**",), ("lib/",)):
            rendered = build_context(_bulky(scope), files=("lib/x.py",), ledger="repo")
            self.assertLessEqual(len(rendered), 8000, scope)

    def test_an_exact_scope_match_may_pass_the_target_and_keeps_a_detailed_index(self):
        rendered = build_context(_bulky(("lib/x.py",)), files=("lib/x.py",), ledger="repo")
        self.assertGreater(len(rendered), 8000)
        self.assertLessEqual(len(rendered), 24000)
        self.assertRegex(rendered, r"(?m)^c\d+ claim accepted  \S")
        self.assertNotRegex(rendered, r"# index: c\d+, ")

    def test_a_query_hit_may_pass_the_target(self):
        rendered = build_context(_bulky((), text="needle"), query="needle", ledger="repo")
        self.assertGreater(len(rendered), 8000)
        self.assertLessEqual(len(rendered), 24000)
        self.assertRegex(rendered, r"(?m)^c\d+ claim accepted  \S")


class BoilerplateTests(unittest.TestCase):
    def test_per_record_boilerplate_is_gone(self):
        records = [
            entry(
                "d1",
                "decision",
                "Use the cache",
                choice="cache",
                evidence=({"ref": "issue-7"},),
            )
        ]
        rendered = build_context(projected(records), ledger="repo")
        for noise in ("role:", "applicable:", "evidence note:", "provenance:", "selection:"):
            self.assertNotIn(noise, rendered)
        self.assertIn("evidence: ", rendered)
        self.assertEqual(rendered.count("not freshly verified"), 1)
        self.assertIn("decisions are commitments, claims are premises", rendered)

    def test_the_header_names_the_launcher_command(self):
        rendered = build_context(
            projected([entry("c1", "claim", "A premise")]), ledger="repo", command="/x/bin/docket"
        )
        self.assertIn("\n# command: /x/bin/docket\n", rendered)
        self.assertNotIn("# command:", build_context(projected([entry("c1", "claim", "A")])))


class DeltaTests(unittest.TestCase):
    def test_delta_partitions_by_file_position_not_id_number(self):
        # Part C makes IDs per-kind. d1 recorded after c7 is an addition,
        # and a numeric cutoff would file it under the prefix instead.
        history = [
            {"id": "c7", "kind": "claim", "text": "Cache writes are durable.", "state": "accepted"},
            {"id": "d1", "kind": "decision", "text": "Sessions live in Redis.", "state": "adopted"},
        ]
        at = positions(history)
        self.assertEqual(at["c7"], 0)
        self.assertEqual(at["d1"], 1)
        self.assertGreater(at["d1"], at["c7"])

    def test_delta_reports_a_record_added_after_a_lower_numbered_baseline(self):
        # Same setup end to end: since="c7" must not cut d1 as if its number
        # were less than an assumed cutoff of 7. IDs are globally monotonic
        # today, so this bypasses validate_entries with validated=True to
        # construct the ordering Part C's per-kind counters will produce.
        records = [
            entry("c7", "claim", "Cache writes are durable", state="accepted"),
            entry("d1", "decision", "Sessions live in Redis", choice="redis"),
        ]
        history = project(records, validated=True)
        delta = build_delta(history, since="c7", baseline=history[:1], ledger="repo")
        self.assertIn("### d1 ", delta)
        self.assertIn("1 added", delta)

    def test_delta_names_added_and_newly_unavailable_records(self):
        records = [
            entry("c1", "claim", "The cache is reliable", state="accepted"),
            entry("d2", "decision", "Serve from the cache", choice="serve", depends_on=("c1",)),
            entry(
                "c3",
                "claim",
                "Replace the premise",
                state="accepted",
                supersedes=("c1",),
                supersede_reason="reverse",
            ),
        ]
        delta = build_delta(
            projected(records), since="d2", baseline=projected(records[:2]), ledger="repo"
        )
        self.assertIn("### c3 ", delta)
        self.assertIn("since: d2", delta)
        # c1 retired and d2 lost its prerequisite, so both changed. Assert on
        # the record block: a bare "d2" also matches the header's "since: d2".
        self.assertIn("### d2 ", delta)
        self.assertIn("2 no longer available", delta)

    def test_delta_omits_a_record_that_was_never_available(self):
        records = [
            entry("c1", "claim", "A disputed premise", state="disputed"),
            entry("c2", "claim", "A settled premise", state="accepted"),
            entry("c3", "claim", "A later premise", state="accepted"),
        ]
        delta = build_delta(
            projected(records), since="c2", baseline=projected(records[:2]), ledger="repo"
        )
        self.assertIn("c3", delta)
        # c1 was disputed before the baseline and is disputed now. Nothing
        # changed about it, so it is not part of the delta.
        self.assertNotIn("### c1 ", delta)
        self.assertIn("0 no longer available", delta)

    def test_delta_is_none_for_an_unknown_baseline(self):
        records = [entry("c1", "claim", "A premise", state="accepted")]
        self.assertIsNone(build_delta(projected(records), since="d99", baseline=[], ledger="repo"))

    def test_delta_refuses_a_baseline_whose_digest_no_longer_matches(self):
        records = [
            entry("c1", "claim", "A premise", state="accepted"),
            entry("c2", "claim", "Another premise", state="accepted"),
        ]
        history = projected(records)
        rendered = build_context(history, ledger="repo")
        token = re.search(r"latest: (c\d+@[0-9a-f]+)", rendered).group(1)
        self.assertIsNotNone(
            build_delta(history, since=token, baseline=projected(records), ledger="repo")
        )
        # A rebase renumbers the tail, so the same ID covers different history.
        stale = token.split("@")[0] + "@deadbeef"
        self.assertIsNone(
            build_delta(history, since=stale, baseline=projected(records), ledger="repo")
        )

    def test_delta_reports_a_supersession_with_no_correction_as_unavailable_not_corrected(self):
        records = [
            entry("c1", "claim", "A premise", state="accepted"),
            entry("c2", "claim", "Replace the premise", state="accepted", supersedes=("c1",)),
        ]
        delta = build_delta(
            projected(records), since="c1", baseline=projected(records[:1]), ledger="repo"
        )
        self.assertIn("0 corrected", delta)
        self.assertIn("1 no longer available", delta)

    def correction(self, ident, target, fields):
        from docket import corrections

        line = corrections.make(target, fields, author="test", ts="2026-09-23T00:00:00+00:00")
        line["id"] = ident
        return line

    def test_a_corrected_record_is_tagged(self):
        raw = [
            entry("c1", "claim", "A premise", state="accepted"),
            self.correction("c1.1", "c1", {"rationale": "Measured."}),
        ]
        rendered = build_context(project(raw, validated=True), ledger="repo", latest_id="c1.1")
        self.assertRegex(rendered, r"### c1 \| claim \| accepted \[[^\]]*corrected")

    def test_since_a_correction_token_yields_a_delta(self):
        raw = [
            entry("c1", "claim", "A premise", state="accepted"),
            self.correction("c1.1", "c1", {"rationale": "Measured."}),
        ]
        history = project(raw, validated=True)
        rendered = build_context(history, ledger="repo", latest_id="c1.1")
        token = re.search(r"latest: (c1\.1@[0-9a-f]+)", rendered).group(1)
        delta = build_delta(history, since=token, baseline=history, raw=raw, ledger="repo")
        self.assertIsNotNone(delta)
        self.assertIn("0 added, 0 corrected, 0 no longer available", delta)

    def test_delta_reports_a_correction_after_the_baseline(self):
        raw = [
            entry("c1", "claim", "A premise", state="accepted"),
            entry("c2", "claim", "Another premise", state="accepted"),
            self.correction("c1.1", "c1", {"rationale": "Measured."}),
        ]
        delta = build_delta(
            project(raw, validated=True),
            since="c2",
            baseline=project(raw[:2], validated=True),
            raw=raw,
            ledger="repo",
        )
        self.assertIn("### c1 ", delta)
        self.assertIn("0 added, 1 corrected, 0 no longer available", delta)

    def test_the_three_delta_lists_stay_disjoint(self):
        raw = [
            entry("c1", "claim", "A premise", state="accepted"),
            entry("d2", "decision", "Serve from the cache", choice="serve", depends_on=("c1",)),
            entry(
                "c3",
                "claim",
                "Replace the premise",
                state="accepted",
                supersedes=("c1",),
                supersede_reason="reverse",
            ),
            self.correction("c1.1", "c1", {"rationale": "Measured."}),
            self.correction("c3.1", "c3", {"rationale": "Measured."}),
        ]
        delta = build_delta(
            project(raw, validated=True),
            since="d2",
            baseline=project(raw[:2], validated=True),
            raw=raw,
            ledger="repo",
        )
        # c3 is added, not corrected. c1 is corrected, not also unavailable.
        # d2 lost its prerequisite, and a retirement is no correction.
        self.assertIn("1 added, 1 corrected, 1 no longer available", delta)
        self.assertEqual(delta.count("### c1 "), 1)
        self.assertEqual(delta.count("### c3 "), 1)


class FeatureHeaderTests(unittest.TestCase):
    def entries(self):
        import docket.ledger as ledger

        return [
            ledger.make_record(
                "decision",
                "pick a path",
                choice="this",
                author="test",
                scope=["installer/**"],
                record_id="d1",
            )
        ]

    def test_the_feature_block_prints_above_the_records(self):
        from docket.context import build_context

        out = build_context(self.entries(), feature="### f1 | one [active] do the thing")
        self.assertIn("f1", out)
        self.assertLess(out.index("f1"), out.index("d1"))

    def test_no_feature_block_leaves_the_briefing_unchanged(self):
        from docket.context import build_context

        self.assertEqual(
            build_context(self.entries(), feature=""),
            build_context(self.entries()),
        )

    def test_the_feature_block_counts_against_the_budget(self):
        from docket.context import build_context

        block = "### f1 | one [active] " + ("x" * 3000)
        out = build_context(self.entries(), feature=block, max_chars=2000)
        self.assertLessEqual(len(out), 2000)


class PositionsTests(unittest.TestCase):
    def test_positions_number_records_in_file_order(self):
        entries = [{"id": "c1"}, {"id": "d2"}, {"id": "q3"}]
        self.assertEqual(positions(entries), {"c1": 0, "d2": 1, "q3": 2})

    def test_positions_follow_the_sequence_not_the_id_number(self):
        # Part C makes IDs per-kind, so d1 can follow c7 in the file.
        entries = [{"id": "c7"}, {"id": "d1"}, {"id": "c8"}]
        self.assertEqual(positions(entries), {"c7": 0, "d1": 1, "c8": 2})

    def test_no_module_orders_by_the_id_number(self):
        # Part C makes IDs per-kind, so int(id[1:]) stops carrying order.
        # Prefix and validate_record parse the number as identity, not order.
        # migrate.py sorts schema-1 source ids, a legacy format positions()
        # never sees.
        root = Path(__file__).resolve().parent.parent
        allowed = {"ledger.py", "ledger_core.py", "migrate.py"}
        offenders = []
        for path in sorted((root / "docket").rglob("*.py")):
            if path.name in allowed:
                continue
            for number, line in enumerate(path.read_text().splitlines(), start=1):
                if "[1:])" in line and "int(" in line:
                    offenders.append(f"{path.relative_to(root)}:{number}")
        self.assertEqual(offenders, [])


class ReadTimeIndexTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "src" / "web").mkdir(parents=True)
        (self.root / "src" / "a.py").write_text("")
        (self.root / "README.md").write_text("")
        self.records = projected(
            [
                entry("d1", "decision", "Module a owns the cache", scope=("src/a.py",)),
                entry("d2", "decision", "Launch waits for the review", scope=("launch",)),
                entry("d3", "decision", "The old module kept state", scope=("src/gone.py",)),
                entry("d4", "decision", "Docs follow one style", scope=("docs/**",)),
                entry("d5", "decision", "Web code shares one router", scope=("src/web/**",)),
                entry("d6", "decision", "The readme stays short", scope=("README.md",)),
                entry("d7", "decision", "Everything is typed", scope=()),
            ]
        )

    def render(self, **kwargs):
        return build_context(self.records, ledger="repo", max_chars=6000, **kwargs)

    def test_without_the_hook_every_record_is_in_the_briefing(self):
        text = self.render()
        for ident in ("d1", "d2", "d3", "d4", "d5", "d6", "d7"):
            self.assertIn(ident, text)
        self.assertNotIn("shown when you read", text)

    def test_under_the_hook_deliverable_records_become_a_count(self):
        line = (
            "# shown when you read a governed file: src/ 2, README.md 1; "
            "list one with docket list --where scope:PATH"
        )
        text = self.render(read_time_root=self.root)
        self.assertIn(line, text)
        body = text.split(line, 1)[1]
        for ident in ("d1", "d5", "d6"):
            self.assertIsNone(re.search(rf"\b{ident}\b", body), ident)
        for ident in ("d2", "d3", "d4", "d7"):
            self.assertRegex(body, rf"\b{ident}\b")

    def test_a_moved_record_still_renders_in_full_as_a_task_match(self):
        text = self.render(read_time_root=self.root, files=("src/a.py",))
        self.assertIn("### d1 | decision", text)

    def test_the_count_leaves_out_records_the_briefing_prints_in_full(self):
        self.records.append(
            entry("d8", "decision", "Web code pins its router", scope=("src/b.py",), pinned=True)
        )
        (self.root / "src" / "b.py").write_text("")
        text = self.render(read_time_root=self.root, files=("src/a.py",))
        self.assertIn(
            "# shown when you read a governed file: README.md 1, src/ 1; list one",
            text,
        )

    def test_the_no_match_footer_names_the_read_time_records(self):
        text = self.render(read_time_root=self.root, query="zzzz-no-match")
        self.assertIn("every current record not shown at read time", text)

    def test_trial_lengths_still_match_under_the_hook(self):
        import docket.context as context

        context._VERIFY_TRIAL = True
        try:
            for budget in (900, 2500, None):
                build_context(
                    self.records, ledger="repo", max_chars=budget, read_time_root=self.root
                )
        finally:
            context._VERIFY_TRIAL = False


class ConflictBriefingTests(unittest.TestCase):
    def records(self, count):
        out = [entry("q1", "question", "How are labels bounded?")]
        out += [
            entry(f"d{n}", "decision", f"Bound labels {n}", choice=f"c{n}", answers=("q1",))
            for n in range(1, count + 1)
        ]
        return out

    def test_the_footer_counts_conflicts(self):
        text = build_context(projected(self.records(2)), ledger="repo")
        self.assertIn("# conflicts: 1; docket list --where is:conflicted", text)

    def test_the_footer_is_silent_without_a_conflict(self):
        text = build_context(projected(self.records(1)), ledger="repo")
        self.assertNotIn("# conflicts", text)

    def test_the_delta_reports_a_question_that_became_conflicted(self):
        raw = self.records(2)
        delta = build_delta(
            projected(raw), since="d1", baseline=projected(raw[:2]), raw=raw, ledger="repo"
        )
        self.assertIn("1 newly conflicted", delta)
        self.assertIn("### q1 ", delta)

    def test_the_delta_reports_an_open_question_that_was_retired(self):
        raw = [entry("q1", "question", "How are labels bounded?"), entry("c2", "claim", "Other")]
        line = retirements.make("q1", "Overtaken by events.", author="t")
        line["id"] = "q1.x1"
        delta = build_delta(
            projected(raw + [line]),
            since="c2",
            baseline=projected(raw),
            raw=raw + [line],
            ledger="repo",
        )
        self.assertIn("1 retired", delta)
        self.assertIn("### q1 ", delta)


if __name__ == "__main__":
    unittest.main()
