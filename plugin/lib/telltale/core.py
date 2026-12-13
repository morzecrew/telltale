"""Specs and phase logs under .telltale/specs/, read and written by one set of rules.

    .telltale/specs/NNNN-slug/design.md        the prose; edited by hand
    .telltale/specs/NNNN-slug/decisions.yaml   the rows; written by `telltale row`
    .telltale/specs/NNNN-slug/phases/pN.yaml   phase N's log; written by `telltale log`
    .telltale/specs/NNNN-slug/phases/p0.yaml   the log outside any phase: an audit's findings, a fix's departures
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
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
AUDIT = 0  # the log outside any phase: what `telltale audit` finds, and what a fix made straight from an issue departs from
H1 = re.compile(r"^# (?:Spec|RFC) (\d{4})\s*(?:—|–|-|:)\s*(.+)$")
POINTER = "The decision rows are in [decisions.yaml](decisions.yaml)."


class TelltaleError(Exception):
    """A refusal: the message says what to do instead."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git(root: Path, *args: str) -> str | None:
    # A diff prints file content as git found it, which need not be UTF-8: a byte that is not becomes U+FFFD.
    try:
        out = subprocess.run(["git", "-C", str(root), *args], check=False, capture_output=True, encoding="utf-8",
                             errors="replace", timeout=30)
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


def specs_dir(root: Path) -> Path:
    return root / ".telltale" / "specs"


def slugify(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].strip("-") or "spec"


def row_id(value: Any) -> str:
    return str(value).strip().removeprefix("D-").removeprefix("d-")


def as_id(value: str) -> int | str:
    return int(value) if value.isdigit() else value


@dataclass
class Spec:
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

    def says_draft(self) -> bool:
        """Its Status line says Draft, or it has none."""
        return "draft" in self.status().lower() or not self.status()

    def is_draft(self) -> bool:
        """Draft until the Status line moves on or a phase is logged: a stale Status line never reopens a built spec."""
        return self.says_draft() and all(p == AUDIT for p in self.phases())

    def rows(self) -> dict[str, Any]:
        if not self.rows_file.exists():
            return {"spec": self.number, "decisions": []}
        data = yamlish.load(self.rows_file.read_text())
        data.setdefault("decisions", [])
        return data

    def save_rows(self, data: dict[str, Any]) -> None:
        self.rows_file.write_text(rows_header(self.number) + yamlish.dump(data))

    def phases(self) -> list[int]:
        d = self.path / "phases"
        if not d.is_dir():
            return []
        return sorted(int(m.group(1)) for p in d.iterdir() if (m := re.fullmatch(r"p(\d+)\.yaml", p.name)))

    def log(self, phase: int) -> dict[str, Any]:
        f = self.log_file(phase)
        if not f.exists():
            return {"spec": self.number, "phase": phase, "entries": []}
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
            data: dict[str, Any] = yamlish.load(text) if text.strip() else {"spec": self.number, "phase": phase}
            entries: list[Any] = data.get("entries") or []
            n = len(entries) + 1
            entry = {"n": n, **entry}
            if entries:
                out.write(yamlish.dump({"entries": [entry]}).split("\n", 1)[1])
            else:  # the first entry writes the whole file; a log written before headers keeps its bytes, so has none
                out.truncate(0)
                out.write(log_header(self.number, phase) + yamlish.dump({**data, "entries": [entry]}))
        return n

    def row(self, rid: str) -> dict[str, Any] | None:
        return next((r for r in self.rows()["decisions"] if row_id(r.get("id")) == row_id(rid)), None)


def rows_header(number: int) -> str:
    """The first lines of decisions.yaml, for an agent that meets the file without the plugin or its skills."""
    return (f"# telltale: the graded decision rows of spec {number:04d}. Written only by the telltale command\n"
            "# (telltale row add|grade|amend|decline, from the Claude Code plugin github.com/morzecrew/telltale);\n"
            "# never edit this file by hand. LOCKED: code that contradicts the row halts the builder, who\n"
            "# asks the owner. ASSUMED: depart if building proves it wrong, and log it. OPEN: decide, and log it.\n")


def log_header(number: int, phase: int) -> str:
    """The first lines of a phase log, for an agent that meets the file without the plugin or its skills."""
    if phase == AUDIT:
        return (f"# telltale: the log of spec {number:04d} outside any phase: rows the code contradicted when audited\n"
                "# (telltale audit), and what a fix made straight from an issue departed from. Written only by the telltale\n"
                "# command (telltale log add|note, telltale audit, from the Claude Code plugin github.com/morzecrew/telltale);\n"
                "# never edit this file by hand.\n")
    return (f"# telltale: the log of phase {phase} of spec {number:04d}: each departure, choice and close-out, in order.\n"
            "# Written only by the telltale command (telltale log plan|add|note, from the Claude Code plugin\n"
            "# github.com/morzecrew/telltale); never edit this file by hand.\n")


def all_specs(root: Path) -> list[Spec]:
    d = specs_dir(root)
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.iterdir()):
        m = re.match(r"^(\d{4})-", p.name)
        if p.is_dir() and m:
            out.append(Spec(root, p, int(m.group(1))))
    return out


def get_spec(root: Path, ref: str) -> Spec:
    m = re.fullmatch(r"(?:spec-?|rfc-?)?0*(\d{1,4})", ref.strip().lower())
    if not m:
        raise TelltaleError(f"{ref!r} is not a spec number (14, 0014 or spec-0014)")
    n = int(m.group(1))
    found = [r for r in all_specs(root) if r.number == n]
    if not found:
        raise TelltaleError(f"no spec {n:04d} under {specs_dir(root).relative_to(root)}/ (telltale list shows what there is)")
    if len(found) > 1:
        raise TelltaleError(f"two folders hold spec {n:04d}: " + ", ".join(r.path.name for r in found)
                            + ". A number names one spec: keep one folder and rename the other to a free number (telltale list)")
    return found[0]


# --- the active phase -----------------------------------------------------------
# Kept in the git directory: per worktree, never committed, nothing to ignore.


def state_dir(root: Path) -> Path:
    gd = git(root, "rev-parse", "--absolute-git-dir")
    return Path(gd.strip()) / "telltale" if gd else root / ".telltale" / ".state"


@dataclass
class Active:
    spec: int
    phase: int
    since: str
    base: str = ""  # the commit the phase started from, which its review diffs against


def active(root: Path) -> Active | None:
    f = state_dir(root) / "phase.yaml"
    if not f.exists():
        return None
    d = yamlish.load(f.read_text())
    return Active(int(d["spec"]), int(d["phase"]), str(d["since"]), str(d.get("base") or ""))


def start_phase(root: Path, spec: Spec, phase: int) -> Active:
    d = state_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    a = Active(spec.number, phase, now(), (git(root, "rev-parse", "HEAD") or "").strip())
    (d / "phase.yaml").write_text(yamlish.dump({"spec": a.spec, "phase": a.phase, "since": a.since, "base": a.base}))
    return a


def end_phase(root: Path) -> None:
    (state_dir(root) / "phase.yaml").unlink(missing_ok=True)


def resolve(root: Path, spec_ref: str | None, phase_ref: str | None) -> tuple[Spec, int]:
    """A spec and phase as given, or the active phase's when left out."""
    if spec_ref and phase_ref:
        return get_spec(root, spec_ref), parse_phase(phase_ref)
    a = active(root)
    if a is None or (spec_ref and get_spec(root, spec_ref).number != a.spec):
        raise TelltaleError("name the spec and phase (telltale log add 14 p2 ...), or start the phase first: telltale start 14 p2")
    return get_spec(root, str(a.spec)), parse_phase(phase_ref) if phase_ref else a.phase


def guard_rows(root: Path, spec: Spec, owner: bool = False) -> None:
    """A phase never edits its own spec; the owner may, to answer a halt without ending the phase."""
    a = active(root)
    if a and a.spec == spec.number and not owner:
        raise TelltaleError(f"phase {a.phase} of spec {spec.number:04d} is active, and a phase never edits its spec: the change is "
                            "an entry's --proposal. The owner can answer a halt while the phase stays active; anything else "
                            "waits for `telltale done`")


def has_plan(spec: Spec, phase: int) -> bool:
    return any("plan" in e for e in spec.log(phase)["entries"])


def has_review(spec: Spec, phase: int) -> bool:
    return any("review" in e for e in spec.log(phase)["entries"])


def audited(spec: Spec) -> str | None:
    """When the spec was last audited against the code, if ever."""
    return next((str(e.get("at")) for e in reversed(spec.log(AUDIT)["entries"]) if "audit" in e), None)


def review_packet(root: Path, base: str) -> str:
    """The change since `base` as one diff a reviewer reads: tracked files diffed, new files whole, .telltale/ left out."""
    text = git(root, "diff", base, "--", ".", ":(exclude).telltale") or ""
    for line in (git(root, "status", "--porcelain", "--untracked-files=all") or "").splitlines():
        rel = line[3:].strip('"')
        if not line.startswith("??") or rel.startswith(".telltale/"):
            continue
        try:
            lines = (root / rel).read_text().splitlines()
        except (OSError, UnicodeDecodeError):
            text += f"new file {rel} (not text)\n"
            continue
        text += f"diff --git a/{rel} b/{rel}\nnew file\n--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1,{len(lines)} @@\n"
        text += "".join(f"+{x}\n" for x in lines)
    return text


def other_change(root: Path, also: str) -> str:
    """A phase's change in another repository, REPO@COMMIT or REPO@A..B, as a diff whose paths start with REPO/."""
    rel, sep, rev = also.rpartition("@")
    if not sep or not rel or not rev:
        raise TelltaleError(f"--also {also!r}: write REPO@COMMIT or REPO@A..B, the other repository's path from this one's root")
    repo = other_repo(root, rel)
    prefix = (f"--src-prefix={rel.rstrip('/')}/", f"--dst-prefix={rel.rstrip('/')}/")
    out = git(repo, "diff", *prefix, rev) if ".." in rev else git(repo, "show", "--format=commit %H%n%n%B", *prefix, rev)
    if out is None:
        raise TelltaleError(f"--also: {rel} has no commit or range {rev}")
    return f"# the change in {rel} at {rev}; its paths start with {rel.rstrip('/')}/\n{out}"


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


def governing(root: Path, rel: str, under: bool = False) -> list[tuple[Spec, dict[str, Any]]]:
    """Every row, in every spec, whose paths match a file; with `under`, also any path beneath a directory."""
    inside = rel.rstrip("/") + "/"
    out = []
    for spec in all_specs(root):
        try:
            rows = spec.rows()["decisions"]
        except yamlish.YamlError:
            continue
        out += [(spec, r) for r in rows if r.get("paths")
                and any(glob_match(rel, g) or (under and g.lstrip("/").startswith(inside)) for g in r["paths"])]
    return out


def parse_phase(ref: str) -> int:
    """p1, p2, ...; p0 is the log outside any phase."""
    m = re.fullmatch(r"[pP]?(\d+)", ref.strip())
    if not m:
        raise TelltaleError(f"{ref!r} is not a phase (p1, p2, ...; p0 is the log outside any phase)")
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


def owner_needed(spec: Spec, row: dict[str, Any] | None, new_grade: str | None) -> bool:
    if row is None:  # a new row
        return new_grade == "LOCKED" and not spec.is_draft()
    return row.get("grade") == "LOCKED" or new_grade == "LOCKED"


def leaning(lean: str | None, options: list[str] | None) -> dict[str, Any]:
    """The options a choice had and the one its writer leans to: what lets the owner flip it later without the conversation."""
    opts = [o.strip() for o in options or []]
    if any(not o for o in opts):
        raise TelltaleError("an --option is one line: the alternative, and what it would cost")
    out: dict[str, Any] = {"options": opts} if opts else {}
    if lean is not None:
        if not lean.strip():
            raise TelltaleError("--lean names the option you would take")
        if not opts:
            raise TelltaleError("a lean is a choice among options: name each with --option")
        out["lean"] = lean.strip()
    return out


SETTLED = "options and a lean belong to an OPEN row: drop --option and --lean, and state the settled value in the row's --text"


def add_row(spec: Spec, grade: str, text: str, paths: list[str], source: str | None, owner: bool,
            lean: str | None = None, options: list[str] | None = None) -> str:
    grade = grade.upper()
    if grade not in GRADES:
        raise TelltaleError(f"grade is one of {', '.join(GRADES)}")
    if not text.strip():
        raise TelltaleError("a row needs its --text: the decision, self-contained, with the reason that carries it")
    choice = leaning(lean, options)
    if choice and grade != "OPEN":
        raise TelltaleError(SETTLED)
    if owner_needed(spec, None, grade) and not owner:
        raise TelltaleError(f"spec {spec.number:04d} is past Draft (its Status line, or a logged phase, says so): a new LOCKED row is the owner's act. Propose it in the phase log, or ask the owner")
    data = spec.rows()
    if source:
        proposal(spec, source)
        taken = answered(spec)
        if source in taken:
            raise TelltaleError(f"{source} is already answered by {taken[source]}; nothing to do (telltale pending {spec.number} lists what is open)")
    numeric = [int(row_id(r.get("id"))) for r in data["decisions"] if row_id(r.get("id")).isdigit()]
    rid = (max(numeric) if numeric else 0) + 1
    row: dict[str, Any] = {"id": rid, "grade": grade, "text": text.strip()}
    if paths:
        row["paths"] = paths
    row.update(choice)
    if source:
        row["from"] = source
    data["decisions"].append(row)
    spec.save_rows(data)
    return str(rid)


def change_row(spec: Spec, rid: str, why: str, owner: bool, grade: str | None = None, text: str | None = None,
               paths: list[str] | None = None, lean: str | None = None, options: list[str] | None = None,
               source: str | None = None) -> None:
    """Change a row with history saying why. Grading an OPEN row settles it: its options and lean go to the history.

    `source` names the entry whose proposal the change answers, as `--from` does for a new row.
    """
    data = spec.rows()
    row = next((r for r in data["decisions"] if row_id(r.get("id")) == row_id(rid)), None)
    if row is None:
        raise TelltaleError(f"spec {spec.number:04d} has no row {rid} (telltale show {spec.number} lists its rows)")
    if not why.strip():
        raise TelltaleError("say why: --why is what a later reader has instead of the conversation")
    if grade is not None:
        grade = grade.upper()
        if grade not in GRADES:
            raise TelltaleError(f"grade is one of {', '.join(GRADES)}")
    target = grade or str(row.get("grade", ""))
    choice = None
    if lean is not None or options is not None:
        if target != "OPEN":
            raise TelltaleError(SETTLED)
        choice = leaning(lean if lean is not None else row.get("lean"), options if options is not None else row.get("options"))
    if owner_needed(spec, row, grade) and not owner:
        raise TelltaleError(f"row {rid} is or becomes LOCKED: changing it is the owner's act. Log a halted entry and ask the owner")
    if source:
        proposal(spec, source)
        taken = answered(spec)
        if source in taken:
            raise TelltaleError(f"{source} is already answered by {taken[source]}; nothing to do (telltale pending {spec.number} lists what is open)")
    stamp = now()
    history = row.setdefault("history", [])

    def put(name: str, value: Any) -> None:
        if value == row.get(name):
            return
        history.append({"at": stamp, "field": name, "was": row.get(name, [] if name in ("paths", "options") else ""), "why": why.strip(),
                        **({"from": source} if source else {})})
        if value is None:
            row.pop(name)
        else:
            row[name] = value

    for name, value in (("grade", grade), ("text", text), ("paths", paths)):
        if value is not None:
            put(name, value)
    if target != "OPEN" or choice is not None:
        put("options", (choice or {}).get("options"))
        put("lean", (choice or {}).get("lean"))
    if not history:
        del row["history"]
    spec.save_rows(data)


def decline(spec: Spec, source: str, why: str) -> None:
    declinable(spec, source)
    taken = answered(spec)
    if source in taken:
        raise TelltaleError(f"{source} is already answered by {taken[source]}; nothing to do (telltale pending {spec.number} lists what is open)")
    if not why.strip():
        raise TelltaleError("say why the proposal is declined; that sentence is what stops it being proposed again")
    data = spec.rows()
    data.setdefault("declined", []).append({"from": source, "at": now(), "why": why.strip()})
    spec.save_rows(data)


# --- logs ----------------------------------------------------------------------


def entry_at(spec: Spec, source: str) -> dict[str, Any]:
    m = FROM.match(source)
    if not m:
        raise TelltaleError(f"{source!r} is not an entry handle; write pN#K, phase N's entry K")
    entries = spec.log(int(m.group(1)))["entries"]
    k = int(m.group(2))
    if not 1 <= k <= len(entries):
        raise TelltaleError(f"phase {m.group(1)}'s log has no entry {k} (telltale show {spec.number} p{m.group(1)} lists its entries)")
    return entries[k - 1]


def proposal(spec: Spec, source: str) -> dict[str, Any]:
    entry = entry_at(spec, source)
    if not entry.get("proposal"):
        raise TelltaleError(f"{source} proposes no row: --from names an entry logged with a --proposal (telltale pending {spec.number} lists them)")
    return entry


def declinable(spec: Spec, source: str) -> dict[str, Any]:
    """A proposal, or a choice made on the owner's behalf: declining one says the row stands as written."""
    entry = entry_at(spec, source)
    if not entry.get("proposal") and ("decision" not in entry or entry.get("kind") == "resolved"):
        raise TelltaleError(f"{source} neither proposes a row nor chose anything: a decline names a proposal or a choice "
                            f"(telltale pending {spec.number} lists them)")
    return entry


def answered(spec: Spec) -> dict[str, str]:
    """Entry handle -> what answered it (a row, or a decline)."""
    data = spec.rows()
    out = {}
    for r in data["decisions"]:
        if r.get("from"):
            out[str(r["from"])] = f"row {r.get('id')}"
        for h in r.get("history", []):
            if h.get("from"):
                out[str(h["from"])] = f"an amendment of row {r.get('id')}"
    for d in data.get("declined", []):
        out[str(d.get("from"))] = "a decline"
    return out


PROPOSED = re.compile(r"^(LOCKED|ASSUMED|OPEN):\s*(.*)$", re.DOTALL)


def proposed_row(text: str) -> tuple[str | None, str]:
    """A proposal's grade, when it starts with one ("ASSUMED: ..."), and the row's text."""
    m = PROPOSED.match(text.strip())
    return (m.group(1), m.group(2).strip()) if m else (None, text.strip())


def pending(spec: Spec) -> list[tuple[str, dict[str, Any]]]:
    taken = answered(spec)
    out = []
    for p in spec.phases():
        for e in spec.log(p)["entries"]:
            handle = f"p{p}#{e.get('n')}"
            if e.get("proposal") and handle not in taken:
                out.append((handle, e))
    return out


EVIDENCE = re.compile(r"^(?P<path>[^\s:`]+?)(?::(?P<a>\d+)(?:-(?P<b>\d+))?)?$")
OTHER = re.compile(r"^(?P<repo>[^\s@`]+)@(?P<rev>[^\s:`]+):(?P<path>[^\s:`]+?)(?::(?P<a>\d+)(?:-(?P<b>\d+))?)?$")
SHA = re.compile(r"^[0-9a-f]{7,40}$")


def outside(root: Path, rel: str) -> bool:
    try:
        (root / rel).resolve().relative_to(root.resolve())
        return False
    except ValueError:
        return True


def other_repo(root: Path, rel: str) -> Path:
    """Another repository named by its path from this one's root, such as ../other."""
    repo = root / rel
    top = git(repo, "rev-parse", "--show-toplevel") if repo.is_dir() else None
    if top is None or Path(top.strip()).resolve() != repo.resolve():
        raise TelltaleError(f"{rel} is not a git repository's top level (give its path from this repository's root, "
                            "such as ../other)")
    return repo


def lines_problem(name: str, text: str, a: str | None, b: str | None) -> str | None:
    if not a:
        return None
    count, first, last = len(text.splitlines()), int(a), int(b or a)
    return None if 1 <= first <= last <= count else f"{name} has {count} lines; {first}-{last} is outside it"


def other_evidence_problem(root: Path, m: re.Match[str]) -> str | None:
    """REPO@COMMIT:path[:line[-line]]: a file in another repository, pinned to a commit so its lines stay put."""
    rel, rev, path = m.group("repo"), m.group("rev"), m.group("path")
    if not SHA.match(rev):
        return f"{rev} is not a commit: write its hash (7 to 40 hex digits), which never moves, as in {rel}@1a2b3c4:{path}"
    try:
        repo = other_repo(root, rel)
    except TelltaleError as e:
        return str(e)
    kind = (git(repo, "cat-file", "-t", f"{rev}:{path}") or "").strip()
    if not kind:
        return f"{rel} has no {path} at {rev}"
    if m.group("a") and kind != "blob":
        return f"{path} is a directory; a line needs a file"
    return lines_problem(f"{path} at {rev}", git(repo, "show", f"{rev}:{path}") or "", m.group("a"), m.group("b"))


def evidence_problem(root: Path, evidence: str) -> str | None:
    """None when someone else can locate it: a path[:line[-line]] in the tree, the same in another repository pinned to a
    commit (../other@1a2b3c4:path:line), or a `command` with output."""
    ev = evidence.strip()
    if ev.startswith("`"):
        return None if re.match(r"^`[^`]+`", ev) else "a command is written in backticks, with its output after it"
    o = OTHER.match(ev)
    if o and outside(root, o.group("repo")):
        return other_evidence_problem(root, o)
    m = EVIDENCE.match(ev)
    if not m:
        if re.search(r"\s", ev):
            return f"{ev[:60]!r} has spaces: a command goes in backticks with its output after it (`grep -n x f.py` 12: x), a path has none"
        return "evidence is a path, path:line, path:start-end, ../other@COMMIT:path:line, or a `command` and its output"
    p = root / m.group("path")
    if outside(root, m.group("path")):
        return (f"{m.group('path')} is outside this repository. A file in another repository is cited pinned to a commit: "
                "../other@COMMIT:path:line")
    if not p.exists():
        name = Path(m.group("path")).name
        near = [f for f in (git(root, "ls-files") or "").splitlines() if Path(f).name == name][:3]
        return f"{m.group('path')} does not exist" + (f"; did you mean {' or '.join(near)}?" if near else "")
    if m.group("a") and p.is_dir():
        return f"{m.group('path')} is a directory; a line needs a file"
    return lines_problem(m.group("path"), "" if p.is_dir() else p.read_text(errors="replace"), m.group("a"), m.group("b"))


def writer(by: str | None) -> dict[str, str]:
    if by is None:
        return {}
    if not by.strip() or "\n" in by:
        raise TelltaleError("--by is one word naming the writer, such as the subagent's id")
    return {"by": by.strip()}


def add_entry(spec: Spec, phase: int, decision: str, claim: str, evidence: str, cls: str | None, kind: str | None,
              proposal_text: str | None, attempt: int, action: str | None, by: str | None = None,
              options: list[str] | None = None, lean: str | None = None) -> tuple[int, dict[str, Any]]:
    unlisted = decision.strip().lower() in ("unlisted", "none", "-")
    choice = leaning(lean, options)
    if choice and kind == "resolved":
        raise TelltaleError("a close-out chose nothing: it takes no --option or --lean")
    if kind and kind not in KINDS:
        raise TelltaleError(f"--kind is one of {', '.join(KINDS)}")
    problems = []  # every one at once, so a refused entry is fixed in one more try
    row = None if unlisted else spec.row(decision)
    if not unlisted and row is None:
        problems.append(f"spec {spec.number:04d} has no row {decision}. If no row covers this, it is --decision unlisted with a --proposal")
    grade = "UNLISTED" if unlisted or row is None else str(row.get("grade") or "LOCKED")  # an ungraded row is treated as LOCKED
    legal: set[str] = set()
    if kind == "resolved":
        if cls:
            problems.append("a close-out (--kind resolved) takes no --class: nothing diverged, so there is nothing to classify")
        legal = {"decided", "departed"}
        action = action or "decided"
    elif kind == "blocked":
        legal, action = {"halted"}, action or "halted"
    elif cls not in CLASSES:
        problems.append(f"--class is one of {', '.join(CLASSES)}, on every entry but a --kind close-out: could this have been "
                        "known before code existed?")
    else:
        legal = {ACTION_BY_GRADE[grade]}
        action = action or ACTION_BY_GRADE[grade]
    if legal and action not in legal:
        problems.append(f"a {grade} row allows {' or '.join(sorted(legal))}, not {action}: drop --action, which the grade sets")
    if unlisted and not (proposal_text or "").strip():
        problems.append("an unlisted decision owes a row: give --proposal, written as the row would read")
    if not claim.strip():
        problems.append("--claim: one sentence, what reality says that the decision does not")
    problem = evidence_problem(spec.root, evidence)
    if problem:
        problems.append(f"--evidence: {problem}. A claim nobody can locate is discarded")
    if attempt < 1:
        problems.append("--attempt counts from 1")
    if problems:
        raise TelltaleError(problems[0] if len(problems) == 1 else
                            "nothing was logged; fix each of these and run it again:\n" + "\n".join(f"- {p}" for p in problems))
    who = writer(by)
    entry: dict[str, Any] = {"decision": "unlisted" if unlisted else as_id(row_id(decision)), "grade": grade}
    if cls:
        entry["class"] = cls
    if kind:
        entry["kind"] = kind
    entry.update({"at": now(), "attempt": attempt, "claim": claim.strip(), "evidence": evidence.strip(), "action": action})
    if proposal_text and proposal_text.strip():
        entry["proposal"] = proposal_text.strip()
    entry.update(choice)
    entry.update(who)
    n = spec.append_entry(phase, entry)
    return n, entry


def choices(spec: Spec, phase: int) -> list[tuple[str, dict[str, Any]]]:
    """The entries where the writer chose on the owner's behalf: what it decided or departed to, and halts offering options.

    Left out once the owner has settled it: a row, an amendment or a decline answered its proposal, or its row has
    changed since, either way. A migrated log's entries came before the command, and are left out too.
    """
    log = spec.log(phase)
    if log.get("migrated_from"):
        return []
    taken = answered(spec)
    rows = {row_id(r.get("id")): r for r in spec.rows()["decisions"]}

    def settled(handle: str, e: dict[str, Any]) -> bool:
        history = (rows.get(row_id(e["decision"])) or {}).get("history", [])
        return handle in taken or any(str(h.get("at", "")) >= str(e.get("at", "")) for h in history)

    return [(f"p{phase}#{e.get('n')}", e) for e in log["entries"]
            if "decision" in e and e.get("kind") != "resolved" and (e.get("action") in ("decided", "departed") or e.get("options"))
            and not settled(f"p{phase}#{e.get('n')}", e)]


def code_moved(root: Path, specs: list[Spec]) -> dict[int, int]:
    """Per spec, the commits since its folder last changed that touched files its LOCKED rows govern: code changed
    outside any phase of it, which `telltale audit` checks. A spec whose folder no commit holds is left out.
    """
    globs = {s.number: [g for r in s.rows()["decisions"] if r.get("grade") == "LOCKED" for g in r.get("paths") or []] for s in specs}
    folders = {s.number: s.rel(s.path) + "/" for s in specs if globs[s.number]}
    if not folders:
        return {}
    # ponytail: reads the whole history's file names once; pass --since a release if a large repository makes it slow
    out = git(root, "log", "--format=%x00", "--name-only") or ""
    counting = dict.fromkeys(folders, 0)
    found: dict[int, int] = {}
    for commit in out.split("\0")[1:]:
        files = [f for f in commit.splitlines() if f]
        for n in list(counting):
            if any(f.startswith(folders[n]) for f in files):
                found[n] = counting.pop(n)
            elif any(glob_match(f, g) for f in files for g in globs[n]):
                counting[n] += 1
        if not counting:
            break
    return {n: c for n, c in found.items() if c}


def add_note(spec: Spec, phase: int, text: str, by: str | None = None, key: str = "note") -> int:
    if not text.strip():
        raise TelltaleError(f"a {key} needs text: say what it records, in one or more sentences")
    return spec.append_entry(phase, {"at": now(), key: text.strip(), **writer(by)})


# --- checks --------------------------------------------------------------------


@dataclass
class Report:
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    hand_edited: list[str] = field(default_factory=list)

    def add(self, where: str, what: str, *, fix_named: bool = False) -> None:
        self.problems.append(f"PROBLEM {where}: {what}")
        if where.endswith(".yaml") and not fix_named and where not in self.hand_edited:
            self.hand_edited.append(where)

    def lines(self) -> list[str]:
        """The problems, then how to undo a hand edit behind a problem in a file the telltale command writes."""
        if not self.hand_edited:
            return self.problems
        return [*self.problems, (f"HINT the telltale command writes {', '.join(self.hand_edited)}: if a hand edit caused a "
                                 "problem above, undo it (git checkout -- FILE, or from the commit before it) and make the "
                                 "change with the command (telltale --help)")]


def check_rows(spec: Spec, rep: Report) -> dict[str, Any] | None:
    where = spec.rel(spec.rows_file)
    try:
        data = spec.rows()
    except yamlish.YamlError as e:
        rep.add(where, f"does not parse: {e}")
        return None
    if data.get("spec") != spec.number:
        rep.add(where, f"spec: is {data.get('spec')!r}, the folder says {spec.number}")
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
        problem = choice_problem(r)
        if problem:
            rep.add(where, f"row {rid}: {problem}")
        elif ("options" in r or "lean" in r) and g != "OPEN":
            rep.add(where, f"row {rid} is {g} and still carries options or a lean; {SETTLED}")
    amended = [h["from"] for r in data["decisions"] for h in r.get("history", []) if h.get("from")]
    sources = [(proposal, src) for src in [r["from"] for r in data["decisions"] if r.get("from")] + amended]
    for find, src in sources + [(declinable, d.get("from")) for d in data.get("declined", [])]:
        try:
            find(spec, str(src))
        except TelltaleError as e:
            rep.add(where, f"{src}: {e}")
    return data


def choice_problem(item: dict[str, Any]) -> str | None:
    opts = item.get("options")
    if opts is not None and not (isinstance(opts, list) and opts and all(isinstance(o, str) and o.strip() for o in opts)):
        return "options is a list of one-line alternatives"
    if "lean" in item and not (isinstance(item["lean"], str) and item["lean"].strip() and opts):
        return "a lean is one line, and leans among options"
    return None


def check_log(spec: Spec, phase: int, rows: dict[str, Any] | None, rep: Report) -> None:
    f = spec.log_file(phase)
    where = spec.rel(f)
    try:
        data = spec.log(phase)
    except yamlish.YamlError as e:
        rep.add(where, f"does not parse: {e}")
        return
    if data.get("spec") != spec.number or data.get("phase") != phase:
        rep.add(where, f"names spec {data.get('spec')!r} phase {data.get('phase')!r}; the path says {spec.number} phase {phase}")
    migrated = bool(data.get("migrated_from"))
    by_id = {row_id(r.get("id")): r for r in (rows or {}).get("decisions", [])}
    for i, e in enumerate(data["entries"], 1):
        at = f"{where}#{i}"
        if e.get("n") != i:
            rep.add(at, f"entry numbers run 1, 2, 3 in order; found {e.get('n')!r}")
        if "note" in e or "plan" in e or "review" in e or "audit" in e:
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
        problem = choice_problem(e)
        if problem:
            rep.add(at, problem)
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
                rep.add(at, f"cites row {e['decision']}, which spec {spec.number:04d} does not have")
            elif row.get("grade") and grade not in grades_at(row, str(e["at"])):
                rep.add(at, f"row {e['decision']} was {' or '.join(sorted(grades_at(row, str(e['at']))))} at {e['at']}, the entry says {grade}")


def check_design(spec: Spec, rows: dict[str, Any] | None, rep: Report) -> None:
    where = spec.rel(spec.design)
    if not spec.design.exists():
        rep.add(spec.rel(spec.path), "has no design.md")
        return
    text = spec.design.read_text()
    m = H1.match(text.split("\n", 1)[0])
    if not m:
        rep.add(where, "the first line is '# Spec NNNN — Title' (or '# RFC NNNN — Title')")
    elif int(m.group(1)) != spec.number:
        rep.add(where, f"the title says spec {m.group(1)}, the folder says {spec.number:04d}")
    if rows and rows["decisions"] and "decisions.yaml" not in text:
        rep.add(where, f"never mentions decisions.yaml; a reader of the prose would not find the rows. Put '{POINTER}' where the decisions go")
    if re.search(r"^\|\s*#\s*\|.*\b(Grade|State)\b", text, re.MULTILINE | re.IGNORECASE):
        rep.add(where, "holds a decision table; rows live in decisions.yaml (telltale row add), one place only")


def check_spec(spec: Spec, rep: Report) -> None:
    rows = check_rows(spec, rep)
    check_design(spec, rows, rep)
    for p in spec.phases():
        check_log(spec, p, rows, rep)


def show_at(root: Path, ref: str, rel: str) -> str | None:
    return git(root, "show", f"{ref}:{rel}")


def check_against_base(root: Path, specs: list[Spec], base: str, rep: Report) -> None:
    """What may only grow: entries, rows and declines; a row changes only with history saying why."""
    for spec in specs:
        for p in spec.phases():
            rel = spec.rel(spec.log_file(p))
            old = show_at(root, base, rel)
            if old is not None and not spec.log_file(p).read_text().startswith(old):
                rep.add(rel, f"changed what {base} already held; a log only grows at its end")
        rel = spec.rel(spec.rows_file)
        old = show_at(root, base, rel)
        if old is None or not spec.rows_file.exists():
            continue
        try:
            before, after = yamlish.load(old), spec.rows()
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
            for name in ("grade", "text", "paths", "options", "lean"):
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


def check_silence(root: Path, specs: list[Spec], base: str, rep: Report, only: set[str] | None = None) -> None:
    """A LOCKED row whose paths the branch touched owes an entry on the branch: a halt, a departure or a close-out.

    `only` narrows the files to those one writer edited, so a subagent answers for its own changes.
    """
    files = [f for f in changed_files(root, base) if not f.startswith(".telltale/") and (only is None or f in only)]
    for spec in specs:
        locked = [r for r in spec.rows()["decisions"] if r.get("grade") == "LOCKED" and r.get("paths")]
        if not locked:
            continue
        cited: set[str] = set()
        for p in spec.phases():
            old = show_at(root, base, spec.rel(spec.log_file(p)))
            n_old = len(yamlish.load(old)["entries"]) if old else 0
            for e in spec.log(p)["entries"][n_old:]:
                if "decision" in e:
                    cited.add(row_id(e["decision"]))
        for r in locked:
            hit = [f for f in files if any(glob_match(f, g) for g in r["paths"])]
            if hit and row_id(r["id"]) not in cited:
                rep.add(spec.rel(spec.rows_file), f"LOCKED row {r['id']} governs {hit[0]}{' and more' if len(hit) > 1 else ''}, which this branch changed, and no entry on the branch cites it. Log a halt, a departure, or a close-out (--kind resolved), in the phase or, outside any phase, in p0", fix_named=True)


def merge_base(root: Path) -> str | None:
    for ref in ("origin/HEAD", "origin/main", "origin/master", "main", "master"):
        mb = git(root, "merge-base", "HEAD", ref)
        if mb:
            return mb.strip()
    return None


def check(root: Path, only: list[Spec] | None = None, base: str | None = None) -> Report:
    rep = Report()
    specs = only if only is not None else all_specs(root)
    numbers: dict[int, str] = {}
    for spec in all_specs(root):
        if spec.number in numbers:
            rep.add(spec.rel(spec.path), f"spec {spec.number:04d} is also {numbers[spec.number]}")
        numbers[spec.number] = spec.path.name
    for spec in specs:
        check_spec(spec, rep)
    if base:
        check_against_base(root, specs, base, rep)
        check_silence(root, specs, base, rep)
    return rep


# --- the human view ------------------------------------------------------------


def cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", "<br>")


def rows_md(spec: Spec) -> str:
    data = spec.rows()
    rows = data["decisions"]
    if not rows:
        return "_No decision rows yet._"
    extra = [k for r in rows for k in r if k not in ("id", "grade", "text", "paths", "options", "lean", "from", "history")]
    extra = list(dict.fromkeys(extra))
    out = ["| # | Grade | Decision |" + "".join(f" {k} |" for k in extra), "| --- | --- | --- |" + " --- |" * len(extra)]
    for r in rows:
        text = str(r.get("text", ""))
        if r.get("paths"):
            text += " Governs: " + ", ".join(f"`{p}`" for p in r["paths"]) + "."
        if r.get("options"):
            text += " Options: " + "; ".join(map(str, r["options"])) + "."
        if r.get("lean"):
            text += f" The author leans to: {r['lean']}."
        if r.get("from"):
            text += f" Proposed by execution, phase log {r['from']}."
        for h in r.get("history", []):
            answering = f", answering {h['from']}" if h.get("from") else ""
            text += f" (Until {h.get('at')}, {h.get('field')} was {h.get('was')!s}{answering}: {h.get('why')})"
        grade = f"`{r['grade']}`" if r.get("grade") else ""
        out.append(f"| {cell(r.get('id'))} | {grade} | {cell(text)} |" + "".join(f" {cell(r.get(k, ''))} |" for k in extra))
    for d in data.get("declined", []):
        out.append(f"\nDeclined {d.get('from')} ({d.get('at')}): {d.get('why')}")
    return "\n".join(out)


def entry_md(e: dict[str, Any]) -> str:
    if "plan" in e:
        return f"**{e.get('n')}. Plan**{', by ' + str(e['by']) if e.get('by') else ''}: {e['plan']}"
    if "review" in e:
        return f"**{e.get('n')}. Review**: {e['review']}"
    if "audit" in e:
        return f"**{e.get('n')}. Audit**, {e.get('at')}: {e['audit']}"
    if "note" in e:
        return f"**{e.get('n')}.** {e['note']}" if not str(e["note"]).startswith(("#", "```", "|", "-")) else str(e["note"])
    head = f"**{e.get('n')}. Decision {e.get('decision')} ({e.get('grade')}), {e.get('action')}**"
    tags = ", ".join(str(e[k]) for k in ("class", "kind") if e.get(k))
    who = f", by {e['by']}" if e.get("by") else ""
    lines = [f"{head}{' — ' + tags if tags else ''}, attempt {e.get('attempt')}, {e.get('at')}{who}", "",
             f"- Claim: {e.get('claim')}", f"- Evidence: {e.get('evidence')}"]
    if e.get("proposal"):
        lines.append(f"- Proposal: {e['proposal']}")
    if e.get("options"):
        lines.append("- Options: " + "; ".join(map(str, e["options"])))
    if e.get("lean"):
        lines.append(f"- Lean: {e['lean']}")
    return "\n".join(lines)


def render(spec: Spec) -> str:
    text = spec.design.read_text() if spec.design.exists() else f"# Spec {spec.number:04d}\n"
    table = rows_md(spec)
    text = text.replace(POINTER, table) if POINTER in text else text.rstrip("\n") + "\n\n## Decisions\n\n" + table + "\n"
    for p in spec.phases():
        entries = spec.log(p)["entries"]
        drift = sum(1 for e in entries if e.get("class") == "drift")
        title = "Outside any phase (p0)" if p == AUDIT else f"Phase {p} log"
        text = text.rstrip("\n") + f"\n\n## {title}\n\nDrift count: {drift}.\n\n" + "\n\n".join(entry_md(e) for e in entries) + "\n"
    return text
