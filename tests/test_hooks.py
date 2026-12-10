"""Tests for hooks/telltale.py, run the way Claude Code runs it: an event on stdin."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import REPO, commit_all, git, git_repo

HOOK = REPO / "plugin" / "hooks" / "telltale.py"

GOOD_LOG = "# rfc-0014-p2 · x\n\n**Drift count: 0**\n"
BAD_LOG = "# rfc-0014-p2 · x\n\n```divergence\ndecision: D-1\n```\n"


def hook(event_name: str, event: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HOOK), event_name], input=json.dumps(event),
                          capture_output=True, text=True, timeout=60)


class Hooks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git_repo(self.root)
        (self.root / "logs").mkdir()
        (self.root / "README.md").write_text("x\n")
        commit_all(self.root, "base")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def edit(self, path):
        return hook("post-edit", {"cwd": str(self.root), "tool_name": "Write",
                                  "tool_input": {"file_path": str(path)}})

    def test_a_good_log_passes_silently(self):
        proc = self.edit(self.write("logs/rfc-0014-p2.md", GOOD_LOG))
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def test_a_bad_log_goes_back_to_the_session(self):
        proc = self.edit(self.write("logs/rfc-0014-p2.md", BAD_LOG))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("logs/rfc-0014-p2.md fails its check", proc.stderr)
        self.assertIn("Drift count", proc.stderr)

    def test_other_files_are_not_checked(self):
        proc = self.edit(self.write("src/app.md", BAD_LOG))
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def test_a_relative_path_resolves_against_the_repository(self):
        self.write("logs/rfc-0014-p2.md", BAD_LOG)
        self.assertEqual(self.edit(Path("logs/rfc-0014-p2.md")).returncode, 2)

    def test_an_rfc_problem_naming_another_file_is_not_reported(self):
        self.write("rfcs/INDEX.md", "# RFCs\n")
        proc = self.edit(self.write("rfcs/0001-a.md", "# RFC 0001: A\n"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("0001-a.md", proc.stderr)
        self.write("rfcs/0002-b.md", "# RFC 0002: B\n")
        self.assertNotIn("0002-b.md", self.edit(self.root / "rfcs/0001-a.md").stderr)

    def test_stop_blocks_once_on_a_changed_bad_log(self):
        self.write("logs/rfc-0014-p2.md", BAD_LOG)
        proc = hook("stop", {"cwd": str(self.root), "stop_hook_active": False})
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout)["decision"], "block")
        again = hook("stop", {"cwd": str(self.root), "stop_hook_active": True})
        self.assertEqual((again.returncode, again.stdout), (0, ""))

    def test_stop_lets_a_good_or_unchanged_log_through(self):
        self.write("logs/rfc-0014-p1.md", BAD_LOG)
        commit_all(self.root, "an old log, already on the base")
        git(self.root, "update-ref", "refs/remotes/origin/HEAD", "HEAD")
        self.write("logs/rfc-0014-p2.md", GOOD_LOG)
        proc = hook("stop", {"cwd": str(self.root)})
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))

    def test_stop_checks_logs_committed_on_the_branch(self):
        git(self.root, "update-ref", "refs/remotes/origin/HEAD", "HEAD")
        self.write("logs/rfc-0014-p2.md", BAD_LOG)
        commit_all(self.root, "phase 2")
        proc = hook("stop", {"cwd": str(self.root)})
        self.assertEqual(json.loads(proc.stdout)["decision"], "block")

    def test_a_malformed_event_fails_open(self):
        proc = subprocess.run([sys.executable, str(HOOK), "stop"], input="not json",
                              capture_output=True, text=True, timeout=60)
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
