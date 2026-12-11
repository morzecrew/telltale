"""scripts/release-notes.sh: a release's notes are its tag's changelog section."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "release-notes.sh"

CHANGELOG = """# Changelog

## [Unreleased]

### Added

- ...

## [0.2.0] - 2027-01-02

### Fixed

- The second fix.

## [0.1.0] - 2026-12-11

### Added

- The first thing.

[unreleased]: https://github.com/org/repo/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/org/repo/compare/v0.1.0...v0.2.0
"""


def notes(tag: str, manifest: str) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "scripts").mkdir()
        shutil.copy(SCRIPT, root / "scripts")
        (root / "plugin" / ".claude-plugin").mkdir(parents=True)
        (root / "plugin" / ".claude-plugin" / "plugin.json").write_text(json.dumps({"version": manifest}))
        (root / "CHANGELOG.md").write_text(CHANGELOG)
        return subprocess.run(["sh", str(root / "scripts" / "release-notes.sh"), tag], capture_output=True, text=True, check=False)


class ReleaseNotes(unittest.TestCase):
    def test_the_notes_are_the_tags_section(self) -> None:
        r = notes("v0.2.0", "0.2.0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "### Fixed\n\n- The second fix.\n")

    def test_the_oldest_section_stops_before_the_links(self) -> None:
        r = notes("v0.1.0", "0.1.0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "### Added\n\n- The first thing.\n")

    def test_a_tag_the_manifest_does_not_name_is_refused(self) -> None:
        r = notes("v0.2.0", "0.1.0")
        self.assertEqual(r.returncode, 1)
        self.assertIn("plugin.json says 0.1.0", r.stderr)

    def test_a_version_the_changelog_has_not_cut_is_refused(self) -> None:
        r = notes("v0.3.0", "0.3.0")
        self.assertEqual(r.returncode, 1)
        self.assertIn('no "## [0.3.0] - YYYY-MM-DD" section', r.stderr)
        self.assertEqual(notes("v0.1", "0.1").returncode, 1, "0.1 is not 0.1.0")


if __name__ == "__main__":
    unittest.main()
