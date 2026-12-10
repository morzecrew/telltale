"""telltale: RFCs whose rows and phase logs a program writes, so an agent never hand-edits a format.

Reading:
  telltale list                          every RFC: number, status, title
  telltale show NNNN [ROW | pN]          an RFC's rows and logs, one row, or one phase's log
  telltale pending NNNN [--check]        proposals no row or decline has answered yet
  telltale render NNNN                   the whole RFC as Markdown, for people
  telltale check [NNNN...] [--base REF]  the rules; with --base, also append-only and silence

Running a phase (flag-dont-flip):
  telltale start NNNN pN                 make it the active phase: the commands below may then omit NNNN pN,
                                         code edits wait for a plan, and the RFC is read-only until done
  telltale status                        the active phase, its entries, and files more than one agent edited
  telltale done                          check the phase and end it; refused while its RFC fails the check
  telltale log plan [NNNN pN] TEXT       the plan: files, the row behind each choice, what the RFC leaves open
  telltale log add [NNNN pN] --decision ROW|unlisted --claim C --evidence E
                    (--class discovery|spec-gap|drift|irreducible | --kind resolved|blocked)
                    [--proposal ROW_TEXT] [--attempt N] [--by WRITER]
  telltale log note [NNNN pN] TEXT [--by WRITER]

Writing the design (rfc-writer):
  telltale new TITLE
  telltale row add NNNN --grade G --text T [--path GLOB]... [--from pN#K]
  telltale row grade NNNN ROW G --why W
  telltale row amend NNNN ROW [--text T] [--path GLOB]... --why W
  telltale row decline NNNN --from pN#K --why W
  telltale migrate [--dry-run]           rfcs/*.md and logs/*.md into .telltale/

Exit 0 on success, 1 on a refusal or usage error, 2 when check or pending --check finds something.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import core, yamlish
from .core import TelltaleError

TEMPLATE = Path(__file__).with_name("design-template.md")


def cmd_list(root: Path, a: argparse.Namespace) -> int:
    rfcs = core.all_rfcs(root)
    if not rfcs:
        print(f"no RFCs under {core.rfcs_dir(root).relative_to(root)}/ (telltale new TITLE, or telltale migrate)")
        return 0
    for r in rfcs:
        status = r.status().split(" — ")[0].split(".")[0][:40]
        print(f"{r.number:04d}  {status:<24}  {r.title()}")
    return 0


def first_line(text: object, width: int = 110) -> str:
    s = str(text).strip().split("\n")[0]
    return s if len(s) <= width else s[: width - 1] + "…"


def cmd_show(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    if a.what and a.what.lower().startswith("p") and a.what[1:].isdigit():
        print(yamlish.dump(rfc.log(core.parse_phase(a.what))), end="")
        return 0
    if a.what:
        row = rfc.row(a.what)
        if row is None:
            raise TelltaleError(f"RFC {rfc.number:04d} has no row {a.what}")
        print(yamlish.dump({"rfc": rfc.number, "decisions": [row]}), end="")
        return 0
    print(f"RFC {rfc.number:04d} — {rfc.title()}")
    print(f"status: {rfc.status() or '(none)'}")
    print(f"design: {rfc.rel(rfc.design)}")
    rows = rfc.rows()["decisions"]
    print(f"rows ({len(rows)}): {rfc.rel(rfc.rows_file)}")
    for r in rows:
        print(f"  {r.get('id')!s:>4} {r.get('grade') or r.get('state', '')!s:<8} {first_line(r.get('text', ''))}")
    for p in rfc.phases():
        entries = rfc.log(p)["entries"]
        drift = sum(1 for e in entries if e.get("class") == "drift")
        print(f"phase {p}: {len(entries)} entries, drift {drift} ({rfc.rel(rfc.log_file(p))})")
    waiting = core.pending(rfc)
    if waiting:
        print(f"pending proposals: {len(waiting)} (telltale pending {rfc.number})")
    return 0


def cmd_pending(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    waiting = core.pending(rfc)
    total = sum(1 for p in rfc.phases() for e in rfc.log(p)["entries"] if e.get("proposal"))
    print(f"rfc-{rfc.number:04d}: {len(waiting)} of {total} proposal(s) not answered")
    for handle, e in waiting:
        print(f"  {handle}  decision {e.get('decision')} ({e.get('action')}, {e.get('at', 'no instant')}): {first_line(e['proposal'], 140)}")
    if waiting:
        print("answer each: telltale row add NNNN --grade G --text T --from pN#K, or telltale row decline NNNN --from pN#K --why W")
    return 2 if a.check and waiting else 0


def cmd_render(root: Path, a: argparse.Namespace) -> int:
    print(core.render(core.get_rfc(root, a.rfc)), end="")
    return 0


def cmd_check(root: Path, a: argparse.Namespace) -> int:
    only = [core.get_rfc(root, n) for n in a.rfc] if a.rfc else None
    base = a.base
    if base == "auto":
        base = core.merge_base(root)
    rep = core.check(root, only, base)
    for line in rep.problems:
        print(line)
    n = len(only) if only is not None else len(core.all_rfcs(root))
    verdict = "FAIL" if rep.problems else "OK"
    print(f"{verdict}  {n} RFC(s), {len(rep.problems)} problem(s){f' (against {base[:12]})' if base else ''}")
    return 2 if rep.problems else 0


def cmd_new(root: Path, a: argparse.Namespace) -> int:
    rfcs = core.all_rfcs(root)
    n = max((r.number for r in rfcs), default=0) + 1
    folder = core.rfcs_dir(root) / f"{n:04d}-{core.slugify(a.title)}"
    folder.mkdir(parents=True)
    body = TEMPLATE.read_text().replace("NNNN", f"{n:04d}").replace("<Title>", a.title.strip())
    (folder / "design.md").write_text(body)
    (folder / "decisions.yaml").write_text(yamlish.dump({"rfc": n, "decisions": []}))
    print(f"RFC {n:04d}: {folder.relative_to(root)}/design.md — fill the prose, then add rows with telltale row add {n}")
    return 0


def cmd_start(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    phase = core.parse_phase(a.phase)
    was = core.active(root)
    core.start_phase(root, rfc, phase)
    if was and (was.rfc, was.phase) != (rfc.number, phase):
        print(f"(phase {was.phase} of RFC {was.rfc:04d} was active and is not any more; it was not checked)")
    print(f"active: phase {phase} of RFC {rfc.number:04d} — {rfc.title()}")
    for r in rfc.rows()["decisions"]:
        where = f"  [{', '.join(r['paths'])}]" if r.get("paths") else ""
        print(f"  {r.get('id')!s:>4} {r.get('grade') or r.get('state', '')!s:<8} {first_line(r.get('text', ''))}{where}")
    earlier = [h for h, _ in core.pending(rfc) if int(h[1:].split("#")[0]) < phase]
    if earlier:
        print(f"note: {len(earlier)} proposal(s) from earlier phases are unanswered ({', '.join(earlier[:5])}): "
              f"this phase starts without them (telltale pending {rfc.number})")
    if core.has_plan(rfc, phase):
        print(f"the phase already has a plan in {rfc.rel(rfc.log_file(phase))}")
    else:
        print('next: telltale log plan "..." — the files you will touch, the row behind each non-trivial choice, and the '
              "decisions the RFC does not settle. Code edits are refused until it is logged.")
    return 0


def cmd_status(root: Path, a: argparse.Namespace) -> int:
    act = core.active(root)
    if act is None:
        print("no active phase (telltale start NNNN pN)")
        return 0
    rfc = core.get_rfc(root, str(act.rfc))
    entries = rfc.log(act.phase)["entries"]
    kinds = [str(e.get("action")) for e in entries if "decision" in e]
    print(f"active: phase {act.phase} of RFC {rfc.number:04d} since {act.since} — {rfc.title()}")
    print(f"log: {rfc.rel(rfc.log_file(act.phase))}: {len(entries)} entries; plan {'logged' if core.has_plan(rfc, act.phase) else 'MISSING'}; "
          f"halted {kinds.count('halted')}, departed {kinds.count('departed')}, decided {kinds.count('decided')}")
    for path, agents in core.shared_files(root, act.since).items():
        print(f"edited by more than one agent: {path} ({', '.join(agents)})")
    return 0


def cmd_done(root: Path, a: argparse.Namespace) -> int:
    act = core.active(root)
    if act is None:
        raise TelltaleError("no active phase to end")
    rfc = core.get_rfc(root, str(act.rfc))
    base = core.merge_base(root)
    rep = core.check(root, [rfc], base)
    if rep.problems:
        for line in rep.problems:
            print(line)
        print(f"FAIL  phase {act.phase} of RFC {rfc.number:04d} stays active: fix the problems above, then telltale done")
        return 2
    core.end_phase(root)
    entries = rfc.log(act.phase)["entries"]
    halted = [f"p{act.phase}#{e['n']}" for e in entries if e.get("action") == "halted"]
    waiting = [h for h, _ in core.pending(rfc) if h.startswith(f"p{act.phase}#")]
    print(f"done: phase {act.phase} of RFC {rfc.number:04d}, {len(entries)} entries")
    if halted:
        print(f"halted: {', '.join(halted)} — each needs the owner's decision")
    if waiting:
        print(f"proposals for the author: {', '.join(waiting)} — telltale pending {rfc.number}, before the next phase starts")
    shared = core.shared_files(root, act.since)
    if shared:
        print(f"{len(shared)} file(s) were edited by more than one agent; if they worked in parallel, the phase was too big to be one writer's")
    return 0


def cmd_log_add(root: Path, a: argparse.Namespace) -> int:
    rfc, phase = core.resolve(root, a.rfc, a.phase)
    n, e = core.add_entry(rfc, phase, a.decision, a.claim, a.evidence, a.cls, a.kind, a.proposal, a.attempt, a.action, a.by)
    print(f"logged p{phase}#{n} in {rfc.rel(rfc.log_file(phase))}: decision {e['decision']} ({e['grade']}), {e['action']}")
    if e["action"] == "halted":
        print(f"STOP. Row {e['decision']} is {e['grade']}: do not build around it. Tell the owner: "
              f"halted on {e['decision']} ({e['grade']}): {e['claim']} — entry p{phase}#{n}, needs a human decision.")
    elif e["decision"] == "unlisted":
        print("The proposal waits for the author: telltale pending lists it until a row or a decline answers it.")
    return 0


def cmd_log_note(root: Path, a: argparse.Namespace) -> int:
    if len(a.args) not in (1, 3):
        raise TelltaleError(f"telltale log {a.logcmd} [NNNN pN] TEXT")
    rfc, phase = core.resolve(root, *(a.args[:2] if len(a.args) == 3 else (None, None)))
    n = core.add_note(rfc, phase, a.args[-1], a.by, key=a.logcmd)
    print(f"{a.logcmd} p{phase}#{n} in {rfc.rel(rfc.log_file(phase))}")
    if a.logcmd == "plan":
        print("Before code: if the plan lists three or more load-bearing decisions the RFC does not settle, "
              "the RFC is not ready — report that and stop.")
    return 0


def cmd_row_add(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    core.guard_rows(root, rfc)
    rid = core.add_row(rfc, a.grade, a.text, a.path or [], a.source, a.owner)
    print(f"row {rid} added to {rfc.rel(rfc.rows_file)}{f', answering {a.source}' if a.source else ''}")
    return 0


def cmd_row_grade(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    core.guard_rows(root, rfc)
    core.change_row(rfc, a.row, a.why, a.owner, grade=a.grade)
    print(f"row {a.row} is {a.grade.upper()}; the history keeps what it was")
    return 0


def cmd_row_amend(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    core.guard_rows(root, rfc)
    if a.text is None and a.path is None:
        raise TelltaleError("amend what? --text, --path, or both")
    core.change_row(rfc, a.row, a.why, a.owner, text=a.text, paths=a.path)
    print(f"row {a.row} amended; the history keeps what it was")
    return 0


def cmd_row_decline(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    core.guard_rows(root, rfc)
    core.decline(rfc, a.source, a.why)
    print(f"{a.source} declined in {rfc.rel(rfc.rows_file)}")
    return 0


def cmd_migrate(root: Path, a: argparse.Namespace) -> int:
    from . import migrate

    return migrate.run(root, dry_run=a.dry_run)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="telltale", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", help="repository root (default: the git top level of the working directory)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list").set_defaults(fn=cmd_list)
    s = sub.add_parser("start")
    s.add_argument("rfc")
    s.add_argument("phase")
    s.set_defaults(fn=cmd_start)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("done").set_defaults(fn=cmd_done)
    s = sub.add_parser("show")
    s.add_argument("rfc")
    s.add_argument("what", nargs="?")
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser("pending")
    s.add_argument("rfc")
    s.add_argument("--check", action="store_true")
    s.set_defaults(fn=cmd_pending)
    s = sub.add_parser("render")
    s.add_argument("rfc")
    s.set_defaults(fn=cmd_render)
    s = sub.add_parser("check")
    s.add_argument("rfc", nargs="*")
    s.add_argument("--base", help="a git ref, or auto for the merge base with origin")
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("new")
    s.add_argument("title")
    s.set_defaults(fn=cmd_new)
    s = sub.add_parser("migrate")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_migrate)

    log = sub.add_parser("log").add_subparsers(dest="logcmd", required=True)
    s = log.add_parser("add")
    s.add_argument("rfc", nargs="?")
    s.add_argument("phase", nargs="?")
    s.add_argument("--decision", required=True)
    s.add_argument("--claim", required=True)
    s.add_argument("--evidence", required=True)
    s.add_argument("--class", dest="cls", choices=core.CLASSES)
    s.add_argument("--kind", choices=core.KINDS)
    s.add_argument("--proposal")
    s.add_argument("--attempt", type=int, default=1)
    s.add_argument("--action", choices=("halted", "departed", "decided"), help="normally derived from the grade")
    s.add_argument("--by", help="the writer, when several agents log one phase")
    s.set_defaults(fn=cmd_log_add)
    for verb in ("note", "plan"):
        s = log.add_parser(verb)
        s.add_argument("args", nargs="+", metavar="[NNNN pN] TEXT")
        s.add_argument("--by")
        s.set_defaults(fn=cmd_log_note)

    row = sub.add_parser("row").add_subparsers(dest="rowcmd", required=True)
    s = row.add_parser("add")
    s.add_argument("rfc")
    s.add_argument("--grade", required=True)
    s.add_argument("--text", required=True)
    s.add_argument("--path", action="append")
    s.add_argument("--from", dest="source")
    s.add_argument("--owner", action="store_true", help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_row_add)
    s = row.add_parser("grade")
    s.add_argument("rfc")
    s.add_argument("row")
    s.add_argument("grade")
    s.add_argument("--why", required=True)
    s.add_argument("--owner", action="store_true", help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_row_grade)
    s = row.add_parser("amend")
    s.add_argument("rfc")
    s.add_argument("row")
    s.add_argument("--text")
    s.add_argument("--path", action="append")
    s.add_argument("--why", required=True)
    s.add_argument("--owner", action="store_true", help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_row_amend)
    s = row.add_parser("decline")
    s.add_argument("rfc")
    s.add_argument("--from", dest="source", required=True)
    s.add_argument("--why", required=True)
    s.set_defaults(fn=cmd_row_decline)
    return p


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    root = Path(a.root).resolve() if a.root else core.find_root()
    try:
        return int(a.fn(root, a))
    except TelltaleError as e:
        print(f"telltale: {e}", file=sys.stderr)
        return 1
    except yamlish.YamlError as e:
        print(f"telltale: a file under .telltale/ does not parse ({e}); it is written only by telltale, so restore it from git", file=sys.stderr)
        return 1
