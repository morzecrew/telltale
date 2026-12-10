#!/usr/bin/env python3
"""telltale's Claude Code hooks: check an RFC or a phase log as it is written, and before the session stops.

  telltale.py post-edit   PostToolUse on Edit|Write|MultiEdit
  telltale.py stop        Stop

post-edit runs the log checker on a file written under `logs/`, and the RFC
collection check on a file written under `rfcs/` (only the problems that name
that file). A problem goes back to the session on stderr with exit 2.

stop runs the log checker on every log the branch changed (uncommitted, or
committed since it left the default branch) and blocks the stop once with what
failed; a second stop in a row goes through, so the session is never trapped.

Every other failure (no git, no python module, a malformed event) lets the
session carry on: a hook that breaks must not stop the work it checks.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

PLUGIN = Path(__file__).resolve().parent.parent
LOG_CHECK = PLUGIN / "skills" / "flag-dont-flip" / "scripts" / "log_check.py"
RFC_INDEX = PLUGIN / "skills" / "rfc-writer" / "scripts" / "rfc_index.py"
RFC_FILE = re.compile(r"^rfcs?/(\d{4}-[^/]+\.md|INDEX\.md|README\.md)$")
LOG_FILE = re.compile(r"^logs/[^/]+\.md$")


def run(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=50)


def repo_root(cwd: Path) -> Path:
    done = run("git", "rev-parse", "--show-toplevel", cwd=cwd)
    return Path(done.stdout.strip()) if done.returncode == 0 else cwd


def check_log(root: Path, log: Path) -> str | None:
    done = run(sys.executable, str(LOG_CHECK), "--log", str(log), "--root", str(root), cwd=root)
    return done.stdout + done.stderr if done.returncode != 0 else None


def check_rfc(root: Path, rel: str) -> str | None:
    done = run(sys.executable, str(RFC_INDEX), "check", "--root", str(root), cwd=root)
    if done.returncode == 0:
        return None
    name = Path(rel).name
    is_index = name in ("INDEX.md", "README.md")
    names_a_file = re.compile(r"\d{4}-[\w-]+\.md")
    mine = [line for line in done.stdout.splitlines()
            if line.startswith("PROBLEM") and (name in line or (is_index and not names_a_file.search(line)))]
    return "\n".join(mine) or None


def post_edit(event: dict[str, Any], root: Path) -> int:
    tool_input: dict[str, Any] = event.get("tool_input") or {}
    path = Path(str(tool_input.get("file_path", "")))
    if not path.is_absolute():
        path = root / path
    try:
        rel = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return 0
    if not path.is_file():
        return 0
    if LOG_FILE.match(rel):
        found = check_log(root, path)
    elif RFC_FILE.match(rel):
        found = check_rfc(root, rel)
    else:
        return 0
    if not found:
        return 0
    print(f"telltale: {rel} fails its check. Fix it now:\n{found}", file=sys.stderr)
    return 2


def changed_logs(root: Path) -> list[Path]:
    names: set[str] = set()
    status = run("git", "status", "--porcelain", "--untracked-files=all", "--", "logs", cwd=root)
    for line in status.stdout.splitlines():
        if line[:2].strip() != "D":
            names.add(line[3:].strip())
    base = run("git", "merge-base", "HEAD", "origin/HEAD", cwd=root)
    if base.returncode == 0:
        diff = run("git", "diff", "--name-only", "--diff-filter=d", base.stdout.strip(), "HEAD", "--", "logs", cwd=root)
        names.update(diff.stdout.split())
    return sorted(root / n for n in names if LOG_FILE.match(n) and (root / n).is_file())


def stop(event: dict[str, Any], root: Path) -> int:
    if event.get("stop_hook_active"):
        return 0
    failures = [found for log in changed_logs(root) if (found := check_log(root, log))]
    if failures:
        reason = "telltale: a phase log this branch changed fails its check. Fix it before you stop:\n"
        print(json.dumps({"decision": "block", "reason": reason + "\n".join(failures)}))
    return 0


def main(argv: list[str]) -> int:
    try:
        event = json.load(sys.stdin)
        root = repo_root(Path(event.get("cwd") or "."))
        if argv[1:] == ["post-edit"]:
            return post_edit(event, root)
        if argv[1:] == ["stop"]:
            return stop(event, root)
    except Exception as exc:  # fail open: a broken hook must not stop the work it checks
        print(f"telltale hook skipped: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
