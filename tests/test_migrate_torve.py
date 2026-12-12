"""telltale migrate --from torve on a small repository holding torve's YAML specs."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

from support import commit_all, git_repo, telltale
from telltale import yamlish

DOCUMENT = """# yaml-language-server: $schema=../../schemas/document.json
id: S-0003
title: >-
  Sessions live in Redis
kind: design
change:
  type: feat
  scope: store
status: accepted
implementation: partial
depends_on: [S-0001]
informed_by: []
supersedes: []
superseded_by: null
summary: |-
  Sessions move to Redis, as D-1 says; S-0001/D-4 stays.
motivation: The database is the write path we protect first.
current_state: ''
goals: '- Sessions survive a restart.'
non_goals: ''
design:
  - key: store
    md: The store keeps one key per session.
sections:
  - key: provenance
    md: Backfilled from an RFC.
alternatives:
  - option: Keep sessions in Postgres.
    rejected_because: it is the write path.
questions:
  - id: Q-1
    text: Who flushes Redis?
    status: settled
    settled_by: D-2
"""

DECISIONS = """decisions:
  - id: D-1
    grade: LOCKED
    text: Sessions live in Redis.
    paths: [src/store/**]
    consequence: a Redis outage logs everyone out
    rationale: the database is the write path
    cites: [S-0001/D-4]
    check: pytest tests/test_store.py
    fingerprint: abc/def
  - id: D-2
    grade: ASSUMED
    text: The TTL is 30 minutes.
    superseded_by: D-4
  - id: D-4
    grade: OPEN
    text: The TTL is set per tenant.
invariants:
  - id: I-1
    statement: A session is never written to the database.
    paths: [src/**]
    check: pytest tests/test_no_db.py
retired: [D-3]
"""

PHASING = """phasing:
  - phase: 1
    title: the store
    intent: Add the Redis store; settles D-1.
    scope: [src/store/**]
    acceptance: [pytest tests/test_store.py]
  - phase: 2
    title: the TTL
    intent: Per-tenant TTL.
    scope: [src/ttl/**]
    acceptance: [pytest tests/test_ttl.py]
    depends_on: [1]
"""

ARCHIVED = """id: S-0002
title: Sessions in memcached
kind: design
status: superseded
implementation: complete
superseded_by: S-0003
summary: Sessions in memcached.
"""


@unittest.skipUnless(importlib.util.find_spec("yaml"), "reading torve's YAML needs PyYAML")
class MigrateTorve(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git_repo(self.root)
        spec = self.root / ".torve" / "specs" / "S-0003"
        spec.mkdir(parents=True)
        (spec / "document.yaml").write_text(DOCUMENT)
        (spec / "decisions.yaml").write_text(DECISIONS)
        (spec / "phasing.yaml").write_text(PHASING)
        (spec / "amendments.yaml").write_text("amendments: []\n")
        (spec / "execution").mkdir()
        (spec / "execution" / "t-1.yaml").write_text("entries: []\n")
        archived = self.root / ".torve" / "archive" / "S-0002"
        archived.mkdir(parents=True)
        (archived / "document.yaml").write_text(ARCHIVED)
        (self.root / ".torve" / "config.yaml").write_text("x: 1\n")
        (self.root / "src").mkdir()
        (self.root / "src" / "store.py").write_text("# S-0003/D-1: sessions live in Redis\n")
        commit_all(self.root, "torve")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_ok(self, *args: str) -> str:
        done = telltale(self.root, "migrate", "--from", "torve", *args)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def test_dry_run_writes_nothing(self) -> None:
        out = self.run_ok("--dry-run")
        self.assertIn("would migrate: 2 torve specs (1 from the archive), 3 rows (1 LOCKED), 2 phases", out)
        self.assertFalse((self.root / ".telltale").exists())
        self.assertTrue((self.root / ".torve" / "specs" / "S-0003").is_dir())

    def test_rows_keep_their_numbers_and_the_design_keeps_every_part(self) -> None:
        out = self.run_ok()
        self.assertIn("telltale check after the move: 0 problem(s)", out)
        self.assertIn("left in .torve/, torve's own: config.yaml", out)
        self.assertIn("1 file(s) still cite torve's ids, such as src/store.py", out)
        self.assertFalse((self.root / ".torve" / "specs").exists())
        folder = self.root / ".telltale" / "specs" / "0003-sessions-live-in-redis"
        rows = yamlish.load((folder / "decisions.yaml").read_text())["decisions"]
        self.assertEqual([(r["id"], r["grade"]) for r in rows], [(1, "LOCKED"), (2, "ASSUMED"), (4, "OPEN")])
        self.assertEqual(rows[0]["text"], "Sessions live in Redis.\n\nConsequence: a Redis outage logs everyone out.\n\n"
                                          "Checked by `pytest tests/test_store.py`.")
        self.assertEqual(rows[0]["paths"], ["src/store/**"])
        self.assertTrue(rows[1]["text"].endswith("Superseded by row 4."))
        design = (folder / "design.md").read_text()
        for part in ("# Spec 0003 — Sessions live in Redis", "- **Status:** 🚧 In progress", "depends on Spec 0001",
                     "Sessions move to Redis, as row 1 says; Spec 0001 row 4 stays.", "### 4.1 Store", "## 5. Provenance",
                     "- Keep sessions in Postgres. Rejected because it is the write path.",
                     "- **Q-1.** Who flushes Redis? (settled by row 2)",
                     "- **I-1.** A session is never written to the database. Governs `src/**`. Checked by `pytest tests/test_no_db.py`.",
                     "- **Row 1.** the database is the write path. Cites Spec 0001 row 4.", "torve retired row 3",
                     "- **P2 — the TTL.** Per-tenant TTL. Scope: `src/ttl/**`. Acceptance: `pytest tests/test_ttl.py`. Waits on P1.",
                     "Moved from torve's `S-0003`", "amendments and execution landings stay in git"):
            with self.subTest(part=part):
                self.assertIn(part, design)
        archived = (self.root / ".telltale" / "specs" / "0002-sessions-in-memcached" / "design.md").read_text()
        self.assertIn("- **Status:** ⛔ Superseded by Spec 0003", archived)
        self.assertIn("1 LOCKED", telltale(self.root, "audit").stdout)

    def test_a_number_telltale_already_holds_is_refused(self) -> None:
        self.assertEqual(telltale(self.root, "new", "One").returncode, 0)
        self.assertEqual(telltale(self.root, "new", "Two").returncode, 0)
        done = telltale(self.root, "migrate", "--from", "torve")
        self.assertEqual(done.returncode, 1)
        self.assertIn("already holds S-0002", done.stdout)
        self.assertTrue((self.root / ".torve" / "specs" / "S-0003").is_dir())


if __name__ == "__main__":
    unittest.main()
