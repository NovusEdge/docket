import argparse
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from docket.cli import main


class ExportCliTests(unittest.TestCase):
    """`docket export` end to end.

    Every other export test calls to_mermaid or to_dot directly, so the argparse
    wiring, the filters and the empty-selection message went uncovered.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        subprocess.run(
            ["git", "-C", str(self.root), "init", "-b", "main"], check=True, capture_output=True
        )
        (self.root / ".docket").mkdir()
        (self.root / ".docket" / "ledger.jsonl").write_text("", encoding="utf-8")
        self.cwd = Path.cwd()
        os.chdir(self.root)

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_web_conflicts_with_the_terminal_flags(self):
        for flag in ("--interactive", "--no-interactive", "--plain", "--style=forest"):
            err = io.StringIO()
            with self.assertRaises(SystemExit) as cm, redirect_stderr(err):
                main(["graph", "--web", flag])
            self.assertEqual(cm.exception.code, 2, flag)
            self.assertIn("--web conflicts with", err.getvalue())

    def test_web_refuses_a_port_outside_the_range(self):
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, redirect_stderr(err):
            main(["graph", "--web", "--port", "70000"])
        self.assertEqual(cm.exception.code, 2)

    def test_web_accepts_a_negated_where_as_one_argument(self):
        from unittest import mock

        seen = []
        with mock.patch("docket.cli.web.cmd_graph_web", lambda args: seen.append(args.where) or 0):
            code, _, _ = self.run_cli("graph", "--web", "--where=-kind:claim")
        self.assertEqual(code, 0)
        self.assertEqual(seen, ["-kind:claim"])

    def test_web_with_a_missing_asset_names_it(self):
        from unittest import mock

        with mock.patch("docket.web.server.DIST", self.root / "nowhere"):
            code, _, err = self.run_cli("graph", "--web", "--port", "0")
        self.assertEqual(code, 1)
        self.assertIn("nowhere", err)

    def seed(self):
        self.run_cli("claim", "the loader scans plugins", "--state", "accepted", "--scope", "a/**")
        self.run_cli(
            "question", "where does the plugin go?", "--scope", "a/**", "--cost", "it breaks"
        )
        self.run_cli(
            "decision",
            "write plugins/docket.ts as one file",
            "--choice",
            "flat path",
            "--scope",
            "a/**",
            "--supports",
            "c1",
            "--answers",
            "q1",
            "--cost",
            "a nested path is never seen",
        )

    def test_mermaid_prints_a_flowchart(self):
        self.seed()
        code, out, _ = self.run_cli("export", "--format", "mermaid")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("flowchart LR"))
        self.assertIn("c1 --> d1", out)
        self.assertIn("d1 ==> q1", out)

    def test_dot_prints_a_digraph(self):
        self.seed()
        code, out, _ = self.run_cli("export", "--format", "dot")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("digraph docket {"))
        self.assertIn('"c1" -> "d1"', out)

    def test_group_scope_clusters_the_dot_output(self):
        self.seed()
        code, out, _ = self.run_cli("export", "--format", "dot", "--group", "scope")
        self.assertEqual(code, 0)
        self.assertIn("subgraph cluster_", out)

    def test_an_unknown_focus_exits_1(self):
        self.seed()
        code, _, err = self.run_cli("export", "--focus", "nope")
        self.assertEqual(code, 1)
        self.assertIn("nope is not in this selection", err)

    def test_focus_outside_the_filtered_selection_exits_1(self):
        self.seed()
        code, _, err = self.run_cli("export", "--kind", "claim", "--focus", "d1")
        self.assertEqual(code, 1)
        self.assertIn("d1 is not in this selection", err)

    def test_hops_without_focus_exits_2(self):
        self.seed()
        code, _, err = self.run_cli("export", "--hops", "2")
        self.assertEqual(code, 2)
        self.assertIn("--hops needs --focus", err)

    def test_hops_outside_1_to_4_is_refused(self):
        self.seed()
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, redirect_stderr(err):
            main(["export", "--hops", "9", "--focus", "d3"])
        self.assertEqual(cm.exception.code, 2)

    def test_focus_reaches_the_renderer(self):
        self.seed()
        code, out, _ = self.run_cli("export", "--focus", "c1", "--hops", "1")
        self.assertEqual(code, 0)
        self.assertIn("c1 --> d1", out)
        self.assertNotIn("q1", out)

    def test_focus_on_a_record_with_no_relation_exits_0(self):
        self.seed()
        self.run_cli("claim", "a lone orphan fact", "--state", "accepted", "--scope", "z/**")
        code, out, _ = self.run_cli("export", "--focus", "c2")
        self.assertEqual(code, 0)
        self.assertIn("c2", out)
        self.assertNotIn("d1", out)

    def test_an_empty_ledger_says_nothing_is_recorded(self):
        code, out, _ = self.run_cli("export", "--format", "mermaid")
        self.assertEqual(code, 0)
        self.assertIn("nothing recorded", out)

    def test_a_ledger_with_no_relation_says_so_on_stderr(self):
        self.run_cli("claim", "alone in the graph", "--scope", "a/**", "--cost", "none")
        code, out, err = self.run_cli("export", "--format", "mermaid")
        self.assertEqual(code, 0)
        self.assertEqual(out, "")
        self.assertIn("carries a relation", err)

    def test_include_orphans_draws_a_record_with_no_relation(self):
        self.run_cli("claim", "alone in the graph", "--scope", "a/**", "--cost", "none")
        for fmt in ("mermaid", "dot"):
            code, out, _ = self.run_cli("export", "--format", fmt, "--include-orphans")
            self.assertEqual(code, 0)
            self.assertIn("c1", out, fmt)
        out_dir = Path(self.tmp.name) / "csv"
        self.run_cli("export", "--format", "csv", "--out", str(out_dir), "--include-orphans")
        self.assertIn("c1,", (out_dir / "nodes.csv").read_text(encoding="utf-8"))

    def test_find_narrows_the_export(self):
        self.seed()
        self.run_cli(
            "decision",
            "something else entirely here",
            "--choice",
            "x",
            "--scope",
            "z/**",
            "--cost",
            "none",
        )
        _, wide, _ = self.run_cli("export", "--format", "mermaid")
        _, narrow, _ = self.run_cli(
            "export",
            "--format",
            "mermaid",
            "--find",
            "plugin",
        )
        self.assertLessEqual(len(narrow), len(wide))
        self.assertIn("d1", narrow)

    def test_detail_zero_prints_bare_ids(self):
        self.seed()
        _, out, _ = self.run_cli(
            "export",
            "--format",
            "mermaid",
            "--detail",
            "0",
        )
        self.assertIn('c1(["c1"])', out)

    def test_direction_reaches_the_renderer(self):
        self.seed()
        _, out, _ = self.run_cli(
            "export",
            "--format",
            "dot",
            "--direction",
            "TD",
        )
        self.assertIn("rankdir=TD;", out)

    def test_superseded_reaches_the_renderer(self):
        self.seed()
        self.run_cli(
            "decision",
            "write plugins/docket.ts after all",
            "--choice",
            "flat path, confirmed",
            "--scope",
            "a/**",
            "--supersedes",
            "d1",
            "--answers",
            "q1",
            "--cost",
            "none",
        )
        _, without, _ = self.run_cli("export", "--format", "mermaid")
        _, with_retired, _ = self.run_cli(
            "export",
            "--format",
            "mermaid",
            "--superseded",
        )
        self.assertNotIn("retires", without)
        self.assertIn("retires", with_retired)
        self.assertIn("classDef retired", with_retired)

    def test_an_unknown_format_is_refused_by_the_parser(self):
        with self.assertRaises(SystemExit):
            self.run_cli("export", "--format", "graphml")

    def test_format_output_is_pipeable_with_no_colour_codes(self):
        self.seed()
        _, out, _ = self.run_cli("export", "--format", "dot")
        self.assertNotIn("\x1b[", out)

    def test_export_defaults_to_mermaid(self):
        self.seed()
        code, out, _ = self.run_cli("export")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("flowchart LR"))

    def test_graph_no_longer_takes_format(self):
        self.seed()
        with self.assertRaises(SystemExit):
            self.run_cli("graph", "--format", "dot")

    def test_a_supersede_chain_draws_every_link(self):
        self.seed()
        self.run_cli(
            "decision",
            "second decision in chain",
            "--choice",
            "b",
            "--scope",
            "a/**",
            "--supersedes",
            "d1",
            "--cost",
            "none",
        )
        self.run_cli(
            "decision",
            "third decision in chain",
            "--choice",
            "c",
            "--scope",
            "a/**",
            "--supersedes",
            "d2",
            "--cost",
            "none",
        )
        _, out, _ = self.run_cli("export", "--format", "mermaid", "--superseded")
        self.assertIn("d2 -- retires --> d1", out)
        self.assertIn("d3 -- retires --> d2", out)

    def test_a_kind_filter_drops_the_edges_it_orphans(self):
        # --kind hands over a subset. An edge whose other end is filtered out
        # would render as a bare node mermaid invents.
        self.seed()
        _, out, _ = self.run_cli(
            "export",
            "--format",
            "mermaid",
            "--kind",
            "decision",
        )
        self.assertNotIn("c1", out)
        self.assertNotIn("q1", out)

    def test_a_state_filter_reaches_the_export(self):
        self.seed()
        code, out, err = self.run_cli(
            "export",
            "--format",
            "mermaid",
            "--state",
            "rejected",
        )
        self.assertEqual(code, 0)
        self.assertIn("nothing recorded", out + err)

    def test_csv_writes_both_tables_into_the_named_directory(self):
        self.seed()
        target = self.root / "gephi"
        code, out, _ = self.run_cli(
            "export",
            "--format",
            "csv",
            "--out",
            str(target),
        )
        self.assertEqual(code, 0)
        self.assertTrue((target / "nodes.csv").is_file())
        self.assertTrue((target / "edges.csv").is_file())
        self.assertIn("Gephi", out)

    def test_csv_without_out_is_refused(self):
        # Gephi imports node and edge tables separately, so stdout cannot carry
        # both and a silent choice of one would be the wrong one half the time.
        self.seed()
        code, _, err = self.run_cli("export", "--format", "csv")
        self.assertEqual(code, 2)
        self.assertIn("--out", err)

    def test_out_without_csv_is_refused(self):
        self.seed()
        code, _, err = self.run_cli(
            "export",
            "--format",
            "dot",
            "--out",
            str(self.root / "x"),
        )
        self.assertEqual(code, 2)
        self.assertIn("--out belongs to --format csv", err)

    def test_forest_orders_children_by_file_position_not_id_number(self):
        # Part C makes IDs per-kind, so d1 can be written after c7. Global
        # monotonic-ID validation forbids that ledger today, so this drives
        # the static renderer directly rather than through the CLI's
        # validated read. A numeric child sort would put d1 first; file
        # order puts c7 first.
        from docket.cli.graph import _render_graph

        root = {
            "id": "q9",
            "kind": "question",
            "text": "where does the plugin go?",
            "state": "open",
            "supports": [],
        }
        c7 = {
            "id": "c7",
            "kind": "claim",
            "text": "c7 supports q9",
            "state": "accepted",
            "supports": [["q9"]],
        }
        d1 = {
            "id": "d1",
            "kind": "claim",
            "text": "d1 supports q9",
            "state": "accepted",
            "supports": [["q9"]],
        }
        entries = [root, c7, d1]
        args = argparse.Namespace(plain=True, pretty=False)
        out = io.StringIO()
        with redirect_stdout(out):
            code = _render_graph(entries, {}, args, "forest")
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertLess(text.index("c7"), text.index("d1"))

    def test_a_filter_reaches_the_csv_tables(self):
        self.seed()
        target = self.root / "gephi"
        self.run_cli(
            "export",
            "--format",
            "csv",
            "--out",
            str(target),
            "--kind",
            "decision",
        )
        if (target / "nodes.csv").is_file():
            self.assertNotIn("q1", (target / "nodes.csv").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
