"""The telltale command: what it writes, what it refuses, and what check finds."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import BIN, commit_all, git, git_repo, hook, telltale
from telltale import yamlish


class Version(unittest.TestCase):
    def test_the_version_is_the_plugin_manifests(self) -> None:
        manifest = json.loads((BIN.parent.parent / ".claude-plugin" / "plugin.json").read_text())
        done = subprocess.run([sys.executable, str(BIN), "--version"], capture_output=True, text=True, check=False)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, f"telltale {manifest['version']}"))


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

    def test_a_refused_entry_names_every_problem_and_how_to_fix_the_evidence(self) -> None:
        out = self.refused("log", "add", "1", "p1", "--decision", "unlisted", "--claim", " ", "--evidence", "grep -n x store.py")
        for part in ("nothing was logged", "--class is one of", "owes a row", "--claim", "a command goes in backticks"):
            self.assertIn(part, out)
        (self.root.parent / "elsewhere.py").write_text("x\n")
        self.addCleanup((self.root.parent / "elsewhere.py").unlink)
        self.assertIn("outside this repository", self.refused("log", "add", "1", "p1", "--decision", "2", "--class", "discovery",
                                                              "--claim", "c", "--evidence", "../elsewhere.py:1"))
        git(self.root, "add", "src/store.py")
        self.assertIn("did you mean src/store.py?", self.refused("log", "add", "1", "p1", "--decision", "2", "--class", "discovery",
                                                                  "--claim", "c", "--evidence", "store.py:1"))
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

    def test_a_row_can_be_taken_as_proposed(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "unlisted", "--class", "spec-gap", "--claim", "c", "--evidence", "README.md",
                "--proposal", "ASSUMED: Keys are prefixed by tenant.")
        self.ok("log", "add", "1", "p1", "--decision", "unlisted", "--class", "spec-gap", "--claim", "c", "--evidence", "README.md",
                "--proposal", "Keys expire with the session.")
        self.assertIn("give --grade and --text", self.refused("row", "add", "1", "--from", "p1#2"))
        self.assertIn("row 3 added", self.ok("row", "add", "1", "--from", "p1#1", "--path", "src/**"))
        self.assertIn("row 4 added", self.ok("row", "add", "1", "--from", "p1#2", "--grade", "OPEN"))
        rows = yamlish.load((self.folder / "decisions.yaml").read_text())["decisions"]
        self.assertEqual([(r["grade"], r["text"], r.get("from")) for r in rows[2:]],
                         [("ASSUMED", "Keys are prefixed by tenant.", "p1#1"), ("OPEN", "Keys expire with the session.", "p1#2")])
        self.assertIn("0 of 2", self.ok("pending", "1", "--check"))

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

    def test_a_logged_phase_ends_draft_whatever_the_status_line_says(self) -> None:
        self.ok("row", "add", "1", "--grade", "LOCKED", "--text", "Draft takes it.")
        self.ok("start", "1", "p1")
        self.ok("log", "plan", "store.py")
        self.assertIn("status: .telltale/specs/0001-sessions-in-redis/design.md still says 📝 Draft; set it to 🚧 In progress",
                      self.ok("done"))
        self.assertIn("a logged phase", self.refused("row", "add", "1", "--grade", "LOCKED", "--text", "t"))
        self.ok("row", "add", "1", "--grade", "LOCKED", "--text", "t", "--owner")
        design = self.folder / "design.md"
        design.write_text(design.read_text().replace("📝 Draft", "🚧 In progress"))
        self.ok("start", "1", "p2")
        self.ok("log", "plan", "store.py")
        self.assertNotIn("status:", self.ok("done"))


class Checks(Repo):
    def problems(self, *args: str) -> list[str]:
        done = telltale(self.root, "check", *args)
        return [line for line in done.stdout.splitlines() if line.startswith("PROBLEM")]

    def test_a_clean_spec_passes(self) -> None:
        self.assertEqual(self.problems(), [])

    def test_each_written_file_says_what_writes_it(self) -> None:
        rows = (self.folder / "decisions.yaml").read_text()
        self.assertTrue(rows.startswith("# telltale: the graded decision rows of spec 0001."), rows[:120])
        self.assertIn("never edit this file by hand", rows)
        self.assertIn("LOCKED: code that contradicts the row halts the builder", rows)
        for claim in ("first", "second"):
            self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", claim, "--evidence", "README.md")
        log = (self.folder / "phases" / "p1.yaml").read_text()
        self.assertTrue(log.startswith("# telltale: the log of phase 1 of spec 0001"), log[:120])
        self.assertEqual(log.count("# telltale:"), 1, "appending keeps one header")
        self.assertEqual([e["claim"] for e in yamlish.load(log)["entries"]], ["first", "second"])
        self.assertEqual(self.problems(), [])

    def test_a_log_written_before_headers_keeps_its_bytes(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", "first", "--evidence", "README.md")
        log = self.folder / "phases" / "p1.yaml"
        old = log.read_text().split("\n", 3)[3]
        log.write_text(old)
        self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", "second", "--evidence", "README.md")
        self.assertTrue(log.read_text().startswith(old))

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
        hint = [line for line in telltale(self.root, "check", "--base", base).stdout.splitlines() if line.startswith("HINT")]
        self.assertEqual(len(hint), 1)
        self.assertIn("decisions.yaml", hint[0])
        self.assertIn("p1.yaml", hint[0])
        self.assertIn("git checkout -- FILE", hint[0])

    def test_silence_on_a_locked_rows_files_is_caught_and_a_close_out_clears_it(self) -> None:
        commit_all(self.root, "base")
        base = git(self.root, "rev-parse", "HEAD").strip()
        (self.root / "src" / "store.py").write_text("a\nb\nc\nd\n")
        self.assertTrue(any(re.search(r"LOCKED row 1 governs src/store.py", p) for p in self.problems("--base", base)))
        self.assertNotIn("HINT", telltale(self.root, "check", "--base", base).stdout, "silence names its own fix")
        self.ok("log", "add", "1", "p1", "--decision", "1", "--kind", "resolved", "--claim", "stayed in Redis", "--evidence", "src/store.py:4")
        self.assertEqual(self.problems("--base", base), [])

    def test_a_fix_outside_any_phase_answers_silence_in_p0(self) -> None:
        commit_all(self.root, "base")
        base = git(self.root, "rev-parse", "HEAD").strip()
        (self.root / "src" / "store.py").write_text("a\nb\nc\nd\n")
        self.assertIn("outside any phase, in p0", "\n".join(self.problems("--base", base)))
        self.ok("log", "note", "1", "p0", "Fix #12: the store kept a closed connection.")
        self.ok("log", "add", "1", "p0", "--decision", "1", "--kind", "resolved", "--claim", "still Redis", "--evidence", "src/store.py:4")
        self.assertEqual(self.problems("--base", base), [])


class Audit(Repo):
    def test_the_list_names_the_specs_with_locked_rows_and_the_brief_names_the_rows(self) -> None:
        self.assertIn("0001    1 LOCKED  never audited", self.ok("audit"))
        brief = self.ok("audit", "1")
        self.assertIn("For every row graded LOCKED (rows 1)", brief)
        self.assertIn("telltale log add 1 p0 --decision ROW", brief)

    def test_a_contradiction_waits_in_pending_until_the_owner_amends_the_row(self) -> None:
        out = self.ok("log", "add", "1", "p0", "--decision", "1", "--class", "drift", "--claim", "sessions are in Postgres",
                      "--evidence", "src/store.py:2", "--proposal", "Sessions live in Postgres.")
        self.assertIn("logged p0#1", out)
        self.assertNotIn("STOP", out)
        self.assertIn("the owner decides", out)
        self.assertIn("log of spec 0001 outside any phase", (self.folder / "phases" / "p0.yaml").read_text())
        self.assertIn("p0#1", self.ok("pending", "1"))
        self.assertIn("for the owner: p0#1", self.ok("audit", "1", "--done", "1 LOCKED row: 1 contradicts (p0#1)"))
        self.assertIn("audited 2", self.ok("audit"))
        self.ok("row", "amend", "1", "1", "--text", "Sessions live in Postgres.", "--from", "p0#1", "--why", "the code is right", "--owner")
        self.assertIn("0 of 1 proposal(s) not answered", self.ok("pending", "1"))
        self.assertIn("already answered by an amendment of row 1",
                      self.refused("row", "amend", "1", "1", "--text", "x", "--from", "p0#1", "--why", "w", "--owner"))
        rendered = self.ok("render", "1")
        self.assertIn("## Outside any phase (p0)", rendered)
        self.assertIn("answering p0#1", rendered)
        self.assertEqual(telltale(self.root, "check").returncode, 0)

    def test_p0_is_the_log_outside_any_phase_and_never_a_phase(self) -> None:
        self.assertIn("p0 is the log outside any phase", self.refused("start", "1", "p0"))
        self.assertIn("name the spec", self.refused("audit", "--done", "x"))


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


class Governs(Repo):
    def test_rows_names_the_contract_over_a_file_or_beneath_a_directory(self) -> None:
        (self.root / "docs").mkdir()
        (self.root / "docs" / "guide.md").write_text("g\n")
        self.ok("row", "add", "1", "--grade", "OPEN", "--text", "The guide's   order.", "--path", "docs/guide.md",
                "--option", "by task", "--option", "by module", "--lean", "by task")
        out = self.ok("rows", "src/store.py", "README.md", "docs")
        self.assertIn("src/store.py:\n  Spec 0001 row 1 (LOCKED): Sessions live in Redis. [src/**]\n", out)
        self.assertIn("README.md: no row governs it", out)
        self.assertIn("docs:\n  Spec 0001 row 3 (OPEN): The guide's order. Lean: by task. [docs/guide.md]", out)
        self.assertIn("src/store.py:", self.ok("rows", str(self.root / "src" / "store.py")))
        self.assertIn("is outside the repository", self.refused("rows", "/"))


class OtherRepos(Repo):
    """A phase whose code lives partly in another repository beside this one."""

    def setUp(self) -> None:
        super().setUp()
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        git_repo(Path(other.name))
        (Path(other.name) / "images").mkdir()
        (Path(other.name) / "images" / "x.go").write_text("a\nb\nc\n")
        commit_all(Path(other.name), "first")
        self.first = git(Path(other.name), "rev-parse", "--short", "HEAD").strip()
        (Path(other.name) / "images" / "x.go").write_text("a\nb\nc\nnew line\n")
        commit_all(Path(other.name), "second")
        self.second = git(Path(other.name), "rev-parse", "--short", "HEAD").strip()
        self.rel = os.path.relpath(other.name, self.root)

    def entry(self, evidence: str) -> list[str]:
        return ["log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", "c", "--evidence", evidence]

    def test_evidence_in_another_repository_is_pinned_to_a_commit(self) -> None:
        self.ok(*self.entry(f"{self.rel}@{self.first}:images/x.go:2-3"))
        self.ok(*self.entry(f"{self.rel}@{self.second}:images"))
        refusals = {
            "is not a commit": f"{self.rel}@main:images/x.go",
            f"has no nope.go at {self.first}": f"{self.rel}@{self.first}:nope.go",
            f"x.go at {self.first} has 3 lines; 4-4": f"{self.rel}@{self.first}:images/x.go:4",
            "a line needs a file": f"{self.rel}@{self.first}:images:1",
            "is not a git repository": f"{self.rel}/images@{self.first}:x.go",
        }
        for message, evidence in refusals.items():
            with self.subTest(message=message):
                self.assertIn(message, self.refused(*self.entry(evidence)))
        self.assertEqual(len(self.log()), 2)

    def test_review_reads_the_phases_change_in_another_repository_too(self) -> None:
        self.ok("start", "1", "p1")
        self.ok("log", "plan", "x.go in the other repository")
        brief = self.ok("review", "--also", f"{self.rel}@{self.second}", "--also", f"{self.rel}@{self.first}..{self.second}")
        self.assertIn(f"After it, the phase's change in {self.rel}@{self.second}", brief)
        packet = Path(re.search(r"The change itself: (\S+?),", brief).group(1)).read_text()  # type: ignore[union-attr]
        self.assertIn(f"+++ {self.rel}/images/x.go\n", packet)
        self.assertEqual(packet.count("+new line"), 2)
        self.assertIn("write REPO@COMMIT", self.refused("review", "--also", "nothing"))
        self.assertIn("has no commit or range", self.refused("review", "--also", f"{self.rel}@0000000"))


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

    def test_the_owner_answers_a_halt_while_the_phase_stays_active(self) -> None:
        design = self.folder / "design.md"
        design.write_text(design.read_text().replace("📝 Draft", "🚧 In progress"))
        self.ok("start", "1", "p1")
        self.ok("log", "plan", "store.py")
        halt = self.ok("log", "add", "--decision", "1", "--class", "spec-gap", "--claim", "no Redis here", "--evidence", "README.md",
                       "--proposal", "LOCKED: Sessions live in Postgres.", "--option", "Postgres: one less service", "--lean", "Postgres")
        self.assertIn("The phase stays active", halt)
        self.assertIn("a phase never edits its spec", self.refused("row", "amend", "1", "1", "--text", "t", "--why", "w"))
        self.assertIn("a phase never edits its spec", self.refused("row", "decline", "1", "--from", "p1#2", "--why", "w"))
        self.ok("row", "amend", "1", "1", "--text", "Sessions live in Postgres.", "--from", "p1#2", "--why", "no Redis", "--owner")
        self.assertIn("active: phase 1", self.ok("status"))
        self.assertNotIn("p1#2", self.ok("status"))
        done = self.ok("done")
        self.assertNotIn("halted:", done)
        self.assertNotIn("p1#2", done)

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

    def test_a_phase_that_changed_files_ends_only_after_a_review(self) -> None:
        commit_all(self.root, "base")
        self.ok("start", "1", "p1")
        self.ok("log", "plan", "store.py; row 1 governs it")
        (self.root / "src" / "store.py").write_text("a\nB\nc\n")
        commit_all(self.root, "wip: the review still sees what the phase committed")
        (self.root / "src" / "cache.py").write_text("new\n")
        hook(self.root, "post-edit", {"session_id": "s", "tool_input": {"file_path": str(self.root / "src" / "store.py")}})
        self.ok("log", "add", "--decision", "1", "--kind", "resolved", "--claim", "kept Redis", "--evidence", "src/store.py:1")
        done = telltale(self.root, "done")
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("changed 1 file(s) (src/store.py) and has no review", done.stdout)
        brief = self.ok("review")
        packet = Path(re.search(r"The change itself: (\S+?),", brief).group(1))  # type: ignore[union-attr]
        diff = packet.read_text()
        self.assertIn("+B", diff)
        self.assertIn("+++ b/src/cache.py\n@@ -0,0 +1,1 @@\n+new", diff)
        self.assertNotIn(".telltale", diff)
        self.assertIn("review p1#3", self.ok("review", "--done", "1 finding: logged as p1#2"))
        self.assertIn("done: phase 1 of spec 0001", self.ok("done"))
        self.assertIn("**3. Review**: 1 finding", self.ok("render", "1"))
        self.assertIn("OK", self.ok("check", "1"))

    def test_review_reads_a_change_that_is_not_utf8(self) -> None:
        # git diffs a file with no NUL byte as text, whatever its encoding; decoding it strictly ended the review.
        commit_all(self.root, "base")
        self.ok("start", "1", "p1")
        self.ok("log", "plan", "store.py; row 1 governs it")
        (self.root / "src" / "store.py").write_bytes(b"a\ncaf\xe9 \xff\nc\n")
        packet = Path(re.search(r"The change itself: (\S+?),", self.ok("review")).group(1))  # type: ignore[union-attr]
        self.assertIn("+caf\ufffd \ufffd\n", packet.read_text())

    def test_concurrent_writers_get_distinct_numbers(self) -> None:
        procs = [subprocess.Popen([sys.executable, str(BIN), "--root", str(self.root), "log", "note", "1", "p1", f"writer {i}", "--by", f"a{i}"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True) for i in range(16)]
        errors = [p.communicate()[1] for p in procs]
        self.assertEqual([p.returncode for p in procs], [0] * 16, errors)
        entries = self.log()
        self.assertEqual([e["n"] for e in entries], list(range(1, 17)))
        self.assertEqual(sorted(str(e["by"]) for e in entries), sorted(f"a{i}" for i in range(16)))


class Choices(Repo):
    def rows(self) -> list[dict[str, object]]:
        return yamlish.load((self.folder / "decisions.yaml").read_text())["decisions"]

    def test_an_open_row_carries_options_and_a_lean_until_grading_settles_it(self) -> None:
        self.ok("row", "add", "1", "--grade", "OPEN", "--text", "The cache key.", "--option", "tenant and user: no sharing",
                "--option", "tenant: shared across users", "--lean", "tenant and user")
        self.assertEqual((self.rows()[2]["options"], self.rows()[2]["lean"]), (["tenant and user: no sharing", "tenant: shared across users"], "tenant and user"))
        self.assertIn("belong to an OPEN row", self.refused("row", "add", "1", "--grade", "ASSUMED", "--text", "t", "--option", "a"))
        self.assertIn("a choice among options", self.refused("row", "add", "1", "--grade", "OPEN", "--text", "t", "--lean", "a"))
        self.assertIn("belong to an OPEN row", self.refused("row", "amend", "1", "2", "--option", "a", "--why", "w"))
        self.assertIn("The author leans to: tenant and user.", self.ok("render", "1"))
        self.assertIn("lean: tenant and user (over 2 option(s))", self.ok("start", "1", "p1"))
        self.ok("done")
        self.ok("row", "amend", "1", "3", "--lean", "tenant: shared across users", "--why", "the load test")
        self.assertEqual(self.rows()[2]["lean"], "tenant: shared across users")
        self.ok("row", "grade", "1", "3", "ASSUMED", "--why", "settled")
        row = self.rows()[2]
        self.assertNotIn("lean", row)
        self.assertNotIn("options", row)
        self.assertEqual([h["field"] for h in row["history"]], ["lean", "grade", "options", "lean"])  # type: ignore[index, union-attr]
        self.ok("check")

    def test_an_entry_names_what_it_passed_over_and_done_lists_it_for_the_owner(self) -> None:
        self.ok("start", "1", "p1")
        self.ok("log", "plan", "store.py")
        self.assertIn("a choice among options", self.refused("log", "add", "--decision", "2", "--class", "discovery", "--claim", "c",
                                                             "--evidence", "README.md", "--lean", "x"))
        self.assertIn("takes no --option", self.refused("log", "add", "--decision", "1", "--kind", "resolved", "--claim", "c",
                                                        "--evidence", "README.md", "--option", "x"))
        self.ok("log", "add", "--decision", "unlisted", "--class", "spec-gap", "--claim", "the spec names no cache size",
                "--evidence", "README.md", "--proposal", "ASSUMED: the cache holds 1000 keys", "--option", "unbounded: memory grows",
                "--option", "100 keys: too many misses", "--lean", "1000 keys")
        halt = self.ok("log", "add", "--decision", "1", "--class", "discovery", "--claim", "Redis is gone in prod",
                       "--evidence", "README.md", "--option", "keep Redis: a new cluster", "--option", "the database: one less service")
        self.assertIn("Options: keep Redis: a new cluster; the database: one less service.", halt)
        self.assertEqual(self.log()[1]["lean"], "1000 keys")
        status = self.ok("status")
        self.assertIn("chosen on the owner's behalf", status)
        self.assertIn("p1#2 row unlisted (UNLISTED, decided): the spec names no cache size "
                      "[over: unbounded: memory grows | 100 keys: too many misses; lean 1000 keys]", status)
        self.assertIn("p1#3 row 1 (LOCKED, halted)", status)
        self.ok("log", "add", "--decision", "2", "--class", "discovery", "--claim", "the client sets 60", "--evidence", "README.md")
        self.assertIn("p1#4 row 2 (ASSUMED, departed): the client sets 60\n", self.ok("status"))
        self.assertIn("p1#2 row unlisted", self.ok("done"))
        self.assertIn("- Options: unbounded: memory grows; 100 keys: too many misses\n- Lean: 1000 keys", self.ok("render", "1"))

    def test_pending_lists_a_choice_until_its_row_changes_either_way(self) -> None:
        self.ok("row", "add", "1", "--grade", "OPEN", "--text", "The cache key.", "--option", "a", "--option", "b", "--lean", "a")
        self.ok("log", "add", "1", "p1", "--decision", "3", "--class", "spec-gap", "--claim", "keyed by tenant",
                "--evidence", "README.md", "--option", "user: no sharing", "--lean", "user: no sharing")
        self.assertIn("p1#1 row 3 (OPEN, decided): keyed by tenant [over: user: no sharing; lean user: no sharing]",
                      self.ok("pending", "1"))
        self.assertIn("0001  Sessions in Redis: 1 choice(s) made on the owner's behalf", self.ok("pending"))
        self.ok("row", "grade", "1", "3", "ASSUMED", "--why", "keep the tenant key")
        self.assertNotIn("p1#1", self.ok("pending", "1"))
        self.assertNotIn("choice(s)", self.ok("pending"))

    def test_declining_a_choice_keeps_the_row_as_written(self) -> None:
        self.ok("log", "add", "1", "p1", "--decision", "2", "--class", "discovery", "--claim", "the client sets 60", "--evidence", "README.md")
        self.ok("log", "add", "1", "p1", "--decision", "1", "--kind", "resolved", "--claim", "still Redis", "--evidence", "README.md")
        self.assertIn("p1#1 row 2 (ASSUMED, departed)", self.ok("pending", "1"))
        self.assertIn("neither proposes a row nor chose anything", self.refused("row", "decline", "1", "--from", "p1#2", "--why", "w"))
        self.ok("row", "decline", "1", "--from", "p1#1", "--why", "30 minutes stands: the client follows the server")
        self.assertNotIn("p1#1", self.ok("pending", "1"))
        self.ok("check")


    def test_check_finds_a_lean_with_no_options_and_one_left_on_a_settled_row(self) -> None:
        self.ok("log", "note", "1", "p1", "start")
        log = self.folder / "phases" / "p1.yaml"
        log.write_text(log.read_text() + '- n: 2\n  decision: 2\n  grade: ASSUMED\n  class: discovery\n  at: "2026-01-01T00:00:00Z"\n'
                       "  attempt: 1\n  claim: c\n  evidence: README.md\n  action: departed\n  lean: x\n")
        rows = self.folder / "decisions.yaml"
        rows.write_text(rows.read_text().replace("  text: The TTL is 30 minutes.\n", "  text: The TTL is 30 minutes.\n  options:\n    - a\n"))
        out = telltale(self.root, "check").stdout
        self.assertIn("p1.yaml#2: a lean is one line, and leans among options", out)
        self.assertIn("row 2 is ASSUMED and still carries options or a lean", out)

    def test_a_lean_changed_by_hand_is_caught_against_the_base(self) -> None:
        self.ok("row", "add", "1", "--grade", "OPEN", "--text", "Cache key.", "--option", "a", "--option", "b", "--lean", "a")
        commit_all(self.root, "base")
        rows = self.folder / "decisions.yaml"
        rows.write_text(rows.read_text().replace("  lean: a\n", "  lean: b\n"))
        self.assertIn("row 3's lean changed with no history entry", telltale(self.root, "check", "--base", "HEAD").stdout)


class Behind(Repo):
    def test_every_spec_at_once_and_the_share_answered(self) -> None:
        self.ok("new", "Second")
        self.ok("log", "add", "2", "p1", "--decision", "unlisted", "--class", "spec-gap", "--claim", "c", "--evidence", "README.md",
                "--proposal", "ASSUMED: p")
        out = self.ok("pending")
        self.assertIn("0002  Second: 1 proposal(s)", out)
        self.assertIn("0 of 1 proposal(s) answered; 1 of 2 spec(s) wait for the owner", out)
        self.assertEqual(telltale(self.root, "pending", "--check").returncode, 2)
        self.ok("row", "decline", "2", "--from", "p1#1", "--why", "no")
        self.assertEqual(telltale(self.root, "pending", "--check").returncode, 0)

    def test_a_draft_status_behind_its_logs(self) -> None:
        self.assertNotIn("Status line", self.ok("pending", "1"))
        self.ok("log", "note", "1", "p1", "started")
        self.assertIn("behind: the Status line says 📝 Draft, yet phase 1 is logged", self.ok("pending", "1"))
        design = self.folder / "design.md"
        design.write_text(design.read_text().replace("📝 Draft", "🚧 In progress"))
        self.assertNotIn("behind:", self.ok("pending", "1"))

    def test_code_a_locked_row_governs_changed_outside_any_phase(self) -> None:
        commit_all(self.root, "the spec")
        (self.root / "src" / "store.py").write_text("changed\n")
        (self.root / "README.md").write_text("y\n")
        commit_all(self.root, "outside any phase")
        (self.root / "README.md").write_text("z\n")
        commit_all(self.root, "ungoverned")
        self.assertIn("behind: 1 commit(s) since the spec last changed touched files its LOCKED rows govern (telltale audit 1)",
                      self.ok("pending", "1"))
        self.ok("audit", "1", "--done", "1 LOCKED row: 1 holds")
        commit_all(self.root, "the audit")
        self.assertNotIn("behind:", self.ok("pending", "1"))


if __name__ == "__main__":
    unittest.main()
