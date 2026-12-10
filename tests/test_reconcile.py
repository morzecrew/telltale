"""Tests for rfc-writer/scripts/reconcile.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from support import run_script

ENTRY = """```divergence
decision: {decision}
grade: ASSUMED
class: discovery
at: {at}
attempt: {attempt}
claim: c
evidence: src/a.py:1
action: departed
proposal: {proposal}
```
"""


def entry(decision="D-3", at="2026-08-14T11:04:12Z", attempt="1", proposal="ASSUMED — sessions in Postgres"):
    return ENTRY.format(decision=decision, at=at, attempt=attempt, proposal=proposal)


class Reconcile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "rfcs").mkdir()
        (self.root / "logs").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = self.root / rel
        path.write_text(text, encoding="utf-8")
        return path

    def rfc(self, body=""):
        self.write("rfcs/0014-session-store.md", f"# RFC 0014: Session store\n\n{body}\n")

    def run_it(self, *args):
        return run_script("rfc-writer", "reconcile.py", *args, "--root", str(self.root))

    def test_lists_a_proposal_the_rfc_never_cites(self):
        self.rfc()
        self.write("logs/rfc-0014-p2.md", "# rfc-0014-p2\n\n" + entry())
        proc = self.run_it("14")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("1 of 1 proposal(s) not answered", proc.stdout)
        self.assertIn("logs/rfc-0014-p2.md:3  D-3", proc.stdout)

    def test_a_row_citing_file_decision_and_instant_answers_it(self):
        self.rfc("| 4 | `ASSUMED` | Postgres. see logs/rfc-0014-p2.md (D-3, attempt 1, 2026-08-14T11:04:12Z) |")
        self.write("logs/rfc-0014-p2.md", entry())
        self.assertIn("0 of 1", self.run_it("0014").stdout)

    def test_morzer_style_decision_number_answers_it(self):
        self.rfc("| 11 | `ASSUMED` | x. See [logs/rfc-0014-p1.md](../logs/rfc-0014-p1.md) (decision 3, attempt 1, 2026-08-14T11:04:12Z). |")
        self.write("logs/rfc-0014-p1.md", entry(decision="3"))
        self.assertIn("0 of 1", self.run_it("rfc-0014").stdout)

    def test_the_wrong_decision_does_not_answer_it(self):
        # decision 13 must not answer decision 3, nor decision 3 answer D-31
        self.rfc("see logs/rfc-0014-p2.md (decision 13, 2026-08-14T11:04:12Z)")
        self.write("logs/rfc-0014-p2.md", entry(decision="3") + entry(decision="D-31", proposal="other"))
        self.assertIn("2 of 2", self.run_it("14").stdout)

    def test_another_instant_does_not_answer_it(self):
        self.rfc("see logs/rfc-0014-p2.md (D-3, 2026-08-15T09:00:00Z)")
        self.write("logs/rfc-0014-p2.md", entry())
        self.assertIn("1 of 1", self.run_it("14").stdout)

    def test_an_unlisted_entry_is_answered_by_file_and_instant(self):
        self.rfc("Rejected: kept Redis — see logs/rfc-0014-p3.md (unlisted, 2026-08-14T11:04:12Z)")
        self.write("logs/rfc-0014-p3.md", entry(decision="unlisted"))
        self.assertIn("0 of 1", self.run_it("14").stdout)

    def test_entries_without_a_proposal_are_not_counted(self):
        self.rfc()
        self.write("logs/rfc-0014-p1.md", entry(proposal=""))
        self.assertIn("0 of 0", self.run_it("14").stdout)

    def test_phases_are_listed_in_numeric_order_and_other_logs_ignored(self):
        self.rfc()
        self.write("logs/rfc-0014-p10.md", entry(proposal="ten"))
        self.write("logs/rfc-0014-p2.md", entry(proposal="two"))
        self.write("logs/rfc-0014.md", entry(proposal="not a phase log"))
        self.write("logs/rfc-0015-p1.md", entry(proposal="another rfc"))
        out = self.run_it("14").stdout
        self.assertIn("2 of 2", out)
        self.assertLess(out.index("two"), out.index("ten"))

    def test_check_exits_2_only_when_pending(self):
        self.rfc()
        self.write("logs/rfc-0014-p2.md", entry())
        self.assertEqual(self.run_it("14", "--check").returncode, 2)
        self.rfc("see logs/rfc-0014-p2.md (D-3, 2026-08-14T11:04:12Z)")
        self.assertEqual(self.run_it("14", "--check").returncode, 0)

    def test_usage_errors_exit_1(self):
        self.rfc()
        self.assertEqual(self.run_it("abc").returncode, 1)
        self.assertEqual(self.run_it("99").returncode, 1)


if __name__ == "__main__":
    unittest.main()
