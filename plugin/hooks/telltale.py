#!/usr/bin/env python3
"""telltale's Claude Code hooks.

  telltale.py session-start   SessionStart: one line saying where the specs are and how to write them
  telltale.py pre-edit        PreToolUse on Edit|Write|MultiEdit|NotebookEdit: refuse hand edits to
                              .telltale/**/*.yaml, and to the Markdown logs `telltale migrate` kept as
                              written (.telltale/logs/, a spec's logs/); during an active phase, refuse code edits until the
                              plan is logged and edits to the phase's own design.md; otherwise, the
                              first time a session or subagent edits a file a row governs, put the row
                              in front of it
  telltale.py pre-bash        PreToolUse on Bash: `telltale ... --owner`, the owner's own switch, goes to the
                              permission prompt where a person answers it, and is refused elsewhere; note
                              when the command starts
  telltale.py post-bash       PostToolUse and PostToolUseFailure on Bash: the files the command wrote get what an edit gets
                              (row context, the touch record), and code written before the plan is
                              sent back
  telltale.py post-edit       PostToolUse on Edit|Write|MultiEdit|NotebookEdit: check a design.md as it
                              is written; during an active phase, note which agent edited which file
  telltale.py subagent-start  SubagentStart: give a subagent the active phase's rows and how to log
  telltale.py subagent-stop   SubagentStop: the files this subagent edited answer to the silence check;
                              block its stop once with what failed
  telltale.py stop            Stop: check every spec the branch changed, append-only and silence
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
MIGRATED_LOG = re.compile(r"^\.telltale/(?:specs/[^/]+/)?logs/")
OWNER = re.compile(r"\btelltale\b[^\n;&|]*\s--owner\b")
READ_ONLY_AGENTS = {"Explore", "Plan", "claude-code-guide", "statusline-setup", "web-fetch"}
# The modes in which a hook's "ask" reaches a person: auto mode sends it to the prompt, not the classifier. Elsewhere
# (bypassPermissions, dontAsk, a mode this list does not know) nobody is asked, so --owner stays refused.
PROMPTED = {"default", "manual", "acceptEdits", "plan", "auto"}
RULES = ("When reality contradicts a row: LOCKED, log a halt and stop; ASSUMED, log the departure and carry on; OPEN, "
         "take its lean if it has one and log the decision. A choice no row covers is --decision unlisted with --proposal "
         "(the row, value stated). Name what you passed over with --option (repeat it) and your pick with --lean, so the "
         "owner can flip the choice later; on a halt they are the owner's menu. Short of a halt, pick, log and carry on "
         "rather than stop to ask. Log before acting.")


def lean_of(r: dict[str, Any]) -> str:
    return f" Lean: {str(r['lean']).strip()[:200]}." if r.get("lean") and r.get("grade") == "OPEN" else ""


def agent_of(event: dict[str, Any]) -> str:
    return str(event.get("agent_id") or "main")


def context(event_name: str, text: str) -> int:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event_name, "additionalContext": text}}))
    return 0


def first_seen(root: Path, event: dict[str, Any], keys: list[str]) -> list[str]:
    """The keys this session and agent have not been shown yet; records them as shown."""
    f = core.state_dir(root) / "seen.json"
    session = str(event.get("session_id") or "")
    try:
        data = json.loads(f.read_text()) if f.exists() else {}
    except json.JSONDecodeError:
        data = {}
    if data.get("session") != session:
        data = {"session": session, "keys": []}
    prefix = agent_of(event) + ":"
    fresh = [k for k in keys if prefix + k not in data["keys"]]
    if fresh:
        data["keys"] += [prefix + k for k in fresh]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data))
    return fresh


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


def decide(decision: str, reason: str) -> int:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                             "permissionDecisionReason": reason}}))
    return 0


def deny(reason: str) -> int:
    return decide("deny", reason)


def session_start(event: dict[str, Any], root: Path) -> int:
    specs = core.all_specs(root)
    if not specs:
        return 0
    act = core.active(root)
    if act:
        print(f"telltale: phase {act.phase} of spec {act.spec:04d} is active (telltale status).")
    print(f"This repository keeps {len(specs)} spec(s) in .telltale/specs/NNNN-slug/: design.md (prose), "
          "decisions.yaml (graded rows), phases/pN.yaml (phase logs). Read with `telltale list`, "
          "`telltale show NNNN`, and `telltale rows PATH` for the rows over a file; write rows and log entries only "
          "with `telltale row ...` and `telltale log ...`"
          f" (the command is {BIN} if `telltale` is not on PATH).")
    return 0


def pre_edit(event: dict[str, Any], root: Path) -> int:
    rel = rel_path(event, root)
    if not rel:
        return 0
    if rel.startswith(".telltale/") and rel.endswith((".yaml", ".yml")):
        what = "a phase log: telltale log add / telltale log note" if "/phases/" in rel else "the rows: telltale row add / grade / amend / decline"
        return deny(f"{rel} is written only by the telltale command, so it stays valid and append-only. For {what} "
                    "(telltale --help lists every verb).")
    if MIGRATED_LOG.match(rel):
        return deny(f"{rel} is a log telltale migrate kept as written, for the rows and code that cite it; it never "
                    "changes and none is added beside it. Log new work in a phase of the spec it builds: telltale start "
                    "NNNN pN, then telltale log plan / add / note.")
    act = core.active(root)
    if act:
        spec = core.get_spec(root, str(act.spec))
        if rel == spec.rel(spec.design):
            return deny(f"phase {act.phase} of spec {spec.number:04d} is active, and a phase never edits its spec: what the "
                        "design gets wrong goes in an entry's --proposal. `telltale done` ends the phase.")
        if not rel.startswith(".telltale/") and not core.has_plan(spec, act.phase):
            return deny(f"phase {act.phase} of spec {spec.number:04d} is active and has no plan yet. Log it first: "
                        'telltale log plan "..." with the files you will touch, the row behind each non-trivial choice, '
                        "and the decisions the spec does not settle.")
    shown = row_context(root, event, [rel], act)
    return context("PreToolUse", shown) if shown else 0


def row_context(root: Path, event: dict[str, Any], rels: list[str], act: core.Active | None) -> str:
    """The rows governing these files that this session and agent have not been shown yet."""
    keys: dict[str, tuple[core.Spec, dict[str, Any], str]] = {}
    for rel in rels:
        for spec, r in core.governing(root, rel):
            keys.setdefault(f"{spec.number}#{r.get('id')}", (spec, r, rel))
    fresh = first_seen(root, event, list(keys)) if keys else []
    if not fresh:
        return ""
    phase = f"p{act.phase}" if act else "pN"
    lines = [f"telltale: {', '.join(rels[:5])} {'is' if len(rels) == 1 else 'are'} governed by:"]
    for k in fresh:
        spec, r, rel = keys[k]
        text = str(r.get("text", "")).strip()
        lines.append(f"- Spec {spec.number:04d} row {r.get('id')} ({r.get('grade') or 'LOCKED'}), over {rel}: {text[:600]}{lean_of(r)}")
    lines.append(f"{RULES} (telltale log add {keys[fresh[0]][0].number} {phase} --decision ROW ...)")
    return "\n".join(lines)


def bash_mark(root: Path, event: dict[str, Any]) -> Path:
    return core.state_dir(root) / "bash" / re.sub(r"[^A-Za-z0-9_-]", "_", str(event.get("tool_use_id") or agent_of(event)))


def pre_bash(event: dict[str, Any], root: Path) -> int:
    command = str((event.get("tool_input") or {}).get("command", ""))
    if OWNER.search(command):
        if str(event.get("permission_mode") or "") in PROMPTED:
            return decide("ask", "telltale: --owner changes a LOCKED row, or a spec during its phase: the owner's act. "
                                 "Approve only as the owner, having read the command; approving is that act.")
        return deny("--owner marks a change to a LOCKED row, which is the owner's act. Log the conflict "
                    "(telltale log add ... with the row; LOCKED means halted) and ask the owner to run it themselves.")
    if core.specs_dir(root).is_dir():  # post-bash reads which files this command wrote: shell redirections pass no Edit hook
        mark = bash_mark(root, event)
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text("")
    return 0


def post_bash(event: dict[str, Any], root: Path) -> int:
    mark = bash_mark(root, event)
    if not mark.exists():
        return 0
    # The mark's own mtime, not time.time_ns(): a file's mtime comes from the kernel's coarse clock, a tick behind the
    # fine one, so a write in the same tick as the mark would look older than a time.time_ns() start and be missed.
    start = mark.stat().st_mtime_ns
    mark.unlink(missing_ok=True)
    changed = []
    for line in (core.git(root, "status", "--porcelain", "--untracked-files=all") or "").splitlines():
        rel = line[3:].split(" -> ")[-1].strip('"')
        path = root / rel
        if rel.startswith(".telltale/") or not path.is_file():
            continue
        if path.stat().st_mtime_ns >= start:
            changed.append(rel)
    if not changed:
        return 0
    act = core.active(root)
    if act:
        for rel in changed:
            core.record_touch(root, str(event.get("session_id") or ""), agent_of(event), rel)
        spec = core.get_spec(root, str(act.spec))
        if not core.has_plan(spec, act.phase):
            print(json.dumps({"decision": "block", "reason": f"telltale: this command changed {', '.join(changed[:5])} while phase "
                              f"{act.phase} of spec {spec.number:04d} has no plan. Log the plan now (telltale log plan \"...\") and "
                              "change code only after it."}))
            return 0
    shown = row_context(root, event, changed, act)
    return context(str(event.get("hook_event_name") or "PostToolUse"), shown) if shown else 0


def post_edit(event: dict[str, Any], root: Path) -> int:
    rel = rel_path(event, root)
    if rel and not rel.startswith(".telltale/") and core.active(root):
        core.record_touch(root, str(event.get("session_id") or ""), agent_of(event), rel)
    m = re.match(r"^\.telltale/specs/(\d{4})-[^/]+/design\.md$", rel or "")
    if not m:
        return 0
    spec = next((r for r in core.all_specs(root) if r.rel(r.design) == rel), None)
    if spec is None:
        return 0
    rep = core.Report()
    core.check_design(spec, spec.rows() if spec.rows_file.exists() else None, rep)
    if not rep.problems:
        return 0
    print(f"telltale: {rel} fails its check. Fix it now:\n" + "\n".join(rep.problems), file=sys.stderr)
    return 2


def changed_specs(root: Path, base: str | None) -> list[core.Spec]:
    files = core.changed_files(root, base) if base else core.changed_files(root, "HEAD")
    touched = {f.split("/")[2] for f in files if f.startswith(".telltale/specs/") and f.count("/") >= 3}
    return [r for r in core.all_specs(root) if r.path.name in touched]


def subagent_start(event: dict[str, Any], root: Path) -> int:
    if str(event.get("agent_type") or "") in READ_ONLY_AGENTS or not core.specs_dir(root).is_dir():
        return 0
    act = core.active(root)
    if act is None:
        return context("SubagentStart", "This repository keeps specs in .telltale/specs/; `telltale show NNNN` reads one. "
                                        "Never edit .telltale/ YAML by hand.")
    spec = core.get_spec(root, str(act.spec))
    rows = [f"  {r.get('id')} {r.get('grade') or 'LOCKED'}: {str(r.get('text', '')).strip()[:300]}{lean_of(r)}"
            + (f" [governs {', '.join(r['paths'])}]" if r.get("paths") else "") for r in spec.rows()["decisions"][:40]]
    who = agent_of(event)
    head = (f"telltale: you are working inside phase {act.phase} of spec {spec.number:04d} ({spec.title()}); its design is "
            f"{spec.rel(spec.design)}. Its rows:")
    how = (f'Log with: telltale log add --decision ROW|unlisted --class CLASS --claim "..." --evidence path:line --by {who} '
           "(the phase is implied). Never edit .telltale/ YAML or the design. Edit only the files your task names; another "
           "agent may be working beside you.")
    return context("SubagentStart", "\n".join([head, *rows, RULES, how]))


def subagent_stop(event: dict[str, Any], root: Path) -> int:
    if event.get("stop_hook_active") or core.active(root) is None:
        return 0
    mine = {t["path"] for t in core.touches(root) if t.get("agent") == agent_of(event)
            and t.get("session") == str(event.get("session_id") or "")}
    base = core.merge_base(root)
    if not mine or not base:
        return 0
    rep = core.Report()
    core.check_silence(root, core.all_specs(root), base, rep, only=mine)
    if rep.problems:
        print(json.dumps({"decision": "block", "reason": "telltale: files you edited are governed by LOCKED rows and no entry "
                          "cites them. Log each before you finish (--by " + agent_of(event) + "):\n" + "\n".join(rep.problems)}))
    return 0


def stop(event: dict[str, Any], root: Path) -> int:
    if event.get("stop_hook_active") or not core.specs_dir(root).is_dir():
        return 0
    base = core.merge_base(root)
    rep = core.Report()
    mine = changed_specs(root, base)
    for spec in mine:
        core.check_spec(spec, rep)
    if base:
        core.check_against_base(root, mine, base, rep)
        core.check_silence(root, core.all_specs(root), base, rep)
    if rep.problems:
        reason = "telltale: the specs this branch touched fail their check. Fix them before you stop:\n"
        print(json.dumps({"decision": "block", "reason": reason + "\n".join(rep.lines())}))
    return 0


HANDLERS = {"session-start": session_start, "pre-edit": pre_edit, "pre-bash": pre_bash, "post-edit": post_edit,
            "post-bash": post_bash, "subagent-start": subagent_start, "subagent-stop": subagent_stop, "stop": stop}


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
