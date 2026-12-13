"""README's launcher for a terminal outside Claude Code: it runs the newest version in the plugin cache."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

README = Path(__file__).resolve().parent.parent / "README.md"


class Launcher(unittest.TestCase):
    def test_it_runs_the_newest_version_installed(self) -> None:
        script = re.search(r"<<'EOF'\n(.*?)\nEOF\n", README.read_text(), re.DOTALL)
        assert script is not None, "README shows the launcher in a heredoc"
        with tempfile.TemporaryDirectory() as d:
            launcher = Path(d) / "telltale"
            launcher.write_text(script.group(1) + "\n")
            env = {**os.environ, "CLAUDE_CONFIG_DIR": d}
            missing = subprocess.run(["sh", str(launcher), "x"], capture_output=True, text=True, env=env, check=False)
            self.assertEqual(missing.returncode, 1)
            self.assertIn("not installed", missing.stderr)
            for version in ("0.9.0", "0.10.0", "0.2.0"):
                bin_ = Path(d) / "plugins" / "cache" / "telltale" / "telltale" / version / "bin" / "telltale"
                bin_.parent.mkdir(parents=True)
                bin_.write_text(f"import sys\nprint('{version}', *sys.argv[1:])\n")
            done = subprocess.run(["sh", str(launcher), "pending", "14"], capture_output=True, text=True, env=env, check=False)
            self.assertEqual(done.stdout, "0.10.0 pending 14\n", done.stderr)


if __name__ == "__main__":
    unittest.main()
