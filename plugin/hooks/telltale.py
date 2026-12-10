#!/usr/bin/env python3
"""telltale's Claude Code hooks.

  telltale.py session-start   SessionStart: one line saying where the RFCs are and how to write them
  telltale.py pre-edit        PreToolUse on Edit|Write|MultiEdit|NotebookEdit: refuse hand edits to
                              .telltale/**/*.yaml, which only the telltale command writes
  telltale.py pre-bash        PreToolUse on Bash: refuse `telltale ... --owner`, the owner's own switch
  telltale.py post-edit       PostToolUse on Edit|Write|MultiEdit: check a design.md as it is written
  telltale.py stop            Stop: check every RFC the branch changed, append-only and silence
                              included, and block the stop once with what failed

A problem from post-edit goes back on stderr with exit 2. Every other failure
(no git, a malformed event, a bug here) lets the session carry on: a hook that
breaks must not stop the work it checks.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from telltale import core

BIN = Path(__file__).resolve().parent.parent / "bin" / "telltale"
OWNER = re.compile(r"\btelltale\b[^\n;&|]*\s--owner\b")


def rel_path(event: dict[str, Any], root: Path) -> str | None:
    tool_input: dict[str, Any] = event.get("tool_input") or {}
    raw = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = Path(event.get("cwd") or root) / path
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def deny(reason: str) -> int:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))
    return 0


def session_start(event: dict[str, Any], root: Path) -> int:
    rfcs = core.all_rfcs(root)
    if not rfcs:
        return 0
    print(f"This repository keeps {len(rfcs)} RFC(s) in .telltale/rfcs/NNNN-slug/: design.md (prose), "
          "decisions.yaml (graded rows), phases/pN.yaml (phase logs). Read with `telltale list` and "
          "`telltale show NNNN`; write rows and log entries only with `telltale row ...` and `telltale log ...`"
          f" (the command is {BIN} if `telltale` is not on PATH).")
    return 0


def pre_edit(event: dict[str, Any], root: Path) -> int:
    rel = rel_path(event, root)
    if rel and rel.startswith(".telltale/") and rel.endswith((".yaml", ".yml")):
        what = "a phase log: telltale log add / telltale log note" if "/phases/" in rel else "the rows: telltale row add / grade / amend / decline"
        return deny(f"{rel} is written only by the telltale command, so it stays valid and append-only. For {what} "
                    "(telltale --help lists every verb).")
    return 0


def pre_bash(event: dict[str, Any], root: Path) -> int:
    command = str((event.get("tool_input") or {}).get("command", ""))
    if OWNER.search(command):
        return deny("--owner marks a change to a LOCKED row, which is the owner's act. Log the conflict "
                    "(telltale log add ... with the row; LOCKED means halted) and ask the owner to run it themselves.")
    return 0


def post_edit(event: dict[str, Any], root: Path) -> int:
    rel = rel_path(event, root)
    m = re.match(r"^\.telltale/rfcs/(\d{4})-[^/]+/design\.md$", rel or "")
    if not m:
        return 0
    rfc = next((r for r in core.all_rfcs(root) if r.rel(r.design) == rel), None)
    if rfc is None:
        return 0
    rep = core.Report()
    core.check_design(rfc, rfc.rows() if rfc.rows_file.exists() else None, rep)
    if not rep.problems:
        return 0
    print(f"telltale: {rel} fails its check. Fix it now:\n" + "\n".join(rep.problems), file=sys.stderr)
    return 2


def changed_rfcs(root: Path, base: str | None) -> list[core.Rfc]:
    files = core.changed_files(root, base) if base else core.changed_files(root, "HEAD")
    touched = {f.split("/")[2] for f in files if f.startswith(".telltale/rfcs/") and f.count("/") >= 3}
    return [r for r in core.all_rfcs(root) if r.path.name in touched]


def stop(event: dict[str, Any], root: Path) -> int:
    if event.get("stop_hook_active") or not core.rfcs_dir(root).is_dir():
        return 0
    base = core.merge_base(root)
    rep = core.Report()
    mine = changed_rfcs(root, base)
    for rfc in mine:
        core.check_rfc(rfc, rep)
    if base:
        core.check_against_base(root, mine, base, rep)
        core.check_silence(root, core.all_rfcs(root), base, rep)
    if rep.problems:
        reason = "telltale: the RFCs this branch touched fail their check. Fix them before you stop:\n"
        print(json.dumps({"decision": "block", "reason": reason + "\n".join(rep.problems)}))
    return 0


HANDLERS = {"session-start": session_start, "pre-edit": pre_edit, "pre-bash": pre_bash, "post-edit": post_edit, "stop": stop}


def main(argv: list[str]) -> int:
    try:
        event = json.load(sys.stdin)
        root = core.find_root(Path(event.get("cwd") or "."))
        handler = HANDLERS.get(argv[1] if len(argv) > 1 else "")
        if handler:
            return handler(event, root)
    except Exception as exc:  # noqa: BLE001 — fail open: a broken hook must not stop the work it checks
        print(f"telltale hook skipped: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
