#!/usr/bin/env python3
"""Supporting tool for the rfc-writer skill: list what execution proposed that an RFC has not answered.

  reconcile.py NNNN [--root DIR] [--check]

Reads every `logs/rfc-NNNN-p*.md` under --root and each ```divergence entry in
them that carries a `proposal`. An entry is answered once one line of the RFC
names its log file, its `at` instant (or, without one, its attempt) and, unless
the entry is `unlisted`, its decision: the provenance an accepted row ends with,

  see logs/rfc-0014-p2.md (D-3, attempt 2, 2026-08-14T11:04:12Z)

or the same citation on a rejected proposal's line under the RFC's alternatives.
Every other entry is listed, oldest phase first, with the line it starts on.

Read-only. Exit codes: 0 nothing pending, or pending without --check · 1 usage
or IO error · 2 --check and something is pending.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

BLOCK = re.compile(r"^```divergence[ \t]*$\n(.*?)^```[ \t]*$", re.M | re.S)
FIELD = re.compile(r"^([a-z_]+):[ \t]*(.*)$")
PHASE = re.compile(r"^rfc-(\d{4})-p(\d+)\.md$")


@dataclass
class Entry:
    log: Path
    line: int
    fields: dict[str, str]

    def answered_by(self, text: str) -> bool:
        return any(self._cites(line) for line in text.splitlines())

    def _cites(self, line: str) -> bool:
        if self.log.name not in line:
            return False
        at = self.fields.get("at", "")
        if at:
            if at not in line:
                return False
        else:
            attempt = self.fields.get("attempt", "")
            if attempt and not re.search(rf"\battempt\s+{re.escape(attempt)}\b", line):
                return False
        decision = self.fields.get("decision", "").strip()
        if not decision or decision.lower() == "unlisted":
            return True
        number = re.escape(decision.rsplit("/", 1)[-1].removeprefix("D-"))
        return re.search(rf"(?:\bD-|\bdecision\s+|\brow\s+){number}\b", line) is not None


def parse_entries(log: Path) -> list[Entry]:
    text = log.read_text(encoding="utf-8", errors="replace")
    entries: list[Entry] = []
    for match in BLOCK.finditer(text):
        fields: dict[str, str] = {}
        for raw in match.group(1).splitlines():
            found = FIELD.match(raw)
            if found and found.group(1) not in fields:
                fields[found.group(1)] = found.group(2).strip()
        entries.append(Entry(log, text.count("\n", 0, match.start()) + 1, fields))
    return entries


def find_rfc(root: Path, number: str) -> Path | None:
    for directory in ("rfcs", "rfc"):
        found = sorted((root / directory).glob(f"{number}-*.md"))
        if found:
            return found[0]
    return None


def phase_logs(root: Path, number: str) -> list[Path]:
    phases = {}
    for path in (root / "logs").glob(f"rfc-{number}-p*.md"):
        found = PHASE.match(path.name)
        if found:
            phases[path] = int(found.group(2))
    return sorted(phases, key=phases.__getitem__)


def normalize(raw: str) -> str | None:
    digits = raw.lower().removeprefix("rfc-").removeprefix("rfc")
    return digits.zfill(4) if digits.isdigit() and len(digits) <= 4 else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("number", help="the RFC's number: 14, 0014 or rfc-0014")
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root")
    parser.add_argument("--check", action="store_true", help="exit 2 when a proposal is pending")
    args = parser.parse_args(argv)

    number = normalize(args.number)
    if number is None:
        print(f"error: {args.number!r} is not an RFC number", file=sys.stderr)
        return 1
    rfc = find_rfc(args.root, number)
    if rfc is None:
        print(f"error: no rfcs/{number}-*.md under {args.root}", file=sys.stderr)
        return 1

    text = rfc.read_text(encoding="utf-8", errors="replace")
    proposed = [e for log in phase_logs(args.root, number) for e in parse_entries(log)
                if e.fields.get("proposal")]
    pending = [e for e in proposed if not e.answered_by(text)]

    print(f"rfc-{number}: {len(pending)} of {len(proposed)} proposal(s) not answered in {rfc.name}")
    for e in pending:
        f = e.fields
        where = e.log.relative_to(args.root) if e.log.is_relative_to(args.root) else e.log
        print(f"  {where}:{e.line}  {f.get('decision', '?')} "
              f"({f.get('action', '?')}, attempt {f.get('attempt', '?')}, {f.get('at', 'no instant')}): "
              f"{f['proposal']}")
    return 2 if pending and args.check else 0


if __name__ == "__main__":
    sys.exit(main())
