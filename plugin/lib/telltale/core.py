"""RFCs and phase logs under .telltale/rfcs/, read and written by one set of rules.

    .telltale/rfcs/NNNN-slug/design.md        the prose; edited by hand
    .telltale/rfcs/NNNN-slug/decisions.yaml   the rows; written by `telltale row`
    .telltale/rfcs/NNNN-slug/phases/pN.yaml   phase N's log; written by `telltale log`
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import yamlish

try:
    import fcntl
except ImportError:  # shortcut: no lock off POSIX, so two writers there can collide; a msvcrt lock if Windows matters
    fcntl = None  # type: ignore[assignment]

GRADES = ("LOCKED", "ASSUMED", "OPEN")
CLASSES = ("discovery", "spec-gap", "drift", "irreducible")
KINDS = ("contradicted", "departed", "resolved", "blocked")
ACTION_BY_GRADE = {"LOCKED": "halted", "ASSUMED": "departed", "OPEN": "decided", "UNLISTED": "decided"}
INSTANT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
FROM = re.compile(r"^p(\d+)#(\d+)$")
H1 = re.compile(r"^# RFC (\d{4})\s*(?:—|–|-|:)\s*(.+)$")
POINTER = "The decision rows are in [decisions.yaml](decisions.yaml)."


class TelltaleError(Exception):
    """A refusal: the message says what to do instead."""


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(root), *args], check=False, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode == 0 else None


def find_root(start: Path | None = None) -> Path:
    env = os.environ.get("TELLTALE_ROOT")
    if env:
        return Path(env).resolve()
    here = (start or Path.cwd()).resolve()
    top = git(here, "rev-parse", "--show-toplevel")
    return Path(top.strip()) if top else here


def rfcs_dir(root: Path) -> Path:
    return root / ".telltale" / "rfcs"


def slugify(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].strip("-") or "rfc"


def row_id(value: Any) -> str:
    return str(value).strip().removeprefix("D-").removeprefix("d-")


def as_id(value: str) -> int | str:
    return int(value) if value.isdigit() else value


@dataclass
class Rfc:
    root: Path
    path: Path  # the folder
    number: int

    @property
    def design(self) -> Path:
        return self.path / "design.md"

    @property
    def rows_file(self) -> Path:
        return self.path / "decisions.yaml"

    def log_file(self, phase: int) -> Path:
        return self.path / "phases" / f"p{phase}.yaml"

    def rel(self, p: Path) -> str:
        return str(p.relative_to(self.root))

    def title(self) -> str:
        first = self.design.read_text().split("\n", 1)[0] if self.design.exists() else ""
        m = H1.match(first)
        return m.group(2) if m else self.path.name

    def status(self) -> str:
        if not self.design.exists():
            return ""
        m = re.search(r"^- \*\*Status:\*\*\s*(.+)$", self.design.read_text(), re.MULTILINE)
        return m.group(1).strip() if m else ""

    def is_draft(self) -> bool:
        return "draft" in self.status().lower() or not self.status()

    def rows(self) -> dict[str, Any]:
        if not self.rows_file.exists():
            return {"rfc": self.number, "decisions": []}
        data = yamlish.load(self.rows_file.read_text())
        data.setdefault("decisions", [])
        return data

    def save_rows(self, data: dict[str, Any]) -> None:
        self.rows_file.write_text(yamlish.dump(data))

    def phases(self) -> list[int]:
        d = self.path / "phases"
        if not d.is_dir():
            return []
        return sorted(int(m.group(1)) for p in d.iterdir() if (m := re.fullmatch(r"p(\d+)\.yaml", p.name)))

    def log(self, phase: int) -> dict[str, Any]:
        f = self.log_file(phase)
        if not f.exists():
            return {"rfc": self.number, "phase": phase, "entries": []}
        data = yamlish.load(f.read_text())
        data.setdefault("entries", [])
        return data

    def append_entry(self, phase: int, entry: dict[str, Any]) -> int:
        """Append one entry at the end of the file: the bytes already there never change.

        The file is locked while its entries are counted and the next one written, so
        subagents logging in one tree at the same moment still get distinct numbers.
        """
        f = self.log_file(phase)
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a+") as out:
            if fcntl:
                fcntl.flock(out, fcntl.LOCK_EX)
            out.seek(0)
            text = out.read()
            data: dict[str, Any] = yamlish.load(text) if text.strip() else {"rfc": self.number, "phase": phase}
            entries: list[Any] = data.get("entries") or []
            n = len(entries) + 1
            entry = {"n": n, **entry}
            if entries:
                out.write(yamlish.dump({"entries": [entry]}).split("\n", 1)[1])
            else:
                out.truncate(0)
                out.write(yamlish.dump({**data, "entries": [entry]}))
        return n

    def row(self, rid: str) -> dict[str, Any] | None:
        return next((r for r in self.rows()["decisions"] if row_id(r.get("id")) == row_id(rid)), None)


def all_rfcs(root: Path) -> list[Rfc]:
    d = rfcs_dir(root)
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.iterdir()):
        m = re.match(r"^(\d{4})-", p.name)
        if p.is_dir() and m:
            out.append(Rfc(root, p, int(m.group(1))))
    return out


def get_rfc(root: Path, ref: str) -> Rfc:
    m = re.fullmatch(r"(?:rfc-?)?0*(\d{1,4})", ref.strip().lower())
    if not m:
        raise TelltaleError(f"{ref!r} is not an RFC number (14, 0014 or rfc-0014)")
    n = int(m.group(1))
    found = [r for r in all_rfcs(root) if r.number == n]
    if not found:
        raise TelltaleError(f"no RFC {n:04d} under {rfcs_dir(root).relative_to(root)}/ (telltale list shows what there is)")
    if len(found) > 1:
        raise TelltaleError(f"two folders hold RFC {n:04d}: " + ", ".join(r.path.name for r in found))
    return found[0]


# --- the active phase -----------------------------------------------------------
# Kept in the git directory: per worktree, never committed, nothing to ignore.


def state_dir(root: Path) -> Path:
    gd = git(root, "rev-parse", "--absolute-git-dir")
    return Path(gd.strip()) / "telltale" if gd else root / ".telltale" / ".state"


@dataclass
class Active:
    rfc: int
    phase: int
    since: str


def active(root: Path) -> Active | None:
    f = state_dir(root) / "phase.yaml"
    if not f.exists():
        return None
    d = yamlish.load(f.read_text())
    return Active(int(d["rfc"]), int(d["phase"]), str(d["since"]))


def start_phase(root: Path, rfc: Rfc, phase: int) -> Active:
    d = state_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    a = Active(rfc.number, phase, now())
    (d / "phase.yaml").write_text(yamlish.dump({"rfc": a.rfc, "phase": a.phase, "since": a.since}))
    return a


def end_phase(root: Path) -> None:
    (state_dir(root) / "phase.yaml").unlink(missing_ok=True)


def resolve(root: Path, rfc_ref: str | None, phase_ref: str | None) -> tuple[Rfc, int]:
    """An RFC and phase as given, or the active phase's when left out."""
    if rfc_ref and phase_ref:
        return get_rfc(root, rfc_ref), parse_phase(phase_ref)
    a = active(root)
    if a is None or (rfc_ref and get_rfc(root, rfc_ref).number != a.rfc):
        raise TelltaleError("name the RFC and phase (telltale log add 14 p2 ...), or start the phase first: telltale start 14 p2")
    return get_rfc(root, str(a.rfc)), parse_phase(phase_ref) if phase_ref else a.phase


def guard_rows(root: Path, rfc: Rfc) -> None:
    a = active(root)
    if a and a.rfc == rfc.number:
        raise TelltaleError(f"phase {a.phase} of RFC {rfc.number:04d} is active, and a phase never edits its RFC: the change is "
                            "an entry's --proposal. `telltale done` ends the phase; then answer the proposals")


def has_plan(rfc: Rfc, phase: int) -> bool:
    return any("plan" in e for e in rfc.log(phase)["entries"])


def record_touch(root: Path, session: str, agent: str, path: str) -> None:
    d = state_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    with (d / "touches.jsonl").open("a") as out:
        out.write(json.dumps({"at": now(), "session": session, "agent": agent, "path": path}) + "\n")


def touches(root: Path, since: str = "") -> list[dict[str, str]]:
    f = state_dir(root) / "touches.jsonl"
    if not f.exists():
        return []
    out = []
    for line in f.read_text().splitlines():
        try:
            t = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(t.get("at", "")) >= since:
            out.append(t)
    return out


def shared_files(root: Path, since: str) -> dict[str, list[str]]:
    """Files more than one agent edited since an instant: the sign of a phase split across writers."""
    by_path: dict[str, set[str]] = {}
    for t in touches(root, since):
        by_path.setdefault(t["path"], set()).add(t["agent"])
    return {p: sorted(a) for p, a in sorted(by_path.items()) if len(a) > 1}


def governing(root: Path, rel: str) -> list[tuple[Rfc, dict[str, Any]]]:
    """Every row, in every RFC, whose paths match a file."""
    out = []
    for rfc in all_rfcs(root):
        try:
            rows = rfc.rows()["decisions"]
        except yamlish.YamlError:
            continue
        out += [(rfc, r) for r in rows if r.get("paths") and any(glob_match(rel, g) for g in r["paths"])]
    return out


def parse_phase(ref: str) -> int:
    m = re.fullmatch(r"[pP]?(\d+)", ref.strip())
    if not m or int(m.group(1)) < 1:
        raise TelltaleError(f"{ref!r} is not a phase (p1, p2, ...)")
    return int(m.group(1))


# --- rows ----------------------------------------------------------------------


def grades_at(row: dict[str, Any], instant: str) -> set[str]:
    """The grades a row carried during an instant's second: its history records what each change replaced."""
    out = set()
    for after in (lambda at: at > instant, lambda at: at >= instant):  # a change in the same second could be either side
        grade = str(row.get("grade", ""))
        for h in reversed(row.get("history", [])):
            if h.get("field") == "grade" and after(str(h.get("at", ""))):
                grade = str(h.get("was", ""))
        out.add(grade)
    return out


def owner_needed(rfc: Rfc, row: dict[str, Any] | None, new_grade: str | None) -> bool:
    if row is None:  # a new row
        return new_grade == "LOCKED" and not rfc.is_draft()
    return row.get("grade") == "LOCKED" or new_grade == "LOCKED"


def add_row(rfc: Rfc, grade: str, text: str, paths: list[str], source: str | None, owner: bool) -> str:
    grade = grade.upper()
    if grade not in GRADES:
        raise TelltaleError(f"grade is one of {', '.join(GRADES)}")
    if not text.strip():
        raise TelltaleError("a row needs its text: the decision, self-contained, with the reason that carries it")
    if owner_needed(rfc, None, grade) and not owner:
        raise TelltaleError(f"RFC {rfc.number:04d} is past Draft: a new LOCKED row is the owner's act. Propose it in the phase log, or ask the owner")
    data = rfc.rows()
    if source:
        proposal(rfc, source)
        taken = answered(rfc)
        if source in taken:
            raise TelltaleError(f"{source} is already answered by {taken[source]}")
    numeric = [int(row_id(r.get("id"))) for r in data["decisions"] if row_id(r.get("id")).isdigit()]
    rid = (max(numeric) if numeric else 0) + 1
    row: dict[str, Any] = {"id": rid, "grade": grade, "text": text.strip()}
    if paths:
        row["paths"] = paths
    if source:
        row["from"] = source
    data["decisions"].append(row)
    rfc.save_rows(data)
    return str(rid)


def change_row(rfc: Rfc, rid: str, why: str, owner: bool, grade: str | None = None, text: str | None = None, paths: list[str] | None = None) -> None:
    data = rfc.rows()
    row = next((r for r in data["decisions"] if row_id(r.get("id")) == row_id(rid)), None)
    if row is None:
        raise TelltaleError(f"RFC {rfc.number:04d} has no row {rid}")
    if not why.strip():
        raise TelltaleError("say why: --why is what a later reader has instead of the conversation")
    if grade is not None:
        grade = grade.upper()
        if grade not in GRADES:
            raise TelltaleError(f"grade is one of {', '.join(GRADES)}")
    if owner_needed(rfc, row, grade) and not owner:
        raise TelltaleError(f"row {rid} is or becomes LOCKED: changing it is the owner's act. Log a halted entry and ask the owner")
    stamp = now()
    history = row.setdefault("history", [])
    for name, value in (("grade", grade), ("text", text), ("paths", paths)):
        if value is None or value == row.get(name):
            continue
        history.append({"at": stamp, "field": name, "was": row.get(name, "" if name != "paths" else []), "why": why.strip()})
        row[name] = value
    if not history:
        del row["history"]
    rfc.save_rows(data)


def decline(rfc: Rfc, source: str, why: str) -> None:
    proposal(rfc, source)
    taken = answered(rfc)
    if source in taken:
        raise TelltaleError(f"{source} is already answered by {taken[source]}")
    if not why.strip():
        raise TelltaleError("say why the proposal is declined; that sentence is what stops it being proposed again")
    data = rfc.rows()
    data.setdefault("declined", []).append({"from": source, "at": now(), "why": why.strip()})
    rfc.save_rows(data)


# --- logs ----------------------------------------------------------------------


def proposal(rfc: Rfc, source: str) -> dict[str, Any]:
    m = FROM.match(source)
    if not m:
        raise TelltaleError(f"{source!r} is not an entry handle; write pN#K, phase N's entry K")
    entries = rfc.log(int(m.group(1)))["entries"]
    k = int(m.group(2))
    if not 1 <= k <= len(entries):
        raise TelltaleError(f"phase {m.group(1)}'s log has no entry {k}")
    entry = entries[k - 1]
    if not entry.get("proposal"):
        raise TelltaleError(f"{source} proposes no row")
    return entry


def answered(rfc: Rfc) -> dict[str, str]:
    """Entry handle -> what answered it (a row, or a decline)."""
    data = rfc.rows()
    out = {}
    for r in data["decisions"]:
        if r.get("from"):
            out[str(r["from"])] = f"row {r.get('id')}"
    for d in data.get("declined", []):
        out[str(d.get("from"))] = "a decline"
    return out


def pending(rfc: Rfc) -> list[tuple[str, dict[str, Any]]]:
    taken = answered(rfc)
    out = []
    for p in rfc.phases():
        for e in rfc.log(p)["entries"]:
            handle = f"p{p}#{e.get('n')}"
            if e.get("proposal") and handle not in taken:
                out.append((handle, e))
    return out


EVIDENCE = re.compile(r"^(?P<path>[^\s:`]+?)(?::(?P<a>\d+)(?:-(?P<b>\d+))?)?$")


def evidence_problem(root: Path, evidence: str) -> str | None:
    """None when someone else can locate it: a path[:line[-line]] in the tree, or a `command` with output."""
    ev = evidence.strip()
    if ev.startswith("`"):
        return None if re.match(r"^`[^`]+`", ev) else "a command is written in backticks, with its output after it"
    m = EVIDENCE.match(ev)
    if not m:
        return "evidence is a path, path:line, path:start-end, or a `command` and its output"
    p = root / m.group("path")
    if not p.exists():
        return f"{m.group('path')} does not exist"
    if m.group("a"):
        if p.is_dir():
            return f"{m.group('path')} is a directory; a line needs a file"
        lines = len(p.read_text(errors="replace").splitlines())
        a, b = int(m.group("a")), int(m.group("b") or m.group("a"))
        if not 1 <= a <= b <= lines:
            return f"{m.group('path')} has {lines} lines; {a}-{b} is outside it"
    return None


def writer(by: str | None) -> dict[str, str]:
    if by is None:
        return {}
    if not by.strip() or "\n" in by:
        raise TelltaleError("--by is one word naming the writer, such as the subagent's id")
    return {"by": by.strip()}


def add_entry(rfc: Rfc, phase: int, decision: str, claim: str, evidence: str, cls: str | None, kind: str | None,
              proposal_text: str | None, attempt: int, action: str | None, by: str | None = None) -> tuple[int, dict[str, Any]]:
    unlisted = decision.strip().lower() in ("unlisted", "none", "-")
    row = None if unlisted else rfc.row(decision)
    if not unlisted and row is None:
        raise TelltaleError(f"RFC {rfc.number:04d} has no row {decision}. If no row covers this, it is --decision unlisted with a --proposal")
    grade = "UNLISTED" if unlisted or row is None else str(row.get("grade") or "LOCKED")  # an ungraded row is treated as LOCKED
    if kind and kind not in KINDS:
        raise TelltaleError(f"--kind is one of {', '.join(KINDS)}")
    if kind == "resolved":
        if cls:
            raise TelltaleError("a close-out (--kind resolved) takes no --class: nothing diverged, so there is nothing to classify")
        legal = {"decided", "departed"}
        action = action or "decided"
    elif kind == "blocked":
        legal, action = {"halted"}, action or "halted"
    else:
        if cls not in CLASSES:
            raise TelltaleError(f"--class is one of {', '.join(CLASSES)}: could this have been known before code existed?")
        legal = {ACTION_BY_GRADE[grade]}
        action = action or ACTION_BY_GRADE[grade]
    if action not in legal:
        raise TelltaleError(f"a {grade} row allows {' or '.join(sorted(legal))}, not {action}")
    if unlisted and not (proposal_text or "").strip():
        raise TelltaleError("an unlisted decision owes a row: give --proposal, written as the row would read")
    if not claim.strip():
        raise TelltaleError("--claim: one sentence, what reality says that the decision does not")
    problem = evidence_problem(rfc.root, evidence)
    if problem:
        raise TelltaleError(f"--evidence: {problem}. A claim nobody can locate is discarded")
    if attempt < 1:
        raise TelltaleError("--attempt counts from 1")
    who = writer(by)
    entry: dict[str, Any] = {"decision": "unlisted" if unlisted else as_id(row_id(decision)), "grade": grade}
    if cls:
        entry["class"] = cls
    if kind:
        entry["kind"] = kind
    entry.update({"at": now(), "attempt": attempt, "claim": claim.strip(), "evidence": evidence.strip(), "action": action})
    if proposal_text and proposal_text.strip():
        entry["proposal"] = proposal_text.strip()
    entry.update(who)
    n = rfc.append_entry(phase, entry)
    return n, entry


def add_note(rfc: Rfc, phase: int, text: str, by: str | None = None, key: str = "note") -> int:
    if not text.strip():
        raise TelltaleError(f"a {key} needs text")
    return rfc.append_entry(phase, {"at": now(), key: text.strip(), **writer(by)})


# --- checks --------------------------------------------------------------------


@dataclass
class Report:
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def add(self, where: str, what: str) -> None:
        self.problems.append(f"PROBLEM {where}: {what}")


def check_rows(rfc: Rfc, rep: Report) -> dict[str, Any] | None:
    where = rfc.rel(rfc.rows_file)
    try:
        data = rfc.rows()
    except yamlish.YamlError as e:
        rep.add(where, f"does not parse: {e}")
        return None
    if data.get("rfc") != rfc.number:
        rep.add(where, f"rfc: is {data.get('rfc')!r}, the folder says {rfc.number}")
    seen: set[str] = set()
    for r in data["decisions"]:
        rid = row_id(r.get("id", ""))
        if not rid:
            rep.add(where, "a row has no id")
            continue
        if rid in seen:
            rep.add(where, f"row {rid} appears twice; ids are never reused")
        seen.add(rid)
        g = r.get("grade")
        if g is None and "state" not in r:
            rep.add(where, f"row {rid} has no grade")
        elif g is not None and g not in GRADES:
            rep.add(where, f"row {rid}: grade {g!r} is not one of {', '.join(GRADES)}")
        if not str(r.get("text", "")).strip():
            rep.add(where, f"row {rid} has no text")
        if "paths" in r and not (isinstance(r["paths"], list) and all(isinstance(p, str) and p for p in r["paths"])):
            rep.add(where, f"row {rid}: paths is a list of globs")
        if r.get("from") and not FROM.match(str(r["from"])):
            rep.add(where, f"row {rid}: from {r['from']!r} is not pN#K")
    for src in [r["from"] for r in data["decisions"] if r.get("from")] + [d.get("from") for d in data.get("declined", [])]:
        try:
            proposal(rfc, str(src))
        except TelltaleError as e:
            rep.add(where, f"{src}: {e}")
    return data


def check_log(rfc: Rfc, phase: int, rows: dict[str, Any] | None, rep: Report) -> None:
    f = rfc.log_file(phase)
    where = rfc.rel(f)
    try:
        data = rfc.log(phase)
    except yamlish.YamlError as e:
        rep.add(where, f"does not parse: {e}")
        return
    if data.get("rfc") != rfc.number or data.get("phase") != phase:
        rep.add(where, f"names rfc {data.get('rfc')!r} phase {data.get('phase')!r}; the path says {rfc.number} phase {phase}")
    migrated = bool(data.get("migrated_from"))
    by_id = {row_id(r.get("id")): r for r in (rows or {}).get("decisions", [])}
    for i, e in enumerate(data["entries"], 1):
        at = f"{where}#{i}"
        if e.get("n") != i:
            rep.add(at, f"entry numbers run 1, 2, 3 in order; found {e.get('n')!r}")
        if "note" in e or "plan" in e:
            continue
        if migrated:
            continue
        missing = [k for k in ("decision", "grade", "at", "attempt", "claim", "evidence", "action") if e.get(k) in (None, "")]
        if missing:
            rep.add(at, "missing " + ", ".join(missing))
            continue
        if not INSTANT.match(str(e["at"])):
            rep.add(at, f"at {e['at']!r} is not UTC RFC 3339 (2026-08-20T11:04:12Z)")
        kind, cls, grade, action = e.get("kind"), e.get("class"), str(e["grade"]), str(e["action"])
        if kind and kind not in KINDS:
            rep.add(at, f"kind {kind!r} is not one of {', '.join(KINDS)}")
        if kind == "resolved":
            if cls:
                rep.add(at, "a close-out carries no class")
            if action not in ("decided", "departed"):
                rep.add(at, f"a close-out is decided or departed, not {action}")
        elif kind == "blocked":
            if action != "halted":
                rep.add(at, "blocked means halted")
        else:
            if cls not in CLASSES:
                rep.add(at, f"class {cls!r} is not one of {', '.join(CLASSES)}")
            if ACTION_BY_GRADE.get(grade) != action:
                rep.add(at, f"{grade} means {ACTION_BY_GRADE.get(grade, '?')}, and the entry says {action}")
        if str(e["decision"]) == "unlisted":
            if grade != "UNLISTED":
                rep.add(at, "an unlisted decision has grade UNLISTED")
            if not e.get("proposal"):
                rep.add(at, "an unlisted decision owes a proposal")
        else:
            row = by_id.get(row_id(e["decision"]))
            if row is None:
                rep.add(at, f"cites row {e['decision']}, which RFC {rfc.number:04d} does not have")
            elif row.get("grade") and grade not in grades_at(row, str(e["at"])):
                rep.add(at, f"row {e['decision']} was {' or '.join(sorted(grades_at(row, str(e['at']))))} at {e['at']}, the entry says {grade}")


def check_design(rfc: Rfc, rows: dict[str, Any] | None, rep: Report) -> None:
    where = rfc.rel(rfc.design)
    if not rfc.design.exists():
        rep.add(rfc.rel(rfc.path), "has no design.md")
        return
    text = rfc.design.read_text()
    m = H1.match(text.split("\n", 1)[0])
    if not m:
        rep.add(where, "the first line is '# RFC NNNN — Title'")
    elif int(m.group(1)) != rfc.number:
        rep.add(where, f"the title says RFC {m.group(1)}, the folder says {rfc.number:04d}")
    if rows and rows["decisions"] and "decisions.yaml" not in text:
        rep.add(where, f"never mentions decisions.yaml; a reader of the prose would not find the rows. Put '{POINTER}' where the decisions go")
    if re.search(r"^\|\s*#\s*\|.*\b(Grade|State)\b", text, re.MULTILINE | re.IGNORECASE):
        rep.add(where, "holds a decision table; rows live in decisions.yaml (telltale row add), one place only")


def check_rfc(rfc: Rfc, rep: Report) -> None:
    rows = check_rows(rfc, rep)
    check_design(rfc, rows, rep)
    for p in rfc.phases():
        check_log(rfc, p, rows, rep)


def show_at(root: Path, ref: str, rel: str) -> str | None:
    return git(root, "show", f"{ref}:{rel}")


def check_against_base(root: Path, rfcs: list[Rfc], base: str, rep: Report) -> None:
    """What may only grow: entries, rows and declines; a row changes only with history saying why."""
    for rfc in rfcs:
        for p in rfc.phases():
            rel = rfc.rel(rfc.log_file(p))
            old = show_at(root, base, rel)
            if old is not None and not rfc.log_file(p).read_text().startswith(old):
                rep.add(rel, f"changed what {base} already held; a log only grows at its end")
        rel = rfc.rel(rfc.rows_file)
        old = show_at(root, base, rel)
        if old is None or not rfc.rows_file.exists():
            continue
        try:
            before, after = yamlish.load(old), rfc.rows()
        except yamlish.YamlError:
            continue
        now_rows = {row_id(r.get("id")): r for r in after.get("decisions", [])}
        for r in before.get("decisions", []):
            rid = row_id(r.get("id"))
            cur = now_rows.get(rid)
            if cur is None:
                rep.add(rel, f"row {rid} is gone; rows are never removed (supersede it with a new row)")
                continue
            h0, h1 = r.get("history", []), cur.get("history", [])
            if h1[: len(h0)] != h0:
                rep.add(rel, f"row {rid}'s history was rewritten")
            for name in ("grade", "text", "paths"):
                if r.get(name) != cur.get(name) and not any(h.get("field") == name for h in h1[len(h0):]):
                    rep.add(rel, f"row {rid}'s {name} changed with no history entry; use telltale row grade/amend")
        d0, d1 = before.get("declined", []), after.get("declined", [])
        if d1[: len(d0)] != d0:
            rep.add(rel, "a decline was changed or removed")


def changed_files(root: Path, base: str) -> list[str]:
    out = set((git(root, "diff", "--name-only", f"{base}...HEAD") or "").split())
    out |= set((git(root, "diff", "--name-only", "HEAD") or "").split())
    for line in (git(root, "status", "--porcelain", "--untracked-files=all") or "").splitlines():
        if line[:2] != " D" and len(line) > 3:
            out.add(line[3:].split(" -> ")[-1])
    return sorted(p for p in out if p)


def glob_match(path: str, pattern: str) -> bool:
    pattern = pattern.lstrip("/")
    if pattern.endswith("/**"):
        return path == pattern[:-3] or path.startswith(pattern[:-2])
    regex = re.escape(pattern).replace(r"\*\*/", "(?:.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
    return re.fullmatch(regex, path) is not None or fnmatch.fnmatch(path, pattern)


def check_silence(root: Path, rfcs: list[Rfc], base: str, rep: Report, only: set[str] | None = None) -> None:
    """A LOCKED row whose paths the branch touched owes an entry on the branch: a halt, a departure or a close-out.

    `only` narrows the files to those one writer edited, so a subagent answers for its own changes.
    """
    files = [f for f in changed_files(root, base) if not f.startswith(".telltale/") and (only is None or f in only)]
    for rfc in rfcs:
        locked = [r for r in rfc.rows()["decisions"] if r.get("grade") == "LOCKED" and r.get("paths")]
        if not locked:
            continue
        cited: set[str] = set()
        for p in rfc.phases():
            old = show_at(root, base, rfc.rel(rfc.log_file(p)))
            n_old = len(yamlish.load(old)["entries"]) if old else 0
            for e in rfc.log(p)["entries"][n_old:]:
                if "decision" in e:
                    cited.add(row_id(e["decision"]))
        for r in locked:
            hit = [f for f in files if any(glob_match(f, g) for g in r["paths"])]
            if hit and row_id(r["id"]) not in cited:
                rep.add(rfc.rel(rfc.rows_file), f"LOCKED row {r['id']} governs {hit[0]}{' and more' if len(hit) > 1 else ''}, which this branch changed, and no entry on the branch cites it. Log a halt, a departure, or a close-out (--kind resolved)")


def merge_base(root: Path) -> str | None:
    for ref in ("origin/HEAD", "origin/main", "origin/master", "main", "master"):
        mb = git(root, "merge-base", "HEAD", ref)
        if mb:
            return mb.strip()
    return None


def check(root: Path, only: list[Rfc] | None = None, base: str | None = None) -> Report:
    rep = Report()
    rfcs = only if only is not None else all_rfcs(root)
    numbers: dict[int, str] = {}
    for rfc in all_rfcs(root):
        if rfc.number in numbers:
            rep.add(rfc.rel(rfc.path), f"RFC {rfc.number:04d} is also {numbers[rfc.number]}")
        numbers[rfc.number] = rfc.path.name
    for rfc in rfcs:
        check_rfc(rfc, rep)
    if base:
        check_against_base(root, rfcs, base, rep)
        check_silence(root, rfcs, base, rep)
    return rep


# --- the human view ------------------------------------------------------------


def cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", "<br>")


def rows_md(rfc: Rfc) -> str:
    data = rfc.rows()
    rows = data["decisions"]
    if not rows:
        return "_No decision rows yet._"
    extra = [k for r in rows for k in r if k not in ("id", "grade", "text", "paths", "from", "history")]
    extra = list(dict.fromkeys(extra))
    out = ["| # | Grade | Decision |" + "".join(f" {k} |" for k in extra), "| --- | --- | --- |" + " --- |" * len(extra)]
    for r in rows:
        text = str(r.get("text", ""))
        if r.get("paths"):
            text += " Governs: " + ", ".join(f"`{p}`" for p in r["paths"]) + "."
        if r.get("from"):
            text += f" Proposed by execution, phase log {r['from']}."
        for h in r.get("history", []):
            text += f" (Until {h.get('at')}, {h.get('field')} was {h.get('was')!s}: {h.get('why')})"
        grade = f"`{r['grade']}`" if r.get("grade") else ""
        out.append(f"| {cell(r.get('id'))} | {grade} | {cell(text)} |" + "".join(f" {cell(r.get(k, ''))} |" for k in extra))
    for d in data.get("declined", []):
        out.append(f"\nDeclined {d.get('from')} ({d.get('at')}): {d.get('why')}")
    return "\n".join(out)


def entry_md(e: dict[str, Any]) -> str:
    if "plan" in e:
        return f"**{e.get('n')}. Plan**{', by ' + str(e['by']) if e.get('by') else ''}: {e['plan']}"
    if "note" in e:
        return f"**{e.get('n')}.** {e['note']}" if not str(e["note"]).startswith(("#", "```", "|", "-")) else str(e["note"])
    head = f"**{e.get('n')}. Decision {e.get('decision')} ({e.get('grade')}), {e.get('action')}**"
    tags = ", ".join(str(e[k]) for k in ("class", "kind") if e.get(k))
    who = f", by {e['by']}" if e.get("by") else ""
    lines = [f"{head}{' — ' + tags if tags else ''}, attempt {e.get('attempt')}, {e.get('at')}{who}", "",
             f"- Claim: {e.get('claim')}", f"- Evidence: {e.get('evidence')}"]
    if e.get("proposal"):
        lines.append(f"- Proposal: {e['proposal']}")
    return "\n".join(lines)


def render(rfc: Rfc) -> str:
    text = rfc.design.read_text() if rfc.design.exists() else f"# RFC {rfc.number:04d}\n"
    table = rows_md(rfc)
    text = text.replace(POINTER, table) if POINTER in text else text.rstrip("\n") + "\n\n## Decisions\n\n" + table + "\n"
    for p in rfc.phases():
        entries = rfc.log(p)["entries"]
        drift = sum(1 for e in entries if e.get("class") == "drift")
        text = text.rstrip("\n") + f"\n\n## Phase {p} log\n\nDrift count: {drift}.\n\n" + "\n\n".join(entry_md(e) for e in entries) + "\n"
    return text
