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
        self.folder = next((self.root / ".telltale" / "specs").iterdir())
        commit_all(self.root, "base")
        git(self.root, "update-ref", "refs/remotes/origin/HEAD", "HEAD")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def decision(self, done: subprocess.CompletedProcess[str]) -> str | None:
        return json.loads(done.stdout)["hookSpecificOutput"].get("permissionDecision") if done.stdout.strip() else None

    def added(self, done: subprocess.CompletedProcess[str]) -> str:
        return json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"] if done.stdout.strip() else ""

    def edit(self, path: str, mode: str = "pre-edit", **extra: object) -> subprocess.CompletedProcess[str]:
        return hook(self.root, mode, {"session_id": "s1", "tool_name": "Edit", "tool_input": {"file_path": path}, **extra})

    def test_the_governing_row_is_shown_once_per_agent(self) -> None:
        first = self.added(self.edit("src/store.py"))
        self.assertIn("Spec 0001 row 1 (LOCKED), over src/store.py: Redis.", first)
        self.assertIn("LOCKED, log a halt and stop", first)
        self.assertIn("telltale log add 1 p0 --decision ROW", first, "outside a phase, the log is p0")
        self.assertEqual(self.added(self.edit("src/store.py")), "")
        self.assertIn("row 1", self.added(self.edit("src/store.py", agent_id="agent-2")))
        self.assertEqual(self.added(self.edit("README.md")), "")

    def test_an_open_rows_lean_comes_with_it(self) -> None:
        self.assertEqual(telltale(self.root, "row", "add", "1", "--grade", "OPEN", "--text", "Cache key.", "--path", "src/**",
                                  "--option", "tenant", "--option", "tenant and user", "--lean", "tenant and user").returncode, 0)
        shown = self.added(self.edit("src/store.py"))
        self.assertIn("row 2 (OPEN), over src/store.py: Cache key. Lean: tenant and user.", shown)
        self.assertIn("row 1 (LOCKED), over src/store.py: Redis.\n", shown)
        self.assertIn("--option", shown)

    def test_an_active_phase_wants_a_plan_and_leaves_its_spec_alone(self) -> None:
        telltale(self.root, "start", "1", "p1")
        done = self.edit("src/store.py")
        self.assertEqual(self.decision(done), "deny")
        self.assertIn("has no plan yet", done.stdout)
        telltale(self.root, "log", "plan", "store.py")
        self.assertNotEqual(self.decision(self.edit("src/store.py")), "deny")
        done = self.edit(str(self.folder / "design.md"))
        self.assertEqual(self.decision(done), "deny")
        self.assertIn("never edits its spec", done.stdout)

    def bash(self, writes: dict[str, str], **extra: object) -> subprocess.CompletedProcess[str]:
        event = {"session_id": "s1", "tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "cat > f <<EOF"}, **extra}
        hook(self.root, "pre-bash", event)
        for rel, text in writes.items():
            (self.root / rel).write_text(text)
        return hook(self.root, "post-bash", event)

    def test_a_file_written_from_the_shell_gets_what_an_edit_gets(self) -> None:
        self.assertIn("Spec 0001 row 1 (LOCKED), over src/store.py: Redis.", self.added(self.bash({"src/store.py": "b\n"})))
        self.assertEqual(self.added(self.bash({"src/store.py": "c\n"})), "")
        self.assertEqual(self.bash({"README.md": "x\n"}).stdout, "")
        self.bash({"src/other.py": "x\n"}, tool_use_id="t2", hook_event_name="PostToolUseFailure")
        self.assertEqual(list((self.root / ".git" / "telltale" / "bash").iterdir()), [])
        telltale(self.root, "start", "1", "p1")
        done = self.bash({"src/new.py": "x\n"})
        self.assertEqual(json.loads(done.stdout)["decision"], "block")
        self.assertIn("changed src/new.py while phase 1", done.stdout)

    def test_a_subagent_gets_the_rows_and_answers_for_its_own_files(self) -> None:
        self.assertEqual(hook(self.root, "subagent-start", {"agent_id": "a1", "agent_type": "Explore"}).stdout, "")
        telltale(self.root, "start", "1", "p1")
        telltale(self.root, "log", "plan", "split by file")
        ctx = self.added(hook(self.root, "subagent-start", {"agent_id": "a1", "agent_type": "general-purpose"}))
        self.assertIn("1 LOCKED: Redis. [governs src/**]", ctx)
        self.assertIn("--by a1", ctx)
        (self.root / "src" / "store.py").write_text("b\n")
        self.edit("src/store.py", "post-edit", agent_id="a1")
        (self.root / "README.md").write_text("docs\n")
        self.edit("README.md", "post-edit", agent_id="a2")
        other = hook(self.root, "subagent-stop", {"session_id": "s1", "agent_id": "a2", "stop_hook_active": False})
        self.assertEqual(other.stdout, "")
        mine = hook(self.root, "subagent-stop", {"session_id": "s1", "agent_id": "a1", "stop_hook_active": False})
        self.assertEqual(json.loads(mine.stdout)["decision"], "block")
        self.assertIn("LOCKED row 1 governs src/store.py", mine.stdout)
        self.edit("src/store.py", "post-edit", agent_id="a2")
        self.assertIn("edited by more than one agent: src/store.py (a1, a2)", telltale(self.root, "status").stdout)

    def test_hand_edits_to_the_yaml_are_refused_and_the_prose_is_not(self) -> None:
        for name in ("decisions.yaml", "phases/p1.yaml"):
            done = hook(self.root, "pre-edit", {"tool_name": "Edit", "tool_input": {"file_path": str(self.folder / name)}})
            self.assertEqual(self.decision(done), "deny", name)
            self.assertIn("telltale", json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"])
        rel = str((self.folder / "design.md").relative_to(self.root))
        self.assertIsNone(self.decision(hook(self.root, "pre-edit", {"tool_name": "Write", "tool_input": {"file_path": rel}})))

    def test_the_markdown_logs_a_migration_kept_are_frozen(self) -> None:
        for rel in (".telltale/logs/issue-704.md", ".telltale/logs/new-task.md", f"{self.folder.relative_to(self.root)}/logs/rfc-0001-notes.md"):
            done = hook(self.root, "pre-edit", {"tool_name": "Write", "tool_input": {"file_path": rel}})
            self.assertEqual(self.decision(done), "deny", rel)
            self.assertIn("telltale start NNNN pN", json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"])

    def test_the_owner_switch_is_refused_from_a_session(self) -> None:
        done = hook(self.root, "pre-bash", {"tool_name": "Bash", "tool_input": {"command": "telltale row grade 1 1 OPEN --why w --owner"}})
        self.assertEqual(self.decision(done), "deny")
        done = hook(self.root, "pre-bash", {"tool_name": "Bash", "tool_input": {"command": "telltale row grade 1 2 OPEN --why 'no --owner here'"}})
        self.assertEqual(self.decision(done), "deny")  # the switch anywhere in a telltale call is refused, quoted or not
        self.assertIsNone(self.decision(hook(self.root, "pre-bash", {"tool_name": "Bash", "tool_input": {"command": "ls --owner"}})))

    def test_the_owner_switch_goes_to_the_prompt_only_where_a_person_answers_it(self) -> None:
        command = {"command": "telltale row amend 1 1 --text t --why w --owner"}
        for mode, decision in (("default", "ask"), ("acceptEdits", "ask"), ("auto", "ask"), ("bypassPermissions", "deny"),
                               ("dontAsk", "deny"), ("", "deny")):
            with self.subTest(mode=mode):
                done = hook(self.root, "pre-bash", {"tool_name": "Bash", "tool_input": command, "permission_mode": mode})
                self.assertEqual(self.decision(done), decision)

    def test_post_edit_returns_a_design_problem_with_exit_2(self) -> None:
        design = self.folder / "design.md"
        design.write_text(design.read_text().replace("# Spec 0001", "# Spec 0009"))
        done = hook(self.root, "post-edit", {"tool_name": "Edit", "tool_input": {"file_path": str(design)}})
        self.assertEqual(done.returncode, 2)
        self.assertIn("the title says spec 0009", done.stderr)

    def test_stop_blocks_once_on_silence_then_lets_the_session_go(self) -> None:
        (self.root / "src" / "store.py").write_text("b\n")
        done = hook(self.root, "stop", {"stop_hook_active": False})
        self.assertEqual(json.loads(done.stdout)["decision"], "block")
        self.assertIn("LOCKED row 1 governs src/store.py", done.stdout)
        self.assertEqual(hook(self.root, "stop", {"stop_hook_active": True}).stdout, "")
        telltale(self.root, "log", "add", "1", "p1", "--decision", "1", "--kind", "resolved", "--claim", "still Redis", "--evidence", "src/store.py:1")
        self.assertEqual(hook(self.root, "stop", {"stop_hook_active": False}).stdout, "")

    def test_session_start_speaks_only_where_specs_exist(self) -> None:
        self.assertIn("telltale log", hook(self.root, "session-start", {}).stdout)
        with tempfile.TemporaryDirectory() as empty:
            git_repo(Path(empty))
            self.assertEqual(hook(Path(empty), "session-start", {}).stdout, "")

    def test_a_malformed_event_fails_open(self) -> None:
        done = subprocess.run([sys.executable, str(HOOK), "stop"], check=False, input="not json", capture_output=True, text=True, cwd=self.root)
        self.assertEqual((done.returncode, done.stdout), (0, ""))
        self.assertIn("hook skipped", done.stderr)

    # dsh's Claude Code hooks bridge: its own tool names and patch format, no PreToolUse context, stop_hook_active always false.

    def dsh(self, mode: str, tool: str, tool_input: dict[str, object], **extra: object) -> subprocess.CompletedProcess[str]:
        return hook(self.root, mode, {"session_id": "d1", "tool_name": tool, "tool_input": tool_input, **extra}, "dsh")

    def test_dsh_shows_the_rows_after_the_first_edit_not_before(self) -> None:
        self.assertEqual(self.dsh("pre-edit", "edit", {"file_path": "src/store.py"}).stdout, "", "the bridge drops it")
        shown = self.added(self.dsh("post-edit", "edit", {"file_path": "src/store.py"}))
        self.assertIn("Spec 0001 row 1 (LOCKED), over src/store.py: Redis.", shown)
        self.assertEqual(self.dsh("post-edit", "write", {"file_path": "src/store.py"}).stdout, "")

    def test_dsh_patches_answer_for_every_file_they_name(self) -> None:
        rows = next(self.folder.glob("decisions.yaml")).relative_to(self.root).as_posix()
        patch = f"*** Begin Patch\n*** Update File: src/store.py\n@@\n-a\n+b\n*** Update File: {rows}\n@@\n-x\n+y\n*** End Patch"
        done = self.dsh("pre-edit", "apply_patch", {"input": patch})
        self.assertEqual(self.decision(done), "deny")
        self.assertIn("decisions.yaml is written only by the telltale command", done.stdout)
        moved = "*** Begin Patch\n*** Update File: README.md\n*** Move to: src/readme.py\n@@\n-x\n+y\n*** End Patch"
        self.assertEqual(self.dsh("pre-edit", "apply_patch", {"input": moved}).stdout, "")
        self.assertIn("over src/readme.py", self.added(self.dsh("post-edit", "apply_patch", {"input": moved})))

    def test_dsh_str_replace_editor_is_an_edit_except_when_it_views(self) -> None:
        rows = str(self.folder / "decisions.yaml")
        self.assertEqual(self.decision(self.dsh("pre-edit", "str_replace_editor", {"command": "str_replace", "path": rows})), "deny")
        self.assertEqual(self.dsh("pre-edit", "str_replace_editor", {"command": "view", "path": rows}).stdout, "")

    def test_dsh_stop_blocks_once_without_stop_hook_active(self) -> None:
        (self.root / "src" / "store.py").write_text("b\n")
        stop = {"session_id": "d1", "stop_hook_active": False}
        self.assertEqual(json.loads(hook(self.root, "stop", stop, "dsh").stdout)["decision"], "block")
        self.assertEqual(hook(self.root, "stop", stop, "dsh").stdout, "", "the stop right after a block passes")
        self.assertIn("block", hook(self.root, "stop", stop, "dsh").stdout, "the next one is checked again")
        self.assertIn("block", hook(self.root, "stop", {**stop, "session_id": "d2"}, "dsh").stdout, "a mark is per session")

    def test_dsh_names_a_subagent_by_its_session(self) -> None:
        telltale(self.root, "start", "1", "p1")
        shown = self.added(hook(self.root, "subagent-start", {"session_id": "child-9f3a2b7c11"}, "dsh"))
        self.assertIn("--by sub-child-9f", shown)


if __name__ == "__main__":
    unittest.main()
