"""Shared helpers: the plugin's package, its command and its hook, run the way Claude Code runs them."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PLUGIN = REPO / "plugin"
BIN = PLUGIN / "bin" / "telltale"
HOOK = PLUGIN / "hooks" / "telltale.py"
sys.path.insert(0, str(PLUGIN / "lib"))


def git_repo(root: Path) -> None:
    """A throwaway repository with a deterministic identity."""
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    for key, value in (("user.email", "t@example.com"), ("user.name", "Test")):
        subprocess.run(["git", "-C", str(root), "config", key, value], check=True)


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


def commit_all(root: Path, message: str) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-qm", message)


def telltale(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(BIN), "--root", str(root), *args], check=False, capture_output=True, text=True, cwd=root)


def hook(root: Path, mode: str, event: dict[str, object], *harness: str) -> subprocess.CompletedProcess[str]:
    """Run a hook as the harness would: Claude Code by default, dsh's bridge when `harness` is "dsh"."""
    event = {"cwd": str(root), **event}
    return subprocess.run([sys.executable, str(HOOK), mode, *harness], check=False, input=json.dumps(event), capture_output=True,
                          text=True, cwd=root)
