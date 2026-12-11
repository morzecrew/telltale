"""telltale migrate on a small repository with Markdown RFCs and phase logs."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from support import git_repo, telltale
from telltale import migrate, yamlish

RFC = """# RFC 0001 — Sessions

- **Status:** 🚧 In progress — P1 built.
- **Related:** [the store](../src/store.py); [RFC 0002](0002-other.md).

---

## 1. Design

Sessions in Redis. See [the log](../logs/rfc-0001-p1.md).

## 2. Decisions

| # | Grade | Decision |
| --- | --- | --- |
| 1 | `LOCKED` | Sessions live in Redis. |
| 2 | `ASSUMED` | Keys are prefixed by tenant. Added by execution — see [logs/rfc-0001-p1.md](../logs/rfc-0001-p1.md) (decision unlisted, attempt 1, 2026-08-14T11:04:12Z). |

## 3. Phasing

- **P1 — the store.** Rows 1 and 2.
"""

LOG = """# rfc-0001-p1 · RFC 0001 P1

**Drift count: 0.**

```divergence
decision: unlisted
grade: UNLISTED
class: spec-gap
at: 2026-08-14T11:04:12Z
attempt: 1
claim: no row says where keys live
evidence: src/store.py:1
action: decided
proposal: ASSUMED — Keys are prefixed by tenant.
```

A closing note.
"""


class Migrate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git_repo(self.root)
        (self.root / "rfcs").mkdir()
        (self.root / "logs").mkdir()
        (self.root / "src").mkdir()
        (self.root / "src" / "store.py").write_text("# see rfcs/0001-sessions.md\n")
        (self.root / "rfcs" / "0001-sessions.md").write_text(RFC)
        (self.root / "rfcs" / "0002-other.md").write_text("# RFC 0002 — Other\n\n- **Status:** 📝 Draft\n\nNo table.\n")
        (self.root / "rfcs" / "INDEX.md").write_text("| [0001](0001-sessions.md) | Sessions |\n")
        (self.root / "logs" / "rfc-0001-p1.md").write_text(LOG)
        (self.root / "logs" / "T-0007.md").write_text("an old task log\n")
        (self.root / "README.md").write_text("Design: [RFC 1](rfcs/0001-sessions.md), all in [rfcs/](rfcs/).\n")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_moves_everything_and_keeps_every_word(self) -> None:
        done = telltale(self.root, "migrate")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("1 rows linked to the proposal they answer", done.stdout)
        self.assertIn("0 problem(s)", done.stdout)
        folder = self.root / ".telltale" / "specs" / "0001-sessions"
        rows = yamlish.load((folder / "decisions.yaml").read_text())["decisions"]
        self.assertEqual([(r["id"], r["grade"]) for r in rows], [(1, "LOCKED"), (2, "ASSUMED")])
        self.assertEqual(rows[1]["from"], "p1#2")
        design = (folder / "design.md").read_text()
        self.assertIn("The decision rows are in [decisions.yaml](decisions.yaml).", design)
        self.assertIn("[the store](../../../src/store.py)", design)
        self.assertIn("[RFC 0002](../0002-other/design.md)", design)
        self.assertIn("[the log](phases/p1.yaml)", design)
        log = yamlish.load((folder / "phases" / "p1.yaml").read_text())
        self.assertEqual([("note" in e, e.get("decision")) for e in log["entries"]], [(True, None), (False, "unlisted"), (True, None)])
        self.assertTrue((folder / "decisions.yaml").read_text().startswith("# telltale: the graded decision rows of spec 0001."))
        self.assertTrue((folder / "phases" / "p1.yaml").read_text().startswith("# telltale: the log of phase 1 of spec 0001"))
        self.assertEqual(log["migrated_from"], "logs/rfc-0001-p1.md")
        self.assertFalse((self.root / "rfcs").exists() or (self.root / "logs").exists())
        self.assertTrue((self.root / ".telltale" / "logs" / "T-0007.md").exists())
        self.assertIn("[0001](0001-sessions/design.md)", (self.root / ".telltale" / "specs" / "INDEX.md").read_text())
        self.assertEqual((self.root / "README.md").read_text(),
                         "Design: [RFC 1](.telltale/specs/0001-sessions/design.md), all in [rfcs/](.telltale/specs/).\n")
        self.assertEqual((self.root / "src" / "store.py").read_text(), "# see .telltale/specs/0001-sessions/design.md\n")
        self.assertIn("0 of 1", telltale(self.root, "pending", "1").stdout)

    def test_the_rendered_spec_holds_the_original_table_rows(self) -> None:
        telltale(self.root, "migrate")
        rendered = telltale(self.root, "render", "1").stdout
        self.assertIn("| 1 | `LOCKED` | Sessions live in Redis. |", rendered)
        self.assertIn("## 3. Phasing", rendered)

    def test_dry_run_writes_nothing_and_a_second_run_refuses(self) -> None:
        self.assertIn("would migrate", telltale(self.root, "migrate", "--dry-run").stdout)
        self.assertFalse((self.root / ".telltale").exists())
        telltale(self.root, "migrate")
        (self.root / "rfcs").mkdir()
        (self.root / "rfcs" / "0001-again.md").write_text(RFC)
        done = telltale(self.root, "migrate")
        self.assertEqual(done.returncode, 1)

    def test_a_row_column_holds_the_rows_text(self) -> None:
        rows = migrate.rows_of(migrate.parse_md(RFC.replace("| # | Grade | Decision |", "| # | Grade | Row |")))
        self.assertEqual(rows[0]["text"], "Sessions live in Redis.")
        self.assertNotIn("row", rows[0])

    def test_the_markdown_parser_round_trips(self) -> None:
        doc = migrate.parse_md(RFC)
        self.assertEqual(migrate.render_md(doc), RFC)


if __name__ == "__main__":
    unittest.main()
