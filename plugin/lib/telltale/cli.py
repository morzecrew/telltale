"""telltale: RFCs whose rows and phase logs a program writes, so an agent never hand-edits a format.

Reading:
  telltale list                          every RFC: number, status, title
  telltale show NNNN [ROW | pN]          an RFC's rows and logs, one row, or one phase's log
  telltale pending NNNN [--check]        proposals no row or decline has answered yet
  telltale render NNNN                   the whole RFC as Markdown, for people
  telltale check [NNNN...] [--base REF]  the rules; with --base, also append-only and silence

Writing during a phase (flag-dont-flip):
  telltale log add NNNN pN --decision ROW|unlisted --claim C --evidence E
                    (--class discovery|spec-gap|drift|irreducible | --kind resolved|blocked)
                    [--proposal ROW_TEXT] [--attempt N]
  telltale log note NNNN pN TEXT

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


def cmd_log_add(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    phase = core.parse_phase(a.phase)
    n, e = core.add_entry(rfc, phase, a.decision, a.claim, a.evidence, a.cls, a.kind, a.proposal, a.attempt, a.action)
    print(f"logged p{phase}#{n} in {rfc.rel(rfc.log_file(phase))}: decision {e['decision']} ({e['grade']}), {e['action']}")
    if e["action"] == "halted":
        print(f"STOP. Row {e['decision']} is {e['grade']}: do not build around it. Tell the owner: "
              f"halted on {e['decision']} ({e['grade']}): {e['claim']} — entry p{phase}#{n}, needs a human decision.")
    elif e["decision"] == "unlisted":
        print("The proposal waits for the author: telltale pending lists it until a row or a decline answers it.")
    return 0


def cmd_log_note(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    phase = core.parse_phase(a.phase)
    n = core.add_note(rfc, phase, a.text)
    print(f"noted p{phase}#{n} in {rfc.rel(rfc.log_file(phase))}")
    return 0


def cmd_row_add(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    rid = core.add_row(rfc, a.grade, a.text, a.path or [], a.source, a.owner)
    print(f"row {rid} added to {rfc.rel(rfc.rows_file)}{f', answering {a.source}' if a.source else ''}")
    return 0


def cmd_row_grade(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    core.change_row(rfc, a.row, a.why, a.owner, grade=a.grade)
    print(f"row {a.row} is {a.grade.upper()}; the history keeps what it was")
    return 0


def cmd_row_amend(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
    if a.text is None and a.path is None:
        raise TelltaleError("amend what? --text, --path, or both")
    core.change_row(rfc, a.row, a.why, a.owner, text=a.text, paths=a.path)
    print(f"row {a.row} amended; the history keeps what it was")
    return 0


def cmd_row_decline(root: Path, a: argparse.Namespace) -> int:
    rfc = core.get_rfc(root, a.rfc)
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
    s.add_argument("rfc")
    s.add_argument("phase")
    s.add_argument("--decision", required=True)
    s.add_argument("--claim", required=True)
    s.add_argument("--evidence", required=True)
    s.add_argument("--class", dest="cls", choices=core.CLASSES)
    s.add_argument("--kind", choices=core.KINDS)
    s.add_argument("--proposal")
    s.add_argument("--attempt", type=int, default=1)
    s.add_argument("--action", choices=("halted", "departed", "decided"), help="normally derived from the grade")
    s.set_defaults(fn=cmd_log_add)
    s = log.add_parser("note")
    s.add_argument("rfc")
    s.add_argument("phase")
    s.add_argument("text")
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
