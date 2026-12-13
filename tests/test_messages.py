"""Every refusal names the next step: a command, a flag, the values allowed, or what to do."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "plugin"
SOURCES = [*sorted((PLUGIN / "lib" / "telltale").glob("*.py")), PLUGIN / "hooks" / "telltale.py"]

# What counts as a next step. A refusal an agent cannot act on costs it a guess.
NEXT_STEP = re.compile(
    r"telltale [a-z]"                       # a command to run
    r"|--[a-z]"                             # a flag to give or drop
    r"|is one of|, such as |\([^)]*, [^)]*\)"  # the values allowed, or examples of them
    r"|(?:^|[:;.] |\bor |\band )(?:ask|log|propose|restore|give|name|say|write|use|keep|rename|start|answer|supersede)\b",
    re.IGNORECASE,  # an instruction, in the imperative
)


def text(node: ast.AST, constants: dict[str, str]) -> str:
    """The message's literal text; an interpolated value reads as {…}."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(text(v, constants) if isinstance(v, ast.Constant) else "{…}" for v in node.values)
    if isinstance(node, ast.BinOp):
        return text(node.left, constants) + text(node.right, constants)
    if isinstance(node, ast.Name) and node.id in constants:
        return constants[node.id]
    return "{…}"


def refusals() -> list[tuple[str, str]]:
    """(where, message) for each TelltaleError raised and each hook deny()."""
    found: list[tuple[str, str]] = []
    for f in SOURCES:
        tree = ast.parse(f.read_text())
        constants = {
            t.id: n.value.value
            for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
            for t in n.targets if isinstance(t, ast.Name)
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            name = getattr(node.func, "id", "")
            if name in ("TelltaleError", "deny"):
                found.append((f"{f.name}:{node.lineno}", text(node.args[0], constants)))
    return found


class Refusals(unittest.TestCase):
    def test_every_refusal_names_the_next_step(self) -> None:
        found = refusals()
        self.assertGreater(len(found), 40, "the scan found the refusals")
        vague = [f"{where}: {msg}" for where, msg in found if msg != "{…}" and not NEXT_STEP.search(msg)]
        self.assertEqual(vague, [], "\n" + "\n".join(vague))


class Skills(unittest.TestCase):
    def test_run_can_be_handed_to_an_agent(self) -> None:
        # A user-only skill cannot be given to a background agent, so no phase ran in parallel.
        head = (PLUGIN / "skills" / "run" / "SKILL.md").read_text().split("---")[1]
        self.assertNotIn("disable-model-invocation", head)


if __name__ == "__main__":
    unittest.main()
