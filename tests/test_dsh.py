"""The dsh bundle: package.json, dsh/hooks.json and the skill provider, read as dsh reads them."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOKS = json.loads((ROOT / "dsh" / "hooks.json").read_text())["hooks"]
HANDLERS = re.findall(r'"([a-z-]+)": [a-z_]+', (ROOT / "plugin" / "hooks" / "telltale.py").read_text().split("HANDLERS = ")[1].split("}")[0])


class Bundle(unittest.TestCase):
    def test_it_ships_the_version_the_plugin_does(self) -> None:
        package = json.loads((ROOT / "package.json").read_text())
        plugin = json.loads((ROOT / "plugin" / ".claude-plugin" / "plugin.json").read_text())
        self.assertEqual(package["version"], plugin["version"])
        self.assertTrue((ROOT / package["main"]).exists())
        self.assertTrue((ROOT / package["dsh"]["bundle"]["patch"]).exists())

    def test_every_hook_is_one_the_bridge_runs_on_dshs_own_tools(self) -> None:
        # The bridge runs these seven; SubagentStop is observe-only there, and PostToolUseFailure never fires.
        self.assertLessEqual(set(HOOKS), {"SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop", "SubagentStart"})
        for event, groups in HOOKS.items():
            for group in groups:
                for name in (group.get("matcher") or "").split("|"):
                    self.assertIn(name, {"", "edit", "write", "apply_patch", "str_replace_editor", "bash"}, event)
                for h in group["hooks"]:
                    mode, harness = h["command"].split()[-2:]
                    self.assertEqual((harness, mode in HANDLERS), ("dsh", True), h["command"])


@unittest.skipUnless(shutil.which("node"), "the skill provider is JavaScript")
class Skills(unittest.TestCase):
    def test_the_skills_dsh_lists_are_the_plugins_adapted(self) -> None:
        script = "import { skills } from './dsh/skills.js'; console.log(JSON.stringify(skills('plugin/skills')))"
        out = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        found = {s["name"]: s for s in json.loads(out)}
        self.assertEqual(set(found), {"telltale-run", "telltale-settle", "telltale-status", "spec-log", "spec-writer"})
        self.assertEqual(found["telltale-settle"]["invocation"], {"modelInvocable": False, "userInvocable": True})
        self.assertTrue(found["telltale-run"]["invocation"]["modelInvocable"])
        self.assertIn("telltale start NNNN pN", found["telltale-run"]["content"])
        for s in found.values():
            self.assertNotIn("$ARGUMENTS", s["content"])
            self.assertNotIn("/telltale:", s["content"] + s["description"])
        self.assertIn("/telltale-settle NNNN", found["telltale-status"]["content"])
        self.assertTrue((ROOT / found["spec-writer"]["resourceBase"]["path"] / "references").is_dir())


if __name__ == "__main__":
    unittest.main()
