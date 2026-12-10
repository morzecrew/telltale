"""The telltale command: what it writes, what it refuses, and what check finds."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import BIN, commit_all, git, git_repo, telltale
from telltale import yamlish


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git_repo(self.root)
        (self.root / "src").mkdir()
        (self.root / "src" / "store.py").write_text("a\nb\nc\n")
        (self.root / "README.md").write_text("x\n")
        self.ok("new", "Sessions in Redis")
        self.ok("row", "add", "1", "--grade", "LOCKED", "--text", "Sessions live in Redis.", "--path", "src/**")
        self.ok("row", "add", "1", "--grade", "ASSUMED", "--text", "The TTL is 30 minutes.")
        self.folder = next((self.root / ".telltale" / "specs").iterdir())

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def ok(self, *args: str) -> str:
        done = telltale(self.root, *args)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def refused(self, *args: str) -> str:
        done = telltale(self.root, *args)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        return done.stderr

    def log(self) -> list[dict[str, object]]:
        return yamlish.load((self.folder / "phases" / "p1.yaml").read_text())["entries"]


class Writing(Repo):
    def test_new_numbers_and_points_the_prose_at_the_rows(self) -> None:
        design = (self.folder / "design.md").read_text()
        self.assertTrue(design.startswith("# Spec 0001 — Sessions in Redis"))
        self.assertIn("decisions.yaml", design)
        self.ok("new", "Second")
        self.assertTrue((self.root / ".telltale" / "specs" / "0002-second" / "design.md").exists())

    def test_an_entry_gets_the_rows_grade_the_instant_and_the_action_the_grade_allows(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", "the client sets 60", "--evidence", "src/store.py:2")
        e = self.log()[0]
        self.assertEqual((e["n"], e["grade"], e["action"], e["decision"]), (1, "ASSUMED", "departed", 2))
        self.assertRegex(str(e["at"]), r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_a_locked_contradiction_halts_and_says_stop(self) -> None:
        out = self.ok("log", "add", "1", "p1", "--decision", "1", "--class", "spec-gap", "--claim", "no Redis", "--evidence", "src/store.py")
        self.assertIn("STOP", out)
        self.assertEqual(self.log()[0]["action"], "halted")

    def test_appending_never_changes_the_bytes_already_there(self) -> None:
        self.ok("log", "note", "1", "p1", "plan: three files")
        before = (self.folder / "phases" / "p1.yaml").read_text()
        self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", "c", "--evidence", "README.md")
        self.assertTrue((self.folder / "phases" / "p1.yaml").read_text().startswith(before))
        self.assertEqual([e["n"] for e in self.log()], [1, 2])

    def test_refusals(self) -> None:
        cases = {
            "--evidence: src/store.py has 3 lines": ["--decision", "2", "--class", "discovery", "--claim", "c", "--evidence", "src/store.py:9"],
            "does not exist": ["--decision", "2", "--class", "discovery", "--claim", "c", "--evidence", "nope.py"],
            "owes a row": ["--decision", "unlisted", "--class", "spec-gap", "--claim", "c", "--evidence", "README.md"],
            "no row 9": ["--decision", "9", "--class", "spec-gap", "--claim", "c", "--evidence", "README.md"],
            "takes no --class": ["--decision", "1", "--kind", "resolved", "--class", "drift", "--claim", "c", "--evidence", "README.md"],
            "--class is one of": ["--decision", "2", "--claim", "c", "--evidence", "README.md"],
            "allows departed, not halted": ["--decision", "2", "--class", "discovery", "--action", "halted", "--claim", "c", "--evidence", "README.md"],
        }
        for message, args in cases.items():
            with self.subTest(message=message):
                self.assertIn(message, self.refused("log", "add", "1", "p1", *args))
        self.assertFalse((self.folder / "phases" / "p1.yaml").exists())

    def test_a_backticked_command_is_evidence(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", "c", "--evidence", "`pytest -q` — 3 failed")

    def test_a_close_out_is_decided_and_carries_no_class(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "1", "--kind", "resolved", "--claim", "kept Redis", "--evidence", "src/store.py:1-3")
        e = self.log()[0]
        self.assertEqual((e["action"], e.get("class")), ("decided", None))


class Rows(Repo):
    def test_a_row_answers_the_proposal_it_names_and_pending_empties(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "unlisted", "--class", "spec-gap", "--claim", "c", "--evidence", "README.md", "--proposal", "Keys are prefixed by tenant.")
        done = telltale(self.root, "pending", "1", "--check")
        self.assertEqual(done.returncode, 2)
        self.assertIn("p1#1", done.stdout)
        self.ok("row", "add", "1", "--grade", "ASSUMED", "--text", "Keys are prefixed by tenant.", "--from", "p1#1")
        self.assertIn("0 of 1", self.ok("pending", "1", "--check"))
        self.assertIn("already answered by row 3", self.refused("row", "decline", "1", "--from", "p1#1", "--why", "w"))

    def test_a_decline_answers_too(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", "c", "--evidence", "README.md", "--proposal", "TTL 60.")
        self.ok("row", "decline", "1", "--from", "p1#1", "--why", "30 is the product's promise")
        self.assertIn("0 of 1", self.ok("pending", "1"))

    def test_regrading_keeps_history_and_old_entries_keep_their_grade(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", "c", "--evidence", "README.md")
        self.ok("row", "grade", "1", "2", "OPEN", "--why", "the client decides")
        row = yamlish.load((self.folder / "decisions.yaml").read_text())["decisions"][1]
        self.assertEqual((row["grade"], row["history"][0]["was"]), ("OPEN", "ASSUMED"))
        self.assertIn("OK", self.ok("check"))

    def test_locked_rows_are_the_owners_once_past_draft(self) -> None:
        design = self.folder / "design.md"
        design.write_text(design.read_text().replace("📝 Draft", "🚧 In progress"))
        self.assertIn("owner's act", self.refused("row", "amend", "1", "1", "--text", "Postgres", "--why", "w"))
        self.assertIn("owner's act", self.refused("row", "grade", "1", "2", "LOCKED", "--why", "w"))
        self.assertIn("owner's act", self.refused("row", "add", "1", "--grade", "LOCKED", "--text", "t"))
        self.ok("row", "amend", "1", "1", "--text", "Postgres", "--why", "ruled", "--owner")


class Checks(Repo):
    def problems(self, *args: str) -> list[str]:
        done = telltale(self.root, "check", *args)
        return [line for line in done.stdout.splitlines() if line.startswith("PROBLEM")]

    def test_a_clean_spec_passes(self) -> None:
        self.assertEqual(self.problems(), [])

    def test_a_decision_table_in_the_prose_is_a_problem(self) -> None:
        design = self.folder / "design.md"
        design.write_text(design.read_text() + "\n| # | Grade | Decision |\n| --- | --- | --- |\n| 3 | `OPEN` | x |\n")
        self.assertTrue(any("decision table" in p for p in self.problems()))

    def test_an_edited_old_entry_and_a_removed_row_are_caught_against_the_base(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", "first", "--evidence", "README.md")
        commit_all(self.root, "base")
        base = git(self.root, "rev-parse", "HEAD").strip()
        log = self.folder / "phases" / "p1.yaml"
        log.write_text(log.read_text().replace("claim: first", "claim: rewritten"))
        rows = self.folder / "decisions.yaml"
        data = yamlish.load(rows.read_text())
        data["decisions"] = data["decisions"][:1]
        data["decisions"][0]["grade"] = "ASSUMED"
        rows.write_text(yamlish.dump(data))
        found = "\n".join(self.problems("--base", base))
        self.assertIn("only grows at its end", found)
        self.assertIn("row 2 is gone", found)
        self.assertIn("grade changed with no history", found)

    def test_silence_on_a_locked_rows_files_is_caught_and_a_close_out_clears_it(self) -> None:
        commit_all(self.root, "base")
        base = git(self.root, "rev-parse", "HEAD").strip()
        (self.root / "src" / "store.py").write_text("a\nb\nc\nd\n")
        self.assertTrue(any(re.search(r"LOCKED row 1 governs src/store.py", p) for p in self.problems("--base", base)))
        self.ok("log", "add", "1", "p1", "--decision", "1", "--kind", "resolved", "--claim", "stayed in Redis", "--evidence", "src/store.py:4")
        self.assertEqual(self.problems("--base", base), [])


class Reading(Repo):
    def test_show_list_and_render(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "drift", "--claim", "built 60", "--evidence", "README.md")
        self.assertIn("0001  📝 Draft", self.ok("list"))
        shown = self.ok("show", "1")
        self.assertIn("phase 1: 1 entries, drift 1", shown)
        self.assertIn("text: The TTL is 30 minutes.", self.ok("show", "1", "2"))
        rendered = self.ok("render", "1")
        self.assertIn("| 1 | `LOCKED` | Sessions live in Redis. Governs: `src/**`. |", rendered)
        self.assertIn("## Phase 1 log", rendered)
        self.assertIn("Drift count: 1.", rendered)


class Phases(Repo):
    def test_start_status_done_and_the_short_forms(self) -> None:
        self.assertIn("no active phase", self.ok("status"))
        out = self.ok("start", "1", "p1")
        self.assertIn("active: phase 1 of spec 0001", out)
        self.assertIn("[src/**]", out)
        self.ok("log", "plan", "store.py only; row 1 governs it")
        self.ok("log", "add", "--decision", "2", "--class", "discovery", "--claim", "c", "--evidence", "README.md", "--by", "agent-7")
        self.ok("log", "note", "a note", "--by", "agent-7")
        entries = self.log()
        self.assertEqual([("plan" in e, e.get("by")) for e in entries], [(True, None), (False, "agent-7"), (False, "agent-7")])
        self.assertIn("plan logged", self.ok("status"))
        self.assertIn("done: phase 1 of spec 0001, 3 entries", self.ok("done"))
        self.assertIn("no active phase", self.ok("status"))
        self.assertIn("name the spec and phase", self.refused("log", "note", "x"))
        self.assertIn("**1. Plan**: store.py only", self.ok("render", "1"))

    def test_a_phase_never_edits_its_spec(self) -> None:
        self.ok("start", "1", "p1")
        for args in (("row", "add", "1", "--grade", "ASSUMED", "--text", "t"), ("row", "grade", "1", "2", "OPEN", "--why", "w"),
                     ("row", "amend", "1", "2", "--text", "t", "--why", "w")):
            self.assertIn("a phase never edits its spec", self.refused(*args))
        self.ok("done")
        self.ok("row", "add", "1", "--grade", "ASSUMED", "--text", "t")

    def test_done_refuses_while_the_spec_fails_its_check(self) -> None:
        commit_all(self.root, "base")
        git(self.root, "update-ref", "refs/remotes/origin/HEAD", "HEAD")
        self.ok("start", "1", "p1")
        (self.root / "src" / "store.py").write_text("changed\n")
        done = telltale(self.root, "done")
        self.assertEqual(done.returncode, 2)
        self.assertIn("LOCKED row 1 governs src/store.py", done.stdout)
        self.assertIn("stays active", done.stdout)
        self.ok("log", "add", "--decision", "1", "--kind", "resolved", "--claim", "kept Redis", "--evidence", "src/store.py:1")
        self.assertIn("done:", self.ok("done"))

    def test_concurrent_writers_get_distinct_numbers(self) -> None:
        procs = [subprocess.Popen([sys.executable, str(BIN), "--root", str(self.root), "log", "note", "1", "p1", f"writer {i}", "--by", f"a{i}"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True) for i in range(16)]
        errors = [p.communicate()[1] for p in procs]
        self.assertEqual([p.returncode for p in procs], [0] * 16, errors)
        entries = self.log()
        self.assertEqual([e["n"] for e in entries], list(range(1, 17)))
        self.assertEqual(sorted(str(e["by"]) for e in entries), sorted(f"a{i}" for i in range(16)))


if __name__ == "__main__":
    unittest.main()
