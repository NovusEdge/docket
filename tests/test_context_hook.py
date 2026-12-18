import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DOCKET = str(Path(__file__).parent.parent / "bin" / "docket")


class FromHookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        (self.root / ".git").mkdir(parents=True)
        self.env = {
            **os.environ,
            "DOCKET_HOME": str(Path(tmp.name) / "home"),
            "DOCKET_AUTHOR": "test",
            "DOCKET_NO_UPDATE_CHECK": "1",
            "XDG_STATE_HOME": str(Path(tmp.name) / "state"),
        }
        # A developer's own opt-out would silence the hints these tests assert.
        self.env.pop("DOCKET_HOOKS", None)
        self.cli("init")
        self.cli("question", "Which cache should we use?")
        self.shown = Path(tmp.name) / "state" / "docket" / "hook-shown" / "s1"

    def cli(self, *args, stdin=None):
        return subprocess.run(
            [sys.executable, DOCKET, *args],
            cwd=self.root,
            env=self.env,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_compact_empties_the_session_set(self):
        self.shown.parent.mkdir(parents=True)
        self.shown.write_text("d1\tsrc/a.py\n")
        done = self.cli(
            "context", "--from-hook", stdin=json.dumps({"session_id": "s1", "source": "compact"})
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Which cache", done.stdout)
        self.assertFalse(self.shown.exists())

    def test_resume_keeps_the_session_set(self):
        self.shown.parent.mkdir(parents=True)
        self.shown.write_text("d1\tsrc/a.py\n")
        self.cli(
            "context", "--from-hook", stdin=json.dumps({"session_id": "s1", "source": "resume"})
        )
        self.assertTrue(self.shown.exists())

    def test_a_non_json_payload_still_prints_the_briefing(self):
        done = self.cli("context", "--from-hook", stdin="not json")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Which cache", done.stdout)

    def test_an_unwritable_state_directory_does_not_cost_the_briefing(self):
        state = Path(self.env["XDG_STATE_HOME"])
        state.mkdir(parents=True, exist_ok=True)
        (state / "docket").write_text("a file where a directory should be")
        done = self.cli(
            "context", "--from-hook", stdin=json.dumps({"session_id": "s1", "source": "compact"})
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Which cache", done.stdout)

    def test_an_explicit_scope_keeps_the_full_index(self):
        (self.root / "cache.py").write_text("")
        self.cli(
            "decision",
            "Cache entries live in redis",
            "--choice",
            "c",
            "--cost",
            "none",
            "--scope",
            "cache.py",
        )
        payload = json.dumps({"session_id": "s1", "source": "startup"})
        hooked = self.cli("context", "--from-hook", stdin=payload)
        self.assertIn("# shown when", hooked.stdout)
        for flag in (("--all",), ("--query", "cache"), ("--file", "x.py")):
            done = self.cli("context", "--from-hook", *flag, stdin=payload)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertNotIn("# shown when", done.stdout, flag)

    def test_a_terminal_on_stdin_is_not_read(self):
        import pty

        parent, child = pty.openpty()
        self.addCleanup(os.close, parent)
        done = subprocess.run(
            [sys.executable, DOCKET, "context", "--from-hook"],
            cwd=self.root,
            env=self.env,
            stdin=child,
            capture_output=True,
            text=True,
            timeout=20,
        )
        os.close(child)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Which cache", done.stdout)


class CodexHooksTests(unittest.TestCase):
    def test_codex_keeps_todays_commands(self):
        root = Path(__file__).parent.parent
        manifest = json.loads((root / ".codex-plugin" / "plugin.json").read_text())
        self.assertEqual(manifest["hooks"], "./hooks/codex-hooks.json")
        hooks = json.loads((root / "hooks" / "codex-hooks.json").read_text())["hooks"]
        start = hooks["SessionStart"][0]["hooks"][0]["command"]
        self.assertTrue(start.endswith('/bin/docket" context'), start)
        self.assertNotIn("Read", hooks["PreToolUse"][0]["matcher"])
