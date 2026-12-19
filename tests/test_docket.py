"""CLI checks. Run directly with ``python3 tests/test_docket.py``."""

import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docket import (  # noqa: E402
    ROOT,
    ledger,
    retirements,  # noqa: E402
)
from docket import env as docket_env  # noqa: E402
from docket.cli import autoscope as cli_autoscope  # noqa: E402
from docket.cli import context_cmd as cli_context_cmd  # noqa: E402
from docket.cli import graph as cli_graph  # noqa: E402
from docket.cli import main as cli_main  # noqa: E402
from docket.cli import query as cli_query  # noqa: E402
from docket.ledger import make_record  # noqa: E402

DOCKET = str(Path(__file__).resolve().parent.parent / "bin" / "docket")

# The CLI used to load as one module, and these tests patch its attributes.
# Each name now belongs to the module that owns it, and a patch must land
# there: patching a copy bound into another module changes nothing, and these
# tests swap ledger_path precisely to keep themselves off the real ledger.
docket_cli = types.SimpleNamespace(
    make_record=make_record,
    read=docket_env.read,
    _graph_payload=cli_graph._graph_payload,
    auto_scope_files=cli_autoscope.auto_scope_files,
)


def run(cwd, *args):
    env = dict(os.environ)
    env["DOCKET_HOME"] = str(Path(cwd) / "global")
    env["DOCKET_AUTHOR"] = "test"
    env["DOCKET_NO_UPDATE_CHECK"] = "1"
    env["XDG_STATE_HOME"] = str(Path(cwd) / "state")
    return subprocess.run(
        [sys.executable, DOCKET, *args], cwd=cwd, env=env, capture_output=True, text=True
    )


class _TTYBuffer:
    def __init__(self, tty=True):
        self.value = ""
        self.tty = tty

    def isatty(self):
        return self.tty

    def write(self, value):
        self.value += value

    def getvalue(self):
        return self.value

    def flush(self):
        pass

    @property
    def encoding(self):
        return "utf-8"


class CliTests(unittest.TestCase):
    def test_typed_commands_and_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            result = run(root, "question", "Which database?")
            self.assertEqual(result.returncode, 0, result.stderr)
            result = run(
                root, "claim", "Postgres is fully supported", "--state", "accepted", "--scope", "."
            )
            self.assertIn("c1", result.stdout)
            result = run(
                root,
                "decision",
                "Database choice for storage",
                "--scope",
                ".",
                "--cost",
                "none",
                "--choice",
                "Postgres",
                "--alternative",
                "SQLite",
                "--depends-on",
                "c1",
                "--decided-by",
                "human",
                "--pin",
            )
            self.assertIn("d1", result.stdout)
            result = run(root, "list", "--kind", "decision", "--json")
            data = json.loads(result.stdout)
            self.assertEqual(len(data), 1)
            self.assertTrue(data[0]["applicable"])
            self.assertEqual(data[0]["decided_by"], "human")

    def test_list_and_show_json_drop_legacy_unless_asked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            run(root, "claim", "Premise holds in production", "--state", "accepted", "--scope", ".")
            path = Path(run(root, "where").stdout.split()[0])
            lines = [json.loads(line) for line in path.read_text().splitlines()]
            lines[-1]["legacy"] = {"source_id": "d1"}
            path.write_text("".join(json.dumps(line) + "\n" for line in lines))
            for cmd in (("list", "--json"), ("show", "c1", "--json")):
                plain = json.loads(run(root, *cmd).stdout)
                plain = plain[0] if isinstance(plain, list) else plain
                self.assertNotIn("legacy", plain)
                kept = json.loads(run(root, *cmd, "--legacy").stdout)
                kept = kept[0] if isinstance(kept, list) else kept
                self.assertEqual(kept["legacy"], {"source_id": "d1"})

    def test_list_and_show_json_drop_migrated_from_unless_asked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            run(root, "claim", "Premise holds in production", "--state", "accepted", "--scope", ".")
            path = Path(run(root, "where").stdout.split()[0])
            lines = [json.loads(line) for line in path.read_text().splitlines()]
            lines[-1]["migrated_from"] = "d17"
            path.write_text("".join(json.dumps(line) + "\n" for line in lines))
            for cmd in (("list", "--json"), ("show", "c1", "--json")):
                plain = json.loads(run(root, *cmd).stdout)
                plain = plain[0] if isinstance(plain, list) else plain
                self.assertNotIn("migrated_from", plain)
                kept = json.loads(run(root, *cmd, "--legacy").stdout)
                kept = kept[0] if isinstance(kept, list) else kept
                self.assertEqual(kept["migrated_from"], "d17")
            result = run(root, "list", "--json", "--fields", "id,migrated_from")
            self.assertEqual(result.returncode, 2)

    def test_list_json_fields_keeps_only_named_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            run(root, "claim", "Premise holds in production", "--state", "accepted", "--scope", ".")
            data = json.loads(run(root, "list", "--json", "--fields", "id,kind,state,text").stdout)
            self.assertEqual(
                data,
                [
                    {
                        "id": "c1",
                        "kind": "claim",
                        "state": "accepted",
                        "text": "Premise holds in production",
                    }
                ],
            )
            result = run(root, "list", "--json", "--fields", "id,nope")
            self.assertEqual(result.returncode, 2)
            self.assertIn("nope", result.stderr)
            self.assertIn("recorded_state", result.stderr)
            self.assertEqual(run(root, "list", "--fields", "id").returncode, 2)

    def test_unknown_refs_and_old_schema_fail_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            result = run(
                root, "claim", "bad support reference here", "--supports", "c99", "--scope", "."
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("unknown or later", result.stderr)
            ledger = root / ".docket" / "ledger.jsonl"
            ledger.parent.mkdir()
            ledger.write_text(json.dumps({"schema": 1}) + "\n")
            result = run(root, "list")
            self.assertEqual(result.returncode, 1)
            self.assertIn("migrate", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_repeated_and_comma_list_flags_both_collect_every_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            run(root, "claim", "Claim number one holds", "--state", "accepted", "--scope", ".")
            run(root, "claim", "Claim number two holds", "--state", "accepted", "--scope", ".")
            run(root, "claim", "Claim number three holds", "--state", "accepted", "--scope", ".")
            result = run(
                root, "decision", "Pick one of three", "--choice", "A", "--depends-on", "c1",
                "--scope", ".", "--cost", "none",
                "--depends-on", "c2,c3", "--json",
            )  # fmt: skip
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["depends_on"], ["c1", "c2", "c3"])

    def test_a_flag_the_kind_cannot_carry_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            result = run(root, "claim", "A claim", "--depends-on", "c1")
            self.assertEqual(result.returncode, 2)
            self.assertIn("unrecognized arguments", result.stderr)
            result = run(root, "question", "Which?", "--answers", "q1")
            self.assertEqual(result.returncode, 2)

    def test_dry_run_validates_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            result = run(root, "claim", "A claim to dry run", "--dry-run", "--scope", ".")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["id"], "c1")
            self.assertEqual(run(root, "list", "--json").stdout.strip(), "[]")
            result = run(
                root,
                "claim",
                "Bad claim with support",
                "--supports",
                "c9",
                "--dry-run",
                "--scope",
                ".",
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("unknown or later", result.stderr)

    def test_a_batch_is_all_or_nothing_and_resolves_batch_references(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            batch = root / "batch.jsonl"
            lines = [
                {"kind": "question", "text": "Which cache?"},
                {
                    "kind": "claim",
                    "text": "Redis is already deployed",
                    "state": "accepted",
                    "scope": ".",
                },
                {
                    "kind": "decision",
                    "text": "Sessions live in Redis.",
                    "choice": "Redis",
                    "supports": [["@2"]],
                    "answers": ["@1"],
                    "scope": ".",
                    "cost": "none",
                },
            ]
            bad = [
                *lines,
                {
                    "kind": "claim",
                    "text": "Dangling claim with support",
                    "supports": [["c99"]],
                    "scope": ".",
                },
            ]
            batch.write_text("".join(json.dumps(line) + "\n" for line in bad))
            result = run(root, "record", str(batch))
            self.assertEqual(result.returncode, 1)
            self.assertEqual(run(root, "list", "--json").stdout.strip(), "[]")
            batch.write_text("".join(json.dumps(line) + "\n" for line in lines))
            result = run(root, "record", str(batch))
            self.assertEqual(result.returncode, 0, result.stderr)
            records = json.loads(run(root, "list", "--json").stdout)
            decision = next(r for r in records if r["kind"] == "decision")
            self.assertEqual(decision["supports"], [["c1"]])
            self.assertEqual(decision["answers"], ["q1"])

    def test_symlinked_cli_resolves_lib_from_real_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            link = root / "docket"
            link.symlink_to(DOCKET)
            result = subprocess.run(
                [str(link), "--version"], cwd=root, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.startswith("docket "))


class GraphDispatchTests(unittest.TestCase):
    def test_graph_dispatch_preserves_terminal_modes_and_cleans_temp_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root / "ledger.jsonl"
            entries = [
                docket_cli.make_record(
                    "claim", "Root", state="accepted", author="test", record_id="c1"
                ),
                docket_cli.make_record(
                    "decision",
                    "Child",
                    choice="yes",
                    supports=[["c1"]],
                    author="test",
                    record_id="d2",
                ),
                docket_cli.make_record("question", "Open", author="test", record_id="q3"),
            ]
            ledger.write_text("\n".join(json.dumps(item) for item in entries) + "\n")
            originals = (
                docket_env.ledger_path,
                sys.stdin,
                sys.stdout,
                sys.stderr,
                cli_graph._graph_viewer_path,
                cli_graph.subprocess.run,
            )
            try:
                docket_env.ledger_path = lambda: ledger
                sys.stdin = _TTYBuffer(True)
                sys.stdout = _TTYBuffer(True)
                sys.stderr = _TTYBuffer(False)
                viewer = root / "viewer"
                viewer.write_text("viewer")
                cli_graph._graph_viewer_path = lambda: viewer
                seen = {}

                def fake_run(argv, **kwargs):
                    seen["argv"] = argv
                    seen["payload"] = json.loads(Path(argv[2]).read_text())
                    self.assertTrue(Path(argv[2]).exists())
                    return subprocess.CompletedProcess(argv, 7)

                cli_graph.subprocess.run = fake_run
                args = type(
                    "Args",
                    (),
                    {
                        "style": None,
                        "state": None,
                        "kind": None,
                        "find": None,
                        "plain": False,
                        "pretty": False,
                        "interactive": False,
                        "no_interactive": False,
                    },
                )()
                self.assertEqual(cli_graph.cmd_graph(args), 7)
                self.assertEqual(seen["payload"]["version"], 2)
                self.assertFalse(Path(seen["argv"][2]).exists())

                pretty = type(
                    "Args",
                    (),
                    {
                        "style": None,
                        "state": None,
                        "kind": None,
                        "find": None,
                        "plain": False,
                        "pretty": True,
                        "interactive": False,
                        "no_interactive": False,
                    },
                )()
                self.assertEqual(cli_graph.cmd_graph(pretty), 7)
                self.assertEqual(seen["argv"][3], "--pretty")

                def broken_run(*argv, **kwargs):
                    seen["broken"] = argv[0][2]
                    raise OSError("Exec format error")

                cli_graph.subprocess.run = broken_run
                self.assertEqual(cli_graph.cmd_graph(args), 1)
                self.assertIn("could not start interactive viewer", sys.stderr.getvalue())
                self.assertFalse(Path(seen["broken"]).exists())

                sys.stdin = _TTYBuffer(False)
                sys.stdout = _TTYBuffer(False)
                called = []
                cli_graph.subprocess.run = lambda *a, **k: called.append((a, k))
                self.assertEqual(cli_graph.cmd_graph(args), 0)
                self.assertFalse(called)
                self.assertIn("Root", sys.stdout.getvalue())

                sys.stdin = _TTYBuffer(True)
                sys.stdout = _TTYBuffer(True)
                sys.stderr = _TTYBuffer(False)
                cli_graph._graph_viewer_path = lambda: root / "missing"
                self.assertEqual(cli_graph.cmd_graph(args), 0)
                self.assertIn("Root", sys.stdout.getvalue())
                self.assertIn("build", sys.stderr.getvalue().lower())

                interactive = type(
                    "Args",
                    (),
                    {
                        "style": None,
                        "state": None,
                        "kind": None,
                        "find": None,
                        "plain": False,
                        "pretty": False,
                        "interactive": True,
                        "no_interactive": False,
                    },
                )()
                self.assertEqual(cli_graph.cmd_graph(interactive), 1)
                sys.stdin = _TTYBuffer(False)
                self.assertEqual(cli_graph.cmd_graph(interactive), 1)
                sys.stdin = _TTYBuffer(True)
                cli_graph._graph_viewer_path = lambda: viewer

                def interrupt(*args, **kwargs):
                    seen["interrupt"] = args[0][2]
                    raise KeyboardInterrupt

                cli_graph.subprocess.run = interrupt
                self.assertEqual(cli_graph.cmd_graph(interactive), 130)
                self.assertFalse(Path(seen["interrupt"]).exists())
            finally:
                (
                    docket_env.ledger_path,
                    sys.stdin,
                    sys.stdout,
                    sys.stderr,
                    cli_graph._graph_viewer_path,
                    cli_graph.subprocess.run,
                ) = originals

    def test_graph_flag_conflicts(self):
        for flags in (
            ("--interactive", "--no-interactive"),
            ("--interactive", "--plain"),
            ("--interactive", "--style", "rail"),
        ):
            result = subprocess.run(
                [sys.executable, DOCKET, "graph", *flags], capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 2)

    def test_top_level_help_and_invalid_command(self):
        release = (Path(DOCKET).parent.parent / "VERSION").read_text().strip()
        for flags in ((), ("-h",), ("--help",)):
            result = subprocess.run(
                [sys.executable, DOCKET, *flags], capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.startswith(f"docket {release}\n"))
            self.assertIn("usage: docket", result.stdout)
            self.assertIn("claim", result.stdout)
            self.assertIn("graph", result.stdout)
            self.assertNotIn("SessionStart hook", result.stdout)
            self.assertEqual(result.stderr, "")
        result = subprocess.run(
            [sys.executable, DOCKET, "not-a-command"], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid choice", result.stderr)

    def test_graph_payload_is_version_two_and_preserves_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root / ".docket" / "ledger.jsonl"
            ledger.parent.mkdir()
            env = dict(os.environ, DOCKET_HOME=str(root / "global"), DOCKET_AUTHOR="test")
            subprocess.run(
                [
                    sys.executable,
                    DOCKET,
                    "claim",
                    "Premise holds in production",
                    "--state",
                    "accepted",
                    "--scope",
                    ".",
                ],
                cwd=root,
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [
                    sys.executable,
                    DOCKET,
                    "decision",
                    "Choice made for now",
                    "--scope",
                    ".",
                    "--cost",
                    "none",
                    "--choice",
                    "yes",
                    "--depends-on",
                    "c1",
                ],
                cwd=root,
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )
            result = run(root, "init")
            self.assertEqual(result.returncode, 0, result.stderr)
            entries = docket_cli.read(ledger)
            payload = docket_cli._graph_payload(entries)
            self.assertEqual(payload["version"], 2)
            by_id = {entry["id"]: entry for entry in payload["entries"]}
            self.assertEqual(by_id["d1"]["kind"], "decision")
            self.assertTrue(by_id["d1"]["applicable"])
            self.assertEqual(by_id["d1"]["depends_on"], ["c1"])

    def test_static_graph_shows_blocked_decision_prerequisites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root / "ledger.jsonl"
            entries = [
                docket_cli.make_record("claim", "Unassessed", author="test", record_id="c1"),
                docket_cli.make_record(
                    "decision",
                    "Blocked choice",
                    choice="yes",
                    depends_on=["c1"],
                    author="test",
                    record_id="d2",
                ),
            ]
            ledger.write_text("\n".join(json.dumps(item) for item in entries) + "\n")
            original = docket_env.ledger_path
            old_stdout = sys.stdout
            try:
                docket_env.ledger_path = lambda: ledger
                sys.stdout = _TTYBuffer(False)
                args = type(
                    "Args",
                    (),
                    {
                        "style": "compact",
                        "state": None,
                        "kind": None,
                        "find": None,
                        "plain": True,
                        "pretty": False,
                        "interactive": False,
                        "no_interactive": False,
                    },
                )()
                self.assertEqual(cli_graph.cmd_graph(args), 0)
                self.assertIn("blocked by c1", sys.stdout.getvalue())
            finally:
                docket_env.ledger_path = original
                sys.stdout = old_stdout


class AutoScopeTests(unittest.TestCase):
    def _repo(self, home):
        for command in (
            ["git", "init", "-q"],
            ["git", "config", "user.email", "t@example.com"],
            ["git", "config", "user.name", "t"],
        ):
            subprocess.run(command, cwd=home, check=True)
        (Path(home) / "tracked.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=home, check=True)
        subprocess.run(["git", "commit", "-qm", "first"], cwd=home, check=True)

    def test_auto_scope_shares_one_base_from_a_subdirectory(self):
        with tempfile.TemporaryDirectory() as home:
            self._repo(home)
            (Path(home) / "tracked.py").write_text("x = 2\n", encoding="utf-8")
            (Path(home) / "new file.py").write_text("y = 1\n", encoding="utf-8")
            nested = Path(home) / "sub"
            nested.mkdir()
            (nested / "deep.py").write_text("z = 1\n", encoding="utf-8")
            cwd = os.getcwd()
            os.chdir(nested)
            try:
                paths = docket_cli.auto_scope_files()
            finally:
                os.chdir(cwd)
        # git diff prints root-relative paths and ls-files --others prints
        # cwd-relative ones, so every path must share the repository root.
        self.assertIn("tracked.py", paths)
        self.assertIn("new file.py", paths)
        self.assertIn("sub/deep.py", paths)

    def test_auto_scope_reports_untracked_files_before_the_first_commit(self):
        with tempfile.TemporaryDirectory() as home:
            subprocess.run(["git", "init", "-q"], cwd=home, check=True)
            (Path(home) / "new.py").write_text("x = 1\n", encoding="utf-8")
            cwd = os.getcwd()
            os.chdir(home)
            try:
                paths = docket_cli.auto_scope_files()
            finally:
                os.chdir(cwd)
        # There is no HEAD yet, so git diff fails. ls-files still knows.
        self.assertEqual(paths, ("new.py",))

    def test_max_chars_is_checked_against_the_configured_minimum(self):
        with tempfile.TemporaryDirectory() as home:
            run(home, "init")
            run(home, "claim", "A premise holds here", "--state", "accepted", "--scope", ".")
            config = Path(home) / ".docket" / "config.toml"
            config.write_text("[budget]\nminimum = 2000\n", encoding="utf-8")
            rejected = run(home, "context", "--max-chars", "900")
        self.assertEqual(rejected.returncode, 2)
        self.assertIn("at least 2000", rejected.stderr)

    def test_auto_scope_falls_back_to_the_last_commit_on_a_clean_tree(self):
        with tempfile.TemporaryDirectory() as home:
            self._repo(home)
            cwd = os.getcwd()
            os.chdir(home)
            try:
                paths = docket_cli.auto_scope_files()
            finally:
                os.chdir(cwd)
        # The tree is clean; tracked.py is what the last commit touched.
        self.assertEqual(paths, ("tracked.py",))

    def test_auto_scope_is_empty_outside_a_repository(self):
        with tempfile.TemporaryDirectory() as plain:
            cwd = os.getcwd()
            os.chdir(plain)
            try:
                self.assertEqual(docket_cli.auto_scope_files(), ())
            finally:
                os.chdir(cwd)

    def test_auto_scope_caps_the_path_list(self):
        with tempfile.TemporaryDirectory() as home:
            self._repo(home)
            for index in range(6):
                (Path(home) / f"f{index}.py").write_text("x\n", encoding="utf-8")
            cwd = os.getcwd()
            os.chdir(home)
            try:
                self.assertEqual(len(docket_cli.auto_scope_files(limit=3)), 3)
            finally:
                os.chdir(cwd)

    def test_no_auto_scope_leaves_the_briefing_unscoped(self):
        with tempfile.TemporaryDirectory() as home:
            self._repo(home)
            (Path(home) / "tracked.py").write_text("x = 3\n", encoding="utf-8")
            run(home, "claim", "A premise holds here", "--scope", "tracked.py")
            self.assertNotIn("# files:", run(home, "context", "--no-auto-scope").stdout)
            self.assertIn("# files:", run(home, "context").stdout)

    def test_auto_scope_unions_git_paths_with_an_explicit_file(self):
        with tempfile.TemporaryDirectory() as home:
            self._repo(home)
            (Path(home) / "tracked.py").write_text("x = 3\n", encoding="utf-8")
            run(home, "claim", "A premise holds here", "--scope", "tracked.py")
            out = run(home, "context", "--auto-scope", "--file", "lib/given.py").stdout
            self.assertIn("lib/given.py", out)
            self.assertIn("tracked.py", out)


class ShowAtTests(unittest.TestCase):
    def test_show_at_hides_a_later_supersession(self):
        with tempfile.TemporaryDirectory() as home:
            run(home, "claim", "The cache is reliable", "--state", "accepted", "--scope", ".")
            run(
                home,
                "claim",
                "Replace the old premise",
                "--state",
                "accepted",
                "--supersedes",
                "c1",
                "--scope",
                ".",
            )
            early = run(home, "show", "c1", "--at", "c1", "--json")
            now = run(home, "show", "c1", "--json")
        # Assert the exit code first. Before the flag exists argparse rejects
        # it, stdout is empty, and a bare assertNotIn would pass.
        self.assertEqual(early.returncode, 0)
        # The projection always emits retired_by, so assert the value.
        self.assertIn('"retired_by": ""', early.stdout)
        self.assertIn('"retired_by": "c2"', now.stdout)

    def test_show_at_rejects_an_unknown_baseline(self):
        with tempfile.TemporaryDirectory() as home:
            run(home, "claim", "A premise holds here", "--state", "accepted", "--scope", ".")
            result = run(home, "show", "c1", "--at", "c99", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown record", result.stderr)

    def test_show_at_cuts_by_file_position_not_id_number(self):
        # d1's number (1) is lower than c7's (7) even though c7 comes first in
        # the file, and c8 supersedes c7 two records later. Global IDs are
        # monotonic today, so a real ledger cannot exercise this; go around
        # ledger.read()'s validation the way test_context.py's build_delta
        # tests do, to construct the ordering Part C's per-kind IDs will
        # produce.
        records = [
            make_record("claim", "Cache writes are durable", state="accepted", record_id="c7"),
            make_record(
                "decision", "Serve from a secondary region", choice="secondary", record_id="d1"
            ),
            make_record(
                "claim", "Replace the premise", state="accepted", supersedes=["c7"], record_id="c8"
            ),
        ]
        args = argparse.Namespace(ids=["c7"], at="d1", json=True, fields=None)
        out = io.StringIO()
        with mock.patch("docket.cli.query.read", return_value=records):
            with contextlib.redirect_stdout(out):
                rc = cli_query.cmd_show(args)
        self.assertEqual(rc, 0)
        self.assertIn('"retired_by": ""', out.getvalue())


class ContextDeltaTests(unittest.TestCase):
    def test_since_prints_only_what_followed_the_baseline(self):
        with tempfile.TemporaryDirectory() as home:
            run(home, "claim", "The very first premise", "--state", "accepted", "--scope", ".")
            run(home, "claim", "The very second premise", "--state", "accepted", "--scope", ".")
            result = run(home, "context", "--since", "c1")
        self.assertEqual(result.returncode, 0)
        self.assertIn("since: c1", result.stdout)
        self.assertIn("### c2 ", result.stdout)
        self.assertNotIn("### c1 ", result.stdout)

    def test_an_unknown_baseline_falls_back_to_a_full_briefing(self):
        with tempfile.TemporaryDirectory() as home:
            run(home, "claim", "The very first premise", "--state", "accepted", "--scope", ".")
            result = run(home, "context", "--since", "c99")
        self.assertEqual(result.returncode, 0)
        self.assertIn("unknown or stale", result.stderr)
        self.assertIn("### c1 ", result.stdout)

    def test_since_builds_the_baseline_from_file_position_not_id_number(self):
        # d1's number (1) is lower than c7's (7) though d1 follows c7 in the
        # file, and c8 supersedes c7 two records later. A numeric cutoff of 1
        # (from "d1") would drop c7 out of the baseline entirely, so its
        # retirement by c8 would never show as a change. Bypass
        # ledger.read()'s validation as in the --at test above: global IDs
        # are monotonic today, so a real ledger cannot disagree with its file
        # order.
        records = [
            make_record("claim", "Cache writes are durable", state="accepted", record_id="c7"),
            make_record(
                "decision", "Serve from a secondary region", choice="secondary", record_id="d1"
            ),
            make_record(
                "claim", "Replace the premise", state="accepted", supersedes=["c7"], record_id="c8"
            ),
        ]
        args = argparse.Namespace(
            for_harness=None,
            query="",
            file=[],
            max_chars=None,
            all_records=False,
            auto_scope=None,
            since="d1",
        )
        out = io.StringIO()
        # project() validates a monotonic global sequence, which this fixture
        # deliberately violates to model what Part C's per-kind IDs produce;
        # skip that check the way Task 2's build_delta tests do.
        with (
            mock.patch("docket.cli.context_cmd.read", return_value=records),
            mock.patch(
                "docket.cli.context_cmd.project",
                side_effect=lambda entries, **kw: ledger.project(entries, validated=True),
            ),
        ):
            with contextlib.redirect_stdout(out):
                rc = cli_context_cmd.cmd_context(args)
        self.assertEqual(rc, 0)
        stdout = out.getvalue()
        self.assertIn("since: d1", stdout)
        self.assertIn("### c8 ", stdout)
        self.assertIn("1 added, 0 corrected, 1 no longer available", stdout)

    def test_a_record_that_changed_and_newly_owes_review_prints_once(self):
        with tempfile.TemporaryDirectory() as home:
            for args in (
                ("claim", "Ground claim one holds", "--state", "accepted", "--scope", "."),
                ("claim", "Prerequisite claim two holds", "--state", "accepted", "--scope", "."),
                (
                    "decision",
                    "We commit to option three for the stated reasons",
                    "--choice",
                    "opt three",
                    "--supports",
                    "c1",
                    "--depends-on",
                    "c2",
                    "--rationale",
                    "r",
                    "--scope",
                    ".",
                    "--cost",
                    "none",
                ),
            ):
                self.assertEqual(run(home, *args).returncode, 0)
            first = run(home, "context", "--all").stdout.splitlines()[0]
            token = first.split("latest: ")[1].split()[0]
            for args in (
                ("claim", "Prerequisite claim two was wrong", "--state", "accepted", "--scope", ".")
                + ("--supersedes", "c2", "--supersede-reason", "reverse"),
                ("claim", "Ground claim one changed", "--state", "accepted", "--scope", ".")
                + ("--supersedes", "c1", "--supersede-reason", "revise"),
            ):
                self.assertEqual(run(home, *args).returncode, 0)
            result = run(home, "context", "--since", token)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("### d1 "), 1)
        self.assertIn("3 no longer available, 0 newly owe review", result.stdout)


class InitTests(unittest.TestCase):
    def test_init_ignores_the_lock_file(self):
        with tempfile.TemporaryDirectory() as home:
            run(home, "init")
            ignore = Path(home) / ".docket" / ".gitignore"
            self.assertTrue(ignore.is_file())
            self.assertIn("*.lock", ignore.read_text(encoding="utf-8"))

    def test_init_leaves_an_existing_ignore_file_alone(self):
        with tempfile.TemporaryDirectory() as home:
            ignore = Path(home) / ".docket" / ".gitignore"
            ignore.parent.mkdir(parents=True, exist_ok=True)
            ignore.write_text("# mine\n", encoding="utf-8")
            run(home, "init")
            self.assertEqual(ignore.read_text(encoding="utf-8"), "# mine\n")

    def test_init_twice_writes_the_merge_attribute_once(self):
        with tempfile.TemporaryDirectory() as home:
            subprocess.run(["git", "init", "-q"], cwd=home, check=True)
            self.assertEqual(run(home, "init").returncode, 0)
            second = run(home, "init")
            self.assertEqual(second.returncode, 0, second.stderr)
            lines = (Path(home) / ".gitattributes").read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines.count(".docket/ledger.jsonl merge=docket"), 1)

            def config(key):
                return subprocess.run(
                    ["git", "config", "--local", "--get", key],
                    cwd=home,
                    capture_output=True,
                    text=True,
                ).stdout.strip()

            expected = "docket merge-driver %O %A %B" if shutil.which("docket") else ""
            self.assertEqual(config("merge.docket.driver"), expected)
            self.assertEqual(config("merge.docket.name"), "")


class CheckTests(unittest.TestCase):
    def test_check_passes_on_a_good_ledger(self):
        with tempfile.TemporaryDirectory() as home:
            run(home, "claim", "A premise holds here", "--state", "accepted", "--scope", ".")
            result = run(home, "check")
        self.assertEqual(result.returncode, 0)
        self.assertIn("1 record", result.stdout)

    def test_check_reports_every_duplicate_and_ordering_fault(self):
        with tempfile.TemporaryDirectory() as home:
            ledger = Path(home) / ".docket" / "ledger.jsonl"
            ledger.parent.mkdir(parents=True, exist_ok=True)
            rows = [
                docket_cli.make_record(
                    "claim", "First", state="accepted", author="t", record_id="c1"
                ),
                docket_cli.make_record(
                    "claim", "Branch A", state="accepted", author="t", record_id="c2"
                ),
                docket_cli.make_record(
                    "claim", "Branch B", state="accepted", author="t", record_id="c2"
                ),
                docket_cli.make_record(
                    "claim", "Older", state="accepted", author="t", record_id="c1"
                ),
            ]
            ledger.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
            result = run(home, "check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("duplicate id c2", result.stdout)
        self.assertIn("line 3", result.stdout)
        self.assertIn("line 4", result.stdout)
        self.assertIn("docket rebase", result.stdout)


class RebaseCommandTests(unittest.TestCase):
    def test_rebase_appends_a_renumbered_tail(self):
        with tempfile.TemporaryDirectory() as home:
            # Without init the ledger lives under DOCKET_HOME
            # (tests/test_docket.py:22, bin/docket:160), so .docket/ledger.jsonl
            # does not exist and read_text() raises.
            run(home, "init")
            run(home, "claim", "Shared premise holds here", "--state", "accepted", "--scope", ".")
            other = Path(home) / "other.jsonl"
            mine = (Path(home) / ".docket" / "ledger.jsonl").read_text()
            theirs = docket_cli.make_record(
                "claim", "Their premise", state="accepted", author="t", record_id="c2"
            )
            other.write_text(mine + json.dumps(theirs) + "\n")
            run(home, "claim", "My premise holds here", "--state", "accepted", "--scope", ".")
            preview = run(home, "rebase", str(other), "--dry-run")
            self.assertIn("c2 -> c3", preview.stdout)
            before = (Path(home) / ".docket" / "ledger.jsonl").read_text()
            self.assertNotIn("Their premise", before)
            result = run(home, "rebase", str(other))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(run(home, "check").returncode, 0)
            after = (Path(home) / ".docket" / "ledger.jsonl").read_text()
        self.assertIn("Their premise", after)


def _where_ledger(root):
    """c1 and q2, then d3 retired by d4, which d5 retires in turn."""
    (root / ".git").mkdir()
    path = root / ".docket" / "ledger.jsonl"
    path.parent.mkdir()
    records = [
        make_record(
            "claim", "Writes are durable.", state="accepted", author="test", record_id="c1"
        ),
        make_record("question", "Where does the cache live", author="test", record_id="q2"),
        make_record(
            "decision",
            "The cache lives in Redis.",
            choice="Redis",
            supports=[["c1"]],
            pinned=True,
            author="test",
            record_id="d3",
        ),
        make_record(
            "decision",
            "The cache lives in memory.",
            choice="memory",
            supersedes=["d3"],
            author="test",
            record_id="d4",
        ),
        make_record(
            "decision",
            "The cache lives on disk.",
            choice="disk",
            supersedes=["d4"],
            author="test",
            record_id="d5",
        ),
    ]
    path.write_text("\n".join(json.dumps(item) for item in records) + "\n")
    return path


def _graph_args(**overrides):
    values = {
        "style": None,
        "state": None,
        "kind": None,
        "find": None,
        "plain": True,
        "pretty": False,
        "interactive": False,
        "no_interactive": False,
        "where": None,
        "format": None,
        "out": None,
        "superseded": False,
        "detail": 40,
        "direction": "LR",
    }
    values.update(overrides)
    return argparse.Namespace(**values)


class RetireLineReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".git").mkdir()
        path = self.root / ".docket" / "ledger.jsonl"
        path.parent.mkdir()
        line = retirements.make("c1", "Redundant with the code.", author="test")
        line["id"] = "c1.x1"
        records = [
            make_record(
                "claim", "Writes are durable.", state="accepted", author="test", record_id="c1"
            ),
            make_record(
                "claim", "Reads are fast.", state="accepted", author="test", record_id="c2"
            ),
            line,
        ]
        path.write_text("".join(json.dumps(item) + "\n" for item in records))

    def test_list_hides_a_line_retired_record_unless_asked(self):
        plain = run(self.root, "list", "--plain").stdout
        self.assertNotIn("c1", plain)
        self.assertIn("c2", plain)
        self.assertIn("c1", run(self.root, "list", "--plain", "--superseded").stdout)

    def test_show_names_the_retire_line_and_its_reason(self):
        out = run(self.root, "show", "c1").stdout
        self.assertIn("Retired by: c1.x1", out)
        self.assertIn("Reason: Redundant with the code.", out)

    def test_graph_draws_the_record_as_retired(self):
        result = run(self.root, "graph", "--no-interactive", "--plain")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("retired by c1.x1", result.stdout)


class RetireCliTests(unittest.TestCase):
    def test_retire_prints_the_line_and_warns_about_citers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            self.assertEqual(
                run(root, "claim", "Writes are always durable.", "--scope", ".").returncode, 0
            )
            second = run(
                root, "claim", "Reads are always fast.", "--supports", "c1", "--scope", "."
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            result = run(root, "retire", "c1", "--reason", "In the code.")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "c1.x1  retires c1")
            self.assertIn("records citing c1 now owe review: c2", result.stderr)
            missing = run(root, "retire", "c9", "--reason", "x")
            self.assertEqual(missing.returncode, 1)


class ResolveCliTests(unittest.TestCase):
    def test_resolve_prints_a_retire_line_per_loser_and_the_consequences(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            self.assertEqual(run(root, "question", "Which store do we use?").returncode, 0)
            for text in ("Use Postgres for storage", "Use SQLite for storage"):
                made = run(
                    root,
                    "decision",
                    text,
                    "--choice",
                    text.split()[1],
                    "--cost",
                    "none",
                    "--answers",
                    "q1",
                    "--scope",
                    ".",
                )
                self.assertEqual(made.returncode, 0, made.stderr)
            self.assertEqual(
                run(
                    root,
                    "claim",
                    "Postgres is installed on every host.",
                    "--state",
                    "accepted",
                    "--supports",
                    "d2",
                    "--scope",
                    ".",
                ).returncode,
                0,
            )
            result = run(root, "resolve", "q1", "--keep", "d1")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "d2.x1  retires d2")
            self.assertIn("records citing d2 now owe review", result.stderr)
            again = run(root, "resolve", "q1", "--keep", "d1")
            self.assertEqual(again.returncode, 1)
            self.assertIn("q1 is not conflicted", again.stderr)


class OweReviewNoteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / ".git").mkdir()

    def make(self, *args):
        result = run(self.root, *args, "--scope", ".")
        self.assertEqual(result.returncode, 0, result.stderr)

    def decision(self, text, *extra):
        self.make("decision", text, "--choice", text.split()[1], "--cost", "none", *extra)

    def test_retire_leaves_a_question_out_of_the_owe_review_list(self):
        self.make("claim", "Writes are always durable.", "--state", "accepted")
        self.make("question", "Does anything depend on durable writes?", "--supports", "c1")
        self.make("claim", "Reads are always fast.", "--state", "accepted", "--supports", "c1")
        result = run(self.root, "retire", "c1", "--reason", "In the code.")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("now owe review: c2", result.stderr)
        self.assertNotIn("q1", result.stderr)

    def test_resolve_leaves_records_it_retires_out_of_the_owe_review_list(self):
        self.make("question", "Which store do we use?")
        self.decision("Use Postgres for storage", "--answers", "q1")
        self.decision("Use SQLite for storage", "--answers", "q1")
        self.decision("Use MySQL for storage", "--answers", "q1", "--supports", "d2")
        self.make(
            "claim", "SQLite is an embedded database.", "--state", "accepted", "--supports", "d2"
        )
        result = run(self.root, "resolve", "q1", "--keep", "d1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("records citing d2 now owe review: c1", result.stderr)
        self.assertNotIn("d3", result.stderr.replace("d3.x1", ""))


class RetireStrandedQuestionTests(unittest.TestCase):
    def check(self, answerer, *answerer_args):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            self.assertEqual(run(root, "question", "Which store do we use?").returncode, 0)
            made = run(root, answerer, *answerer_args, "--answers", "q1", "--scope", ".")
            self.assertEqual(made.returncode, 0, made.stderr)
            result = run(root, "retire", "c1" if answerer == "claim" else "d1", "--reason", "x")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("are open again: q1", result.stderr)

    def test_retiring_a_claim_that_answered_a_question(self):
        self.check("claim", "The store is Postgres", "--state", "accepted")

    def test_retiring_a_decision_that_answered_a_question(self):
        self.check("decision", "Use Postgres for storage", "--choice", "Postgres", "--cost", "none")


class ReopenNoteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / ".git").mkdir()
        self.assertEqual(run(self.root, "question", "Which store do we use?").returncode, 0)
        self.assertEqual(self.answer("Use Postgres for storage", "--answers", "q1").returncode, 0)

    def answer(self, text, *extra):
        return run(
            self.root,
            "decision",
            text,
            "--choice",
            text.split()[1],
            "--cost",
            "none",
            "--scope",
            ".",
            *extra,
        )

    def test_superseding_the_only_answer_says_the_question_is_open_again(self):
        result = self.answer(
            "Use SQLite for storage", "--supersedes", "d1", "--supersede-reason", "restate"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("q1 is open again", result.stderr)
        self.assertIn("--answers q1", result.stderr)

    def test_repeating_answers_keeps_it_quiet(self):
        result = self.answer(
            "Use SQLite for storage",
            "--answers",
            "q1",
            "--supersedes",
            "d1",
            "--supersede-reason",
            "restate",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("open again", result.stderr)

    def test_a_question_another_record_still_answers_stays_quiet(self):
        other = run(
            self.root,
            "claim",
            "Postgres is installed everywhere.",
            "--state",
            "accepted",
            "--answers",
            "q1",
            "--scope",
            ".",
        )
        self.assertEqual(other.returncode, 0, other.stderr)
        result = self.answer(
            "Use MySQL for storage", "--supersedes", "d1", "--supersede-reason", "restate"
        )
        self.assertNotIn("open again", result.stderr)

    def test_a_batch_note_names_the_question(self):
        line = json.dumps(
            {
                "kind": "decision",
                "text": "Use SQLite for storage",
                "choice": "SQLite",
                "alternatives": ["Postgres"],
                "rationale": "Simpler to run.",
                "cost_if_wrong": "none",
                "scope": ["."],
                "supersedes": ["d1"],
                "supersede_reason": "restate",
            }
        )
        batch = self.root / "batch.jsonl"
        batch.write_text(line + "\n")
        result = run(self.root, "record", str(batch))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("q1 is open again", result.stderr)


class LinkNudgeTests(unittest.TestCase):
    SCOPE = "docket/ledger.py"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "docket").mkdir()
        (self.root / self.SCOPE).write_text("x = 1\n")

    def git_init(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", self.SCOPE], cwd=self.root, check=True)

    def decide(self, text, *extra):
        return run(
            self.root,
            "decision",
            text,
            "--choice",
            text.split()[1],
            "--cost",
            "none",
            "--scope",
            self.SCOPE,
            *extra,
        )

    def batch_line(self, text):
        return json.dumps(
            {
                "kind": "decision",
                "text": text,
                "choice": text.split()[1],
                "rationale": "Because.",
                "cost_if_wrong": "none",
                "scope": [self.SCOPE],
            }
        )

    def test_an_unlinked_decision_names_the_overlapping_one(self):
        self.git_init()
        self.assertEqual(self.decide("Use Postgres for storage").returncode, 0)
        result = self.decide("Use SQLite for caches")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("docket: d2: no links; decisions with overlapping scope: d1.", result.stderr)
        self.assertEqual(result.stdout.split()[0], "d2")

    def test_a_linked_decision_gets_no_note(self):
        self.git_init()
        self.decide("Use Postgres for storage")
        result = self.decide("Use SQLite for caches", "--depends-on", "d1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("no links", result.stderr)

    def test_dry_run_gets_no_note(self):
        self.git_init()
        self.decide("Use Postgres for storage")
        result = self.decide("Use SQLite for caches", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("no links", result.stderr)

    def test_json_keeps_the_note_off_stdout(self):
        self.git_init()
        self.decide("Use Postgres for storage")
        result = self.decide("Use SQLite for caches", "--json")
        self.assertIn("no links", result.stderr)
        self.assertEqual(json.loads(result.stdout)["id"], "d2")

    def test_a_batch_notes_each_unlinked_decision_once_per_neighbour(self):
        self.git_init()
        self.decide("Use Postgres for storage")
        batch = self.root / "batch.jsonl"
        batch.write_text(
            self.batch_line("Use SQLite for caches") + "\n" + self.batch_line("Use Redis for jobs")
        )
        result = run(self.root, "record", str(batch))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("docket: d2: no links; decisions with overlapping scope: d1.", result.stderr)
        self.assertIn(
            "docket: d3: no links; decisions with overlapping scope: d2, d1.", result.stderr
        )

    def test_a_failing_note_step_leaves_the_write_reported_and_exit_zero(self):
        from docket.cli import record as cli_record

        self.git_init()
        self.decide("Use Postgres for storage")
        args = argparse.Namespace(
            text="Use SQLite for caches",
            choice="SQLite",
            cost="none",
            scope=[self.SCOPE],
            rationale="",
            supports=None,
            depends_on=None,
            answers=None,
            supersedes=None,
            supersede_reason=None,
            evidence=None,
            revisit=None,
            pin=False,
            state="adopted",
            alternative=None,
            decided_by=None,
            not_built=False,
            built=False,
            dry_run=False,
            json=False,
        )
        out, err = io.StringIO(), io.StringIO()
        cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, cwd)
        env = {"DOCKET_HOME": str(self.root / "global"), "DOCKET_AUTHOR": "test"}
        with (
            mock.patch.dict(os.environ, env),
            mock.patch.object(cli_record.link_nudge, "suggest_many", side_effect=OSError("boom")),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = cli_record.cmd_decision(args)
        self.assertEqual(code, 0, err.getvalue())
        self.assertTrue(out.getvalue().startswith("d2  "))
        self.assertNotIn("Traceback", err.getvalue())

    def test_a_failing_link_note_keeps_the_reopened_note(self):
        from docket.cli import record as cli_record

        with (
            mock.patch.object(cli_record, "_reopened", return_value=["docket: kept"]),
            mock.patch.object(cli_record, "_link_notes", side_effect=OSError("boom")),
        ):
            notes = cli_record._write_notes([{"id": "d1"}], "ledger", [])
        self.assertEqual(notes, ["docket: kept"])

    def test_outside_a_git_repository_there_is_no_note(self):
        self.decide("Use Postgres for storage")
        result = self.decide("Use SQLite for caches")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("no links", result.stderr)


class DivergedConflictShowTests(unittest.TestCase):
    def test_show_names_the_answers_when_both_are_retired(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            path = root / ".docket" / "ledger.jsonl"
            path.parent.mkdir()
            records = [
                make_record("question", "Which store do we use?", author="test", record_id="q1"),
                *(
                    make_record(
                        "decision",
                        f"Use store {n} for storage",
                        choice=f"store {n}",
                        author="test",
                        record_id=f"d{n}",
                        answers=["q1"],
                    )
                    for n in (1, 2)
                ),
            ]
            for target, kept in (("d2", "d1"), ("d1", "d2")):
                line = retirements.make(target, "x", question="q1", kept=kept, author="test")
                line["id"] = f"{target}.x1"
                records.append(line)
            path.write_text("".join(json.dumps(item) + "\n" for item in records))
            out = run(root, "show", "q1").stdout
            self.assertIn("Conflict: d1 (Use store 1", out)
            self.assertIn("d2 (Use store 2", out)


class DerivedFieldTests(unittest.TestCase):
    def test_fields_accepts_the_conflict_and_retirement_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            self.assertEqual(run(root, "question", "Which store do we use?").returncode, 0)
            result = run(
                root, "list", "--json", "--fields", "id,conflict,in_conflict,retired_reason"
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)[0]["id"], "q1")


class UnbuiltCliTests(unittest.TestCase):
    def test_not_built_shows_in_list_show_and_where(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            result = run(
                root,
                "decision",
                "Docket subsumes dominated sets.",
                "--choice",
                "x",
                "--not-built",
                "--scope",
                ".",
                "--cost",
                "none",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            result = run(root, "list", "--where", "is:unbuilt", "--plain")
            self.assertIn("d1", result.stdout)
            self.assertIn("adopted, not built", result.stdout)
            self.assertIn("adopted, not built", run(root, "show", "d1").stdout)
            self.assertIn("not built", run(root, "context").stdout)
            successor = run(
                root,
                "decision",
                "Docket subsumes sets eagerly.",
                "--choice",
                "y",
                "--supersedes",
                "d1",
                "--supersede-reason",
                "restate",
                "--scope",
                ".",
                "--cost",
                "none",
            )
            self.assertEqual(successor.returncode, 1)
            self.assertIn("--built or --not-built", successor.stderr)
            self.assertEqual(
                run(root, "list", "--where", "is:unbuilt", "--plain").stdout.count("d1"), 1
            )


class WhereCliTests(unittest.TestCase):
    def list_ids(self, root, *flags):
        result = run(root, "list", "--json", *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [item["id"] for item in json.loads(result.stdout)]

    def test_list_where_hides_retired_records_unless_asked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _where_ledger(root)
            self.assertEqual(self.list_ids(root, "--where", "kind:decision"), ["d5"])
            self.assertEqual(
                self.list_ids(root, "--where", "kind:decision", "--superseded"), ["d3", "d4", "d5"]
            )
            self.assertEqual(self.list_ids(root, "--where", "is:pinned"), [])
            self.assertEqual(self.list_ids(root, "--where", "is:pinned", "--superseded"), ["d3"])

    def test_list_where_is_retired_pulls_retired_records_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _where_ledger(root)
            self.assertEqual(self.list_ids(root, "--where", "is:retired"), ["d3", "d4"])

    def test_list_where_ands_with_kind(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _where_ledger(root)
            self.assertEqual(self.list_ids(root, "--where", "cache", "--kind", "question"), ["q2"])
            self.assertEqual(self.list_ids(root, "--where", "kind:decision", "--kind", "claim"), [])

    def test_list_where_takes_a_negated_query_after_an_equals_sign(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _where_ledger(root)
            self.assertEqual(self.list_ids(root, "--where=-kind:question"), ["c1", "d5"])

    def test_list_where_refuses_an_invalid_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _where_ledger(root)
            result = run(root, "list", "--where", "colour:red")
            self.assertEqual(result.returncode, 1)
            self.assertIn("unknown field colour", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_export_with_is_retired_keeps_retired_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _where_ledger(root)
            result = run(root, "export", "--format", "mermaid", "--where", "is:retired")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("d4 -- retires --> d3", result.stdout)
            self.assertIn("classDef retired", result.stdout)
            self.assertNotIn("d5", result.stdout)

    def test_static_graph_honours_where(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _where_ledger(root)
            result = run(root, "graph", "--no-interactive", "--plain", "--where", "kind:claim")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Writes are durable.", result.stdout)
            self.assertNotIn("on disk", result.stdout)

    def test_the_no_viewer_fallback_honours_where(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = _where_ledger(root)
            out, err = io.StringIO(), io.StringIO()
            with (
                mock.patch.object(docket_env, "ledger_path", lambda: path),
                mock.patch.object(cli_graph, "_graph_is_tty", lambda: True),
                mock.patch.object(cli_graph, "_graph_viewer_path", lambda: root / "missing"),
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
            ):
                code = cli_graph.cmd_graph(_graph_args(plain=False, where="kind:claim"))
            self.assertEqual(code, 0)
            self.assertIn("Writes are durable.", out.getvalue())
            self.assertNotIn("on disk", out.getvalue())
            self.assertIn("build", err.getvalue().lower())

    def test_an_invalid_where_exits_before_the_viewer_starts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = _where_ledger(root)
            viewer = root / "viewer"
            viewer.write_text("viewer")
            calls = []
            err = io.StringIO()
            with (
                mock.patch.object(docket_env, "ledger_path", lambda: path),
                mock.patch.object(cli_graph, "_graph_is_tty", lambda: True),
                mock.patch.object(cli_graph, "_graph_viewer_path", lambda: viewer),
                mock.patch.object(cli_graph.subprocess, "run", lambda *a, **k: calls.append(a)),
                contextlib.redirect_stderr(err),
            ):
                code = cli_main(["graph", "--where", "kind:nope"])
            self.assertEqual(code, 1)
            self.assertEqual(calls, [])
            self.assertIn("unknown kind nope", err.getvalue())

    def test_the_viewer_payload_carries_the_filter_and_the_callback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = _where_ledger(root)
            viewer = root / "viewer"
            viewer.write_text("viewer")
            seen = {}

            def fake_run(argv, **kwargs):
                seen["argv"] = argv
                seen["env"] = kwargs.get("env") or {}
                seen["payload"] = json.loads(Path(argv[2]).read_text())
                return subprocess.CompletedProcess(argv, 0)

            with (
                mock.patch.object(docket_env, "ledger_path", lambda: path),
                mock.patch.object(cli_graph, "_graph_is_tty", lambda: True),
                mock.patch.object(cli_graph, "_graph_viewer_path", lambda: viewer),
                mock.patch.object(cli_graph.subprocess, "run", fake_run),
            ):
                self.assertEqual(
                    cli_graph.cmd_graph(_graph_args(plain=False, where="kind:claim")), 0
                )
                payload = seen["payload"]
                self.assertEqual(payload["version"], 2)
                self.assertEqual(
                    [item["id"] for item in payload["entries"]], ["c1", "q2", "d3", "d4", "d5"]
                )
                self.assertEqual(payload["filter"], {"query": "kind:claim", "ids": ["c1"]})
                self.assertEqual(
                    json.loads(seen["env"]["DOCKET_GRAPH_FILTER_CMD"]),
                    [sys.executable, str(ROOT / "bin" / "docket"), "_filter-ids", "--"],
                )
                self.assertNotIn("--filter-cmd", seen["argv"])

                self.assertEqual(cli_graph.cmd_graph(_graph_args(plain=False)), 0)
                self.assertNotIn("filter", seen["payload"])
                self.assertIn("DOCKET_GRAPH_FILTER_CMD", seen["env"])

    def test_filter_ids_takes_a_negated_query_after_the_separator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _where_ledger(root)
            result = run(root, "_filter-ids", "--", "-kind:question")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.split(), ["c1", "d3", "d4", "d5"])
            result = run(root, "_filter-ids", "--", "kind:decision is:pinned")
            self.assertEqual(result.stdout.split(), ["d3"])

    def test_filter_ids_reports_a_bad_query_on_stderr(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _where_ledger(root)
            result = run(root, "_filter-ids", "--", "kind:nope")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("unknown kind nope", result.stderr.strip().splitlines()[-1])
            self.assertNotIn("Traceback", result.stderr)


class FeatureSkillTests(unittest.TestCase):
    def test_the_feature_skill_exists_and_declares_its_trigger(self):
        path = Path(__file__).parent.parent / "skills" / "docket-feature" / "SKILL.md"
        self.assertTrue(path.is_file(), "skills/docket-feature/SKILL.md is missing")
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), "skill needs YAML frontmatter")
        self.assertIn("name: docket-feature", text)
        self.assertIn("description:", text)
        self.assertNotIn("—", text, "no em dashes")

    def test_the_recording_skill_stays_about_recording(self):
        path = Path(__file__).parent.parent / "skills" / "docket" / "SKILL.md"
        text = path.read_text(encoding="utf-8")
        self.assertNotIn(
            "docket feature",
            text,
            "feature guidance belongs in docket-feature, or it loads on every "
            "task that records a claim",
        )


class BatchEventLineTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / ".git").mkdir()
        (self.root / ".docket").mkdir()
        (self.root / ".docket" / "ledger.jsonl").touch()
        self.assertEqual(
            run(
                self.root,
                "claim",
                "Writes are always durable.",
                "--state",
                "accepted",
                "--scope",
                ".",
            ).returncode,
            0,
        )
        made = run(
            self.root,
            "claim",
            "Reads are always fast.",
            "--state",
            "accepted",
            "--supports",
            "c1",
            "--scope",
            ".",
        )
        self.assertEqual(made.returncode, 0, made.stderr)
        self.ledger = self.root / ".docket" / "ledger.jsonl"

    def record_batch(self, *lines):
        env = dict(os.environ)
        env["DOCKET_HOME"] = str(self.root / "global")
        env["DOCKET_AUTHOR"] = "test"
        env["DOCKET_NO_UPDATE_CHECK"] = "1"
        env["XDG_STATE_HOME"] = str(self.root / "state")
        result = subprocess.run(
            [sys.executable, DOCKET, "record", "-"],
            cwd=self.root,
            env=env,
            input="\n".join(json.dumps(line) for line in lines),
            capture_output=True,
            text=True,
        )
        return result.returncode, result.stdout, result.stderr

    def test_a_batch_mixes_records_and_event_lines(self):
        code, out, err = self.record_batch(
            {
                "kind": "claim",
                "text": "Docket reads are fast.",
                "state": "accepted",
                "supersedes": ["c1"],
                "supersede_reason": "restate",
                "scope": ["."],
                "cost_if_wrong": "none",
            },
            {"kind": "retirement", "retires": "c2", "reason": "Redundant with @1."},
            {
                "kind": "correction",
                "corrects": "@1",
                "fields": {"rationale": "Measured."},
                "reason": "Add why.",
            },
        )
        self.assertEqual(code, 0, err)
        self.assertIn("c2.x1  retires c2", out)
        self.assertIn("c3.1  corrects c3", out)
        self.assertNotIn("Traceback", err)

    def test_an_id_on_a_batch_line_is_refused(self):
        code, _, err = self.record_batch(
            {"kind": "retirement", "id": "c2.x1", "retires": "c2", "reason": "R."}
        )
        self.assertEqual(code, 1)
        self.assertIn("line 1: unknown field(s): id", err)

    def test_the_expand_marker_is_not_a_batch_field(self):
        code, _, err = self.record_batch(
            {"kind": "retirement", "retires": "c2", "reason": "R.", "expand": True}
        )
        self.assertEqual(code, 1)
        self.assertIn("line 1: unknown field(s): expand", err)

    def test_a_failing_event_line_writes_nothing(self):
        before = self.ledger.read_text()
        code, _, err = self.record_batch(
            {
                "kind": "claim",
                "text": "Docket reads are fast.",
                "scope": ["."],
                "cost_if_wrong": "none",
            },
            {"kind": "review", "reviews": "c2", "note": "Nothing is owed yet."},
        )
        self.assertEqual(code, 1)
        self.assertIn("line 2", err)
        self.assertIn("nothing to review", err)
        self.assertEqual(self.ledger.read_text(), before)

    def test_a_review_after_its_flagging_line_succeeds(self):
        code, out, err = self.record_batch(
            {"kind": "retirement", "retires": "c1", "reason": "In the code."},
            {"kind": "review", "reviews": "c2", "note": "Still stands."},
        )
        self.assertEqual(code, 0, err)
        self.assertIn("c2.r1", out)

    def test_a_second_review_of_one_record_fails_the_batch(self):
        code, _, err = self.record_batch(
            {"kind": "retirement", "retires": "c1", "reason": "In the code."},
            {"kind": "review", "reviews": "c2", "note": "Still stands."},
            {"kind": "review", "reviews": "c2", "note": "Again."},
        )
        self.assertEqual(code, 1)
        self.assertIn("line 3", err)

    def test_a_correction_goes_through_the_headline_rule(self):
        code, _, err = self.record_batch(
            {
                "kind": "correction",
                "corrects": "c1",
                "fields": {"text": "Too short."},
                "reason": "x",
            }
        )
        self.assertEqual(code, 1)
        self.assertIn("line 1", err)
        self.assertIn("words", err)

    def test_an_unhashable_kind_is_a_clean_error(self):
        code, _, err = self.record_batch({"kind": ["x"], "text": "Some four word text."})
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertIn("line 1", err)

    def test_a_correction_cannot_target_an_event_line(self):
        code, _, err = self.record_batch(
            {"kind": "retirement", "retires": "c2", "reason": "R."},
            {"kind": "correction", "corrects": "@1", "fields": {"text": "x"}, "reason": "y"},
        )
        self.assertEqual(code, 1)
        self.assertIn("line 2: a correction can only target a record", err)

    def test_a_non_boolean_built_is_refused(self):
        code, _, err = self.record_batch(
            {
                "kind": "decision",
                "text": "Docket subsumes dominated sets.",
                "choice": "x",
                "built": "no",
                "scope": ["."],
                "cost_if_wrong": "none",
            }
        )
        self.assertEqual(code, 1)
        self.assertIn("line 1: built must be true or false", err)


class ShowManyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        for text in ("The first premise holds", "The second premise holds"):
            run(self.root, "claim", text, "--state", "accepted", "--scope", ".")

    def test_two_ids_json_is_a_list_in_argument_order(self):
        result = run(self.root, "show", "c2", "c1", "--json")
        self.assertEqual(result.returncode, 0)
        self.assertEqual([e["id"] for e in json.loads(result.stdout)], ["c2", "c1"])

    def test_one_id_json_is_still_a_bare_object(self):
        result = run(self.root, "show", "c1", "--json")
        self.assertIsInstance(json.loads(result.stdout), dict)

    def test_fields_keep_only_the_named_keys(self):
        result = run(self.root, "show", "c1", "c2", "--json", "--fields", "id,state")
        self.assertEqual(
            json.loads(result.stdout),
            [{"id": "c1", "state": "accepted"}, {"id": "c2", "state": "accepted"}],
        )

    def test_fields_filter_a_single_object_too(self):
        result = run(self.root, "show", "c1", "--json", "--fields", "id")
        self.assertEqual(json.loads(result.stdout), {"id": "c1"})

    def test_fields_without_json_exits_2(self):
        result = run(self.root, "show", "c1", "--fields", "id")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--fields needs --json", result.stderr)

    def test_an_unknown_id_still_prints_the_known_ones(self):
        result = run(self.root, "show", "c1", "c9", "c2")
        self.assertEqual(result.returncode, 1)
        self.assertIn("The first premise holds", result.stdout)
        self.assertIn("The second premise holds", result.stdout)
        self.assertIn("docket: no entry c9", result.stderr)

    def test_json_array_holds_only_the_found_records(self):
        result = run(self.root, "show", "c1", "c9", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual([e["id"] for e in json.loads(result.stdout)], ["c1"])

    def test_text_mode_separates_records_with_a_blank_line(self):
        result = run(self.root, "show", "c1", "c2")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(result.stdout.split("\n\nc2  ")), 2)

    def test_a_correction_line_id_mixes_with_record_ids(self):
        run(self.root, "correct", "c1", "--text", "The first premise holds, revised")
        result = run(self.root, "show", "c1", "c1.1", "--json", "--fields", "id,kind")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            [{"id": "c1", "kind": "claim"}, {"id": "c1.1", "kind": "correction"}],
        )


class ListCountTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        run(
            self.root,
            "claim",
            "The first premise holds",
            "--state",
            "accepted",
            "--scope",
            "src/,docs/",
        )
        run(
            self.root, "claim", "The second premise holds", "--state", "accepted", "--scope", "src/"
        )
        run(self.root, "question", "Is the third premise open?")
        run(
            self.root, "decision", "Pick one of three", "--choice", "A", "--depends-on", "c1",
            "--scope", "src/", "--cost", "none",
        )  # fmt: skip

    def test_count_prints_one_integer(self):
        result = run(self.root, "list", "--count")
        self.assertEqual(result.stdout, "4\n")

    def test_count_follows_the_filters(self):
        result = run(self.root, "list", "--kind", "decision", "--count")
        self.assertEqual(result.stdout, "1\n")

    def test_count_json(self):
        result = run(self.root, "list", "--count", "--json")
        self.assertEqual(json.loads(result.stdout), {"count": 4})

    def test_zero_matches_prints_zero(self):
        result = run(self.root, "list", "--find", "nosuchtext", "--count")
        self.assertEqual((result.returncode, result.stdout), (0, "0\n"))

    def test_count_by_state_sorts_by_count_then_value(self):
        result = run(self.root, "list", "--count-by", "state")
        self.assertEqual(result.stdout, "accepted\t2\nadopted\t1\nopen\t1\n")

    def test_count_by_list_field_counts_each_item_and_none(self):
        result = run(self.root, "list", "--count-by", "scope", "--json")
        counts = json.loads(result.stdout)
        self.assertEqual(counts, {"src/": 3, "(none)": 1, "docs/": 1})
        self.assertEqual(list(counts), ["src/", "(none)", "docs/"])

    def test_count_by_supports_counts_each_cited_id_once_per_record(self):
        run(
            self.root, "claim", "Shares c1 across two sets", "--scope", "src/",
            "--supports", "c1,c2", "--supports", "c1",
        )  # fmt: skip
        result = run(self.root, "list", "--kind", "claim", "--count-by", "supports", "--json")
        counts = json.loads(result.stdout)
        self.assertEqual(counts, {"(none)": 2, "c1": 1, "c2": 1})
        self.assertEqual(list(counts), ["(none)", "c1", "c2"])

    def test_count_honours_where(self):
        result = run(self.root, "list", "--where", "kind:decision", "--count")
        self.assertEqual(result.stdout, "1\n")

    def test_count_by_unknown_field_exits_2(self):
        result = run(self.root, "list", "--count-by", "nosuch")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown field 'nosuch'", result.stderr)

    def test_count_by_takes_exactly_one_field(self):
        result = run(self.root, "list", "--count-by", "state,kind")
        self.assertEqual(result.returncode, 2)

    def test_count_excludes_oneline_and_count_by(self):
        for flags in (("--oneline",), ("--count-by", "state")):
            result = run(self.root, "list", "--count", *flags)
            self.assertEqual(result.returncode, 2, flags)
        result = run(self.root, "list", "--count-by", "state", "--oneline")
        self.assertEqual(result.returncode, 2)


class ListWhereRelationTests(unittest.TestCase):
    def test_orphan_ignores_a_decision_that_only_links_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run(root, "claim", "The first premise holds", "--state", "accepted", "--scope", ".")
            for text, choice, links in (
                ("Pick the first option", "A", ["--depends-on", "c1"]),
                ("Pick the second option", "B", []),
            ):
                run(
                    root,
                    "decision",
                    text,
                    "--choice",
                    choice,
                    "--cost",
                    "none",
                    "--scope",
                    ".",
                    *links,
                )
            result = run(root, "list", "--json", "--kind", "decision", "--where", "is:orphan")
            self.assertEqual([e["id"] for e in json.loads(result.stdout)], ["d2"])
            cited = run(root, "list", "--json", "--where", "is:cited")
            self.assertEqual([e["id"] for e in json.loads(cited.stdout)], ["c1"])
            ids = run(root, "_filter-ids", "--", "cites:c1")
            self.assertEqual(ids.stdout.split(), ["d1"])

    def test_export_and_graph_find_cited_before_narrowing_by_kind(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run(root, "claim", "The first premise holds", "--state", "accepted", "--scope", ".")
            run(
                root, "decision", "Pick the first option", "--choice", "A", "--cost", "none",
                "--scope", ".", "--depends-on", "c1",
            )  # fmt: skip
            exported = run(
                root,
                *("export", "--format", "mermaid", "--kind", "claim"),
                *("--where", "is:cited", "--include-orphans"),
            )
            self.assertIn("c1", exported.stdout)
            graphed = run(root, "graph", "--plain", "--kind", "claim", "--where", "is:cited")
            self.assertIn("c1", graphed.stdout)
            none = run(root, "graph", "--plain", "--kind", "claim", "--where", "is:orphan")
            self.assertNotIn("c1", none.stdout)

    def test_count_refuses_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            for flag in ("--count", "--count-by"):
                extra = ["kind"] if flag == "--count-by" else []
                result = run(Path(tmp), "list", "--json", "--fields", "id", flag, *extra)
                self.assertEqual(result.returncode, 2, flag)
                self.assertIn("--fields", result.stderr)


if __name__ == "__main__":
    unittest.main()
