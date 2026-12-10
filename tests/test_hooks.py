"""The hooks, fed the JSON Claude Code sends them."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import HOOK, commit_all, git, git_repo, hook, telltale


class Hooks(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git_repo(self.root)
        (self.root / "src").mkdir()
        (self.root / "src" / "store.py").write_text("a\n")
        for args in (("new", "Sessions"), ("row", "add", "1", "--grade", "LOCKED", "--text", "Redis.", "--path", "src/**")):
            self.assertEqual(telltale(self.root, *args).returncode, 0)
        self.folder = next((self.root / ".telltale" / "rfcs").iterdir())
        commit_all(self.root, "base")
        git(self.root, "update-ref", "refs/remotes/origin/HEAD", "HEAD")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def decision(self, done: subprocess.CompletedProcess[str]) -> str | None:
        return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] if done.stdout.strip() else None

    def test_hand_edits_to_the_yaml_are_refused_and_the_prose_is_not(self) -> None:
        for name in ("decisions.yaml", "phases/p1.yaml"):
            done = hook(self.root, "pre-edit", {"tool_name": "Edit", "tool_input": {"file_path": str(self.folder / name)}})
            self.assertEqual(self.decision(done), "deny", name)
            self.assertIn("telltale", json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"])
        rel = str((self.folder / "design.md").relative_to(self.root))
        self.assertIsNone(self.decision(hook(self.root, "pre-edit", {"tool_name": "Write", "tool_input": {"file_path": rel}})))

    def test_the_owner_switch_is_refused_from_a_session(self) -> None:
        done = hook(self.root, "pre-bash", {"tool_name": "Bash", "tool_input": {"command": "telltale row grade 1 1 OPEN --why w --owner"}})
        self.assertEqual(self.decision(done), "deny")
        done = hook(self.root, "pre-bash", {"tool_name": "Bash", "tool_input": {"command": "telltale row grade 1 2 OPEN --why 'no --owner here'"}})
        self.assertEqual(self.decision(done), "deny")  # the switch anywhere in a telltale call is refused, quoted or not
        self.assertIsNone(self.decision(hook(self.root, "pre-bash", {"tool_name": "Bash", "tool_input": {"command": "ls --owner"}})))

    def test_post_edit_returns_a_design_problem_with_exit_2(self) -> None:
        design = self.folder / "design.md"
        design.write_text(design.read_text().replace("# RFC 0001", "# RFC 0009"))
        done = hook(self.root, "post-edit", {"tool_name": "Edit", "tool_input": {"file_path": str(design)}})
        self.assertEqual(done.returncode, 2)
        self.assertIn("the title says RFC 0009", done.stderr)

    def test_stop_blocks_once_on_silence_then_lets_the_session_go(self) -> None:
        (self.root / "src" / "store.py").write_text("b\n")
        done = hook(self.root, "stop", {"stop_hook_active": False})
        self.assertEqual(json.loads(done.stdout)["decision"], "block")
        self.assertIn("LOCKED row 1 governs src/store.py", done.stdout)
        self.assertEqual(hook(self.root, "stop", {"stop_hook_active": True}).stdout, "")
        telltale(self.root, "log", "add", "1", "p1", "--decision", "1", "--kind", "resolved", "--claim", "still Redis", "--evidence", "src/store.py:1")
        self.assertEqual(hook(self.root, "stop", {"stop_hook_active": False}).stdout, "")

    def test_session_start_speaks_only_where_rfcs_exist(self) -> None:
        self.assertIn("telltale log", hook(self.root, "session-start", {}).stdout)
        with tempfile.TemporaryDirectory() as empty:
            git_repo(Path(empty))
            self.assertEqual(hook(Path(empty), "session-start", {}).stdout, "")

    def test_a_malformed_event_fails_open(self) -> None:
        done = subprocess.run([sys.executable, str(HOOK), "stop"], check=False, input="not json", capture_output=True, text=True, cwd=self.root)
        self.assertEqual((done.returncode, done.stdout), (0, ""))
        self.assertIn("hook skipped", done.stderr)


if __name__ == "__main__":
    unittest.main()
