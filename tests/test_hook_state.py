import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from docket import hook_state


class HookStateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        patcher = mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.base / "state")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_session_key_prefers_the_payload_and_adds_the_agent(self):
        self.assertEqual(hook_state.session_key({"session_id": "a/b"}, {}), "a_b")
        self.assertEqual(
            hook_state.session_key({"session_id": "s", "agent_id": "ag 1"}, {}), "s.ag_1"
        )
        self.assertEqual(hook_state.session_key({}, {"SESSION_ID": "env"}), "env")
        self.assertEqual(hook_state.session_key({}, {}), "")

    def test_state_round_trips(self):
        path = hook_state.shown_file("s")
        hook_state.mark_shown(path, ["d1", "c2"], "src/a.py")
        hook_state.mark_file_done(path, "src/a.py", "10:20")
        ids, files = hook_state.read_state(path)
        self.assertEqual(ids, {"d1", "c2"})
        self.assertEqual(files, {"src/a.py": "10:20"})
        hook_state.reset(path)
        self.assertEqual(hook_state.read_state(path), (set(), {}))
        hook_state.reset(path)  # a missing file is fine

    def test_sweep_removes_week_old_files_in_both_directories(self):
        old_dir = self.base / "state" / "docket" / "hook-seen"
        old_dir.mkdir(parents=True)
        stale, legacy = hook_state.shown_file("old"), old_dir / "legacy"
        hook_state.mark_shown(stale, ["d1"], "a.py")
        legacy.write_text("a.py\n")
        fresh = hook_state.shown_file("new")
        hook_state.mark_shown(fresh, ["d2"], "b.py")
        week_ago = time.time() - 8 * 24 * 3600
        for path in (stale, legacy):
            os.utime(path, (week_ago, week_ago))
        hook_state.sweep()
        self.assertFalse(stale.exists())
        self.assertFalse(legacy.exists())
        self.assertTrue(fresh.exists())

    def test_covers_matches_exact_files_and_deep_directories(self):
        self.assertTrue(hook_state.covers("./src/a.py", "src/a.py"))
        self.assertTrue(hook_state.covers("docket/web/**", "docket/web/app/x.py"))
        self.assertTrue(hook_state.covers("docket/web/", "docket/web/x.py"))
        self.assertFalse(hook_state.covers("docs/**", "docs/a.md"))
        self.assertFalse(hook_state.covers("src/*.py", "src/a.py"))

    def test_deliverable_checks_the_tree(self):
        root = self.base / "repo"
        (root / "src" / "web").mkdir(parents=True)
        (root / "src" / "a.py").write_text("")
        self.assertTrue(hook_state.deliverable("src/a.py", root))
        self.assertTrue(hook_state.deliverable("src/web/**", root))
        self.assertFalse(hook_state.deliverable("src/gone.py", root))
        self.assertFalse(hook_state.deliverable("launch", root))
        self.assertFalse(hook_state.deliverable("src/**", root))
        self.assertFalse(hook_state.deliverable("src/*.py", root))
