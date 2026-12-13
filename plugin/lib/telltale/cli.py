"""telltale: specs whose rows and phase logs a program writes, so an agent never hand-edits a format.

Reading:
  telltale list                          every spec: number, status, title
  telltale show NNNN [ROW | pN]          a spec's rows and logs, one row, or one phase's log
  telltale pending [NNNN] [--check]      what waits for the owner: proposals no row or decline has answered, choices
                                         made on their behalf, a Status line or an audit fallen behind; every spec
                                         without NNNN. --check exits 2 while a proposal waits
  telltale render NNNN                   the whole spec as Markdown, for people
  telltale rows PATH...                  the rows, across every spec, that govern each file or directory
  telltale check [NNNN...] [--base REF]  the rules; with --base, also append-only and silence

Auditing the code as it stands (outside any phase):
  telltale audit                         the specs with LOCKED rows, and when each was last audited
  telltale audit NNNN [--done SUMMARY]   a brief for a fresh auditor: does the code hold each LOCKED row?
                                         Each contradiction is logged in p0, the log outside any phase, as a proposal;
                                         --done records the audit

Outside any phase, such as a fix made straight from an issue: telltale log add|note NNNN p0 ..., no start or done.

Running a phase (spec-log):
  telltale start NNNN pN                 make it the active phase: the commands below may then omit NNNN pN,
                                         code edits wait for a plan, and the spec is read-only until done
  telltale status                        the active phase, its entries, and files more than one agent edited
  telltale review [--done SUMMARY]       a brief for a fresh reviewer: the spec against everything the phase changed;
                  [--also REPO@REV]...   --done records what it found and what became of each finding; --also adds
                                         the phase's change in another repository (../other@1a2b3c4, or A..B)
  telltale done                          check the phase and end it; refused while its spec fails the check, or
                                         while a phase that changed files has recorded no review
  telltale log plan [NNNN pN] TEXT       the plan: files, the row behind each choice, what the spec leaves open
  telltale log add [NNNN pN] --decision ROW|unlisted --claim C --evidence E
                    (--class discovery|spec-gap|drift|irreducible | --kind resolved|blocked)
                    [--proposal ROW_TEXT] [--option ALT]... [--lean ALT] [--attempt N] [--by WRITER]
  telltale log note [NNNN pN] TEXT [--by WRITER]

Writing the design (spec-writer):
  telltale new TITLE
  telltale row add NNNN --grade G --text T [--path GLOB]... [--from pN#K] [--option ALT]... [--lean ALT]
  telltale row add NNNN --from pN#K [--grade G] [--path GLOB]...
                                         the row as the proposal reads, graded as it starts ("ASSUMED: ...")
  telltale row grade NNNN ROW G --why W
  telltale row amend NNNN ROW [--text T] [--path GLOB]... [--option ALT]... [--lean ALT] [--from pN#K] --why W
  telltale row decline NNNN --from pN#K --why W
                                         a proposal, or a choice made on the owner's behalf: the row stands as written
  telltale migrate [--dry-run]           Markdown RFCs (rfcs/*.md, logs/*.md) into .telltale/specs/
  telltale migrate --from torve [--dry-run]
                                         torve's specs (.torve/specs/, .torve/archive/) into .telltale/specs/

An --option is an alternative and what it costs; --lean is the one its writer would take. On an
OPEN row they are the author's advice to the builder; on an entry, what the builder passed over,
so the owner can flip the choice later without the conversation. Grading a row settles them.

Exit 0 on success, 1 on a refusal or usage error, 2 when check or pending --check finds something.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import core, yamlish
from .core import TelltaleError

TEMPLATE = Path(__file__).with_name("design-template.md")
MANIFEST = Path(__file__).resolve().parents[2] / ".claude-plugin" / "plugin.json"


def version() -> str:
    """The plugin's version, from the manifest a release is tagged from."""
    try:
        return str(json.loads(MANIFEST.read_text())["version"])
    except (OSError, ValueError, KeyError):
        return "unknown"


def cmd_list(root: Path, a: argparse.Namespace) -> int:
    specs = core.all_specs(root)
    if not specs:
        print(f"no specs under {core.specs_dir(root).relative_to(root)}/ (telltale new TITLE, or telltale migrate)")
        return 0
    for r in specs:
        status = r.status().split(" — ")[0].split(".")[0][:40]
        print(f"{r.number:04d}  {status:<24}  {r.title()}")
    return 0


def first_line(text: object, width: int = 110) -> str:
    s = str(text).strip().split("\n")[0]
    return s if len(s) <= width else s[: width - 1] + "…"


def cmd_show(root: Path, a: argparse.Namespace) -> int:
    spec = core.get_spec(root, a.spec)
    if a.what and a.what.lower().startswith("p") and a.what[1:].isdigit():
        print(yamlish.dump(spec.log(core.parse_phase(a.what))), end="")
        return 0
    if a.what:
        row = spec.row(a.what)
        if row is None:
            raise TelltaleError(f"spec {spec.number:04d} has no row {a.what} (telltale show {spec.number} lists its rows)")
        print(yamlish.dump({"spec": spec.number, "decisions": [row]}), end="")
        return 0
    print(f"Spec {spec.number:04d} — {spec.title()}")
    print(f"status: {spec.status() or '(none)'}")
    print(f"design: {spec.rel(spec.design)}")
    rows = spec.rows()["decisions"]
    print(f"rows ({len(rows)}): {spec.rel(spec.rows_file)}")
    for r in rows:
        print(f"  {r.get('id')!s:>4} {r.get('grade') or r.get('state', '')!s:<8} {first_line(r.get('text', ''))}")
    for p in spec.phases():
        entries = spec.log(p)["entries"]
        drift = sum(1 for e in entries if e.get("class") == "drift")
        print(f"phase {p}: {len(entries)} entries, drift {drift} ({spec.rel(spec.log_file(p))})")
    waiting = core.pending(spec)
    if waiting:
        print(f"pending proposals: {len(waiting)} (telltale pending {spec.number})")
    return 0


def proposals(spec: core.Spec) -> int:
    return sum(1 for p in spec.phases() for e in spec.log(p)["entries"] if e.get("proposal"))


def owner_choices(spec: core.Spec) -> list[tuple[str, dict[str, object]]]:
    """Every phase's choices made on the owner's behalf, but those a proposal carries: pending lists them as proposals."""
    return [(h, e) for p in spec.phases() for h, e in core.choices(spec, p) if not e.get("proposal")]


def behind(spec: core.Spec, moved: dict[int, int]) -> list[str]:
    """What has fallen behind the work: a Status line that still says Draft, code changed outside any phase."""
    out = []
    built = [p for p in spec.phases() if p != core.AUDIT]
    if built and spec.says_draft():
        out.append(f"the Status line says {spec.status().split(' — ')[0] or 'nothing'}, yet phase {built[-1]} is logged")
    if moved.get(spec.number):
        out.append(f"{moved[spec.number]} commit(s) since the spec last changed touched files its LOCKED rows govern "
                   f"(telltale audit {spec.number})")
    return out


def cmd_pending(root: Path, a: argparse.Namespace) -> int:
    if a.spec is None:
        return pending_all(root, a.check)
    spec = core.get_spec(root, a.spec)
    waiting = core.pending(spec)
    print(f"Spec {spec.number:04d}: {len(waiting)} of {proposals(spec)} proposal(s) not answered")
    for handle, e in waiting:
        print(f"  {handle}  decision {e.get('decision')} ({e.get('action')}, {e.get('at', 'no instant')}): "
              f"{first_line(e['proposal'], 140)}{passed_over(e)}")
    if waiting:
        print("answer each: telltale row add NNNN --from pN#K (the row as proposed; --grade and --text override it), "
              "telltale row amend NNNN ROW ... --from pN#K --why W, or telltale row decline NNNN --from pN#K --why W")
    chosen = owner_choices(spec)
    print_choices(chosen)
    if chosen:
        print("settle each: keep or flip it by writing that into its row (telltale row grade or amend NNNN ROW ... --why W), "
              "or keep the row as written and the code follows it in a later phase (telltale row decline NNNN --from pN#K --why W)")
    for line in behind(spec, core.code_moved(root, [spec])):
        print(f"behind: {line}")
    return 2 if a.check and waiting else 0


def pending_all(root: Path, check: bool) -> int:
    specs = core.all_specs(root)
    moved = core.code_moved(root, specs)
    asked = unanswered = listed = 0
    for spec in specs:
        waiting, chosen = len(core.pending(spec)), len(owner_choices(spec))
        asked, unanswered = asked + proposals(spec), unanswered + waiting
        why = ([f"{waiting} proposal(s)"] if waiting else []) + ([f"{chosen} choice(s) made on the owner's behalf"] if chosen else [])
        why += behind(spec, moved)
        if why:
            listed += 1
            print(f"{spec.number:04d}  {spec.title()}: {'; '.join(why)}")
    print(f"{asked - unanswered} of {asked} proposal(s) answered; {listed} of {len(specs)} spec(s) wait for the owner")
    if listed:
        print("telltale pending NNNN lists what one spec waits for; in Claude Code, /telltale:settle NNNN puts each to the owner")
    return 2 if check and unanswered else 0


def cmd_render(root: Path, a: argparse.Namespace) -> int:
    print(core.render(core.get_spec(root, a.spec)), end="")
    return 0


def cmd_rows(root: Path, a: argparse.Namespace) -> int:
    for given in a.paths:
        try:
            rel = Path(given).resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            raise TelltaleError(f"{given} is outside the repository at {root}: give a path inside it, or --root for another") from None
        found = core.governing(root, rel, under=(root / rel).is_dir())
        if not found:
            print(f"{rel}: no row governs it; a decision made here is unlisted and owes a proposal")
            continue
        print(f"{rel}:")
        for spec, r in found:
            lean = f" Lean: {r['lean']}." if r.get("lean") and r.get("grade") == "OPEN" else ""
            text = " ".join(str(r.get("text", "")).split())
            print(f"  Spec {spec.number:04d} row {r.get('id')} ({r.get('grade') or 'LOCKED'}): {text}{lean} [{', '.join(r['paths'])}]")
    return 0


def cmd_check(root: Path, a: argparse.Namespace) -> int:
    only = [core.get_spec(root, n) for n in a.spec] if a.spec else None
    base = a.base
    if base == "auto":
        base = core.merge_base(root)
    rep = core.check(root, only, base)
    for line in rep.lines():
        print(line)
    n = len(only) if only is not None else len(core.all_specs(root))
    verdict = "FAIL" if rep.problems else "OK"
    print(f"{verdict}  {n} spec(s), {len(rep.problems)} problem(s){f' (against {base[:12]})' if base else ''}")
    return 2 if rep.problems else 0


def cmd_new(root: Path, a: argparse.Namespace) -> int:
    specs = core.all_specs(root)
    n = max((r.number for r in specs), default=0) + 1
    folder = core.specs_dir(root) / f"{n:04d}-{core.slugify(a.title)}"
    folder.mkdir(parents=True)
    body = TEMPLATE.read_text().replace("NNNN", f"{n:04d}").replace("<Title>", a.title.strip())
    (folder / "design.md").write_text(body)
    (folder / "decisions.yaml").write_text(yamlish.dump({"spec": n, "decisions": []}))
    print(f"Spec {n:04d}: {folder.relative_to(root)}/design.md — fill the prose, then add rows with telltale row add {n}")
    return 0


def cmd_start(root: Path, a: argparse.Namespace) -> int:
    spec = core.get_spec(root, a.spec)
    phase = core.parse_phase(a.phase)
    if phase == core.AUDIT:
        raise TelltaleError("p0 is the log outside any phase, not a phase: phases count from p1. A fix made outside any "
                            "phase logs there without starting it: telltale log add NNNN p0 ...")
    was = core.active(root)
    core.start_phase(root, spec, phase)
    if was and (was.spec, was.phase) != (spec.number, phase):
        print(f"(phase {was.phase} of spec {was.spec:04d} was active and is not any more; it was not checked)")
    print(f"active: phase {phase} of spec {spec.number:04d} — {spec.title()}")
    for r in spec.rows()["decisions"]:
        where = f"  [{', '.join(r['paths'])}]" if r.get("paths") else ""
        print(f"  {r.get('id')!s:>4} {r.get('grade') or r.get('state', '')!s:<8} {first_line(r.get('text', ''))}{where}")
        if r.get("lean"):
            print(f"       lean: {first_line(r['lean'])} (over {len(r.get('options') or [])} option(s))")
    earlier = [h for h, _ in core.pending(spec) if int(h[1:].split("#")[0]) < phase]
    if earlier:
        print(f"note: {len(earlier)} proposal(s) from earlier phases are unanswered ({', '.join(earlier[:5])}): "
              f"this phase starts without them (telltale pending {spec.number})")
    if core.has_plan(spec, phase):
        print(f"the phase already has a plan in {spec.rel(spec.log_file(phase))}")
    else:
        print('next: telltale log plan "..." — the files you will touch, the row behind each non-trivial choice, and the '
              "decisions the spec does not settle. Code edits are refused until it is logged.")
    print("before telltale done: telltale review, a fresh reviewer's comparison of the change with the spec")
    return 0


def cmd_status(root: Path, a: argparse.Namespace) -> int:
    act = core.active(root)
    if act is None:
        print("no active phase (telltale start NNNN pN)")
        return 0
    spec = core.get_spec(root, str(act.spec))
    entries = spec.log(act.phase)["entries"]
    kinds = [str(e.get("action")) for e in entries if "decision" in e]
    print(f"active: phase {act.phase} of spec {spec.number:04d} since {act.since} — {spec.title()}")
    print(f"log: {spec.rel(spec.log_file(act.phase))}: {len(entries)} entries; plan {'logged' if core.has_plan(spec, act.phase) else 'MISSING'}; "
          f"halted {kinds.count('halted')}, departed {kinds.count('departed')}, decided {kinds.count('decided')}")
    for path, agents in core.shared_files(root, act.since).items():
        print(f"edited by more than one agent: {path} ({', '.join(agents)})")
    print_choices(core.choices(spec, act.phase))
    return 0


def passed_over(e: dict[str, object]) -> str:
    """ [over: the options; lean the pick], for an entry that named what it passed over."""
    options = e.get("options")
    if not isinstance(options, list):
        return ""
    lean = f"; lean {first_line(e['lean'], 60)}" if e.get("lean") else ""
    return f" [over: {' | '.join(first_line(o, 60) for o in options)}{lean}]"


def print_choices(found: list[tuple[str, dict[str, object]]]) -> None:
    if not found:
        return
    print("chosen on the owner's behalf; to keep or flip one, settle its row that way:")
    for handle, e in found:
        print(f"  {handle} row {e.get('decision')} ({e.get('grade')}, {e.get('action')}): {first_line(e.get('claim', ''), 100)}{passed_over(e)}")


REVIEW = """\
Give the brief between the lines, as written, to a fresh subagent (a general-purpose agent) in the foreground, and
wait for its report before you do anything else. It must not hear your account of the build, or it reviews your
reasoning instead of the code. With no way to start one, do the review yourself: the design section by section, then
the rows, against the diff, before you reread your own notes.
----
You review a change against its spec as someone who did not write it. Read and report only: edit nothing, log nothing.

The spec: {design} (the prose) and {rows} (the graded rows; `telltale show {n}` lists them).
The change builds phase {phase}: read what the design's phasing gives phase {phase}.
The change itself: {packet}, every file changed since the phase began (.telltale/ left out).{also} Open the
files where the diff is not enough.

Walk the design section by section, then the rows one by one, and list every place the build departs from the spec:
- contradicts: does other than a row or the prose says
- omits: leaves out what phase {phase} owes: code, tests, docs pages, wiring the spec names
- adds: behaviour or surface the spec does not mention: extra fields, other errors or defaults, another order of work
- settles: picks one way where the spec is silent or a row is OPEN
Also list where code the change relies on already contradicts a row.

One line each, most material first, at most 25:
KIND | row or section | the spec says | the build does | path:line
Leave out style and naming. Answer "none" if nothing departs.
----
Then, for each finding: fix the build, or log it (telltale log add ...) unless an entry already holds it; a LOCKED
row the build cannot meet is a halt. Last: telltale review --done "N findings: K fixed, M logged (p{phase}#..), J
already logged". telltale done refuses a phase that changed files until a review is recorded.
"""


def cmd_review(root: Path, a: argparse.Namespace) -> int:
    act = core.active(root)
    if act is None:
        raise TelltaleError("no active phase to review (telltale start NNNN pN)")
    spec = core.get_spec(root, str(act.spec))
    if a.done is not None:
        n = core.add_note(spec, act.phase, a.done, key="review")
        print(f"review p{act.phase}#{n} in {spec.rel(spec.log_file(act.phase))}; next: telltale done")
        return 0
    others = [core.other_change(root, also) for also in a.also or []]
    packet = core.state_dir(root) / "review" / f"p{act.phase}.diff"
    packet.parent.mkdir(parents=True, exist_ok=True)
    packet.write_text("".join([core.review_packet(root, act.base or core.merge_base(root) or "HEAD"), *others]))
    also = (f" After it, the phase's change in {', '.join(a.also)}: those paths start with the other repository's path "
            "from here; open them there.") if a.also else ""
    print(REVIEW.format(design=spec.rel(spec.design), rows=spec.rel(spec.rows_file), n=spec.number, phase=act.phase,
                        packet=packet, also=also), end="")
    return 0


AUDIT = """\
Give the brief between the lines, as written, to a fresh subagent (a general-purpose agent), and wait for its report.
It must not hear what you know of the code, or it checks your account instead of the code. Briefs for several specs
can go to several subagents at once: they only read.
----
Audit spec {n:04d} against the code as it stands now. The spec is in {folder}/; its rows are in {rows}
(`telltale show {n}` lists them). Some of its phases may be built and some not.

For every row graded LOCKED (rows {ids}), find the code that implements it, if any, and decide whether that code
holds the row. A row a later spec replaced is not a contradiction: say superseded and name that spec. Read code; edit
nothing, and run nothing that writes.

Answer one line per LOCKED row:
ROW | holds, contradicts, superseded, or not built yet | for contradicts: path:line, a short quote of the code, and
the words of the row it contradicts
----
Then, for each contradicts: open the file at that line and confirm the code does what the report says; drop the
finding if it does not. Log each one that stands, in p0, the log outside any phase:
  telltale log add {n} p0 --decision ROW --class drift --claim "what the code does" --evidence path:line \\
    --proposal "the row as it would read if the code is right"
Last: telltale audit {n} --done "{k} LOCKED rows: H hold, B not built, S superseded (by spec ..), C contradict (p0#..)".
Each contradiction waits in telltale pending {n} for the owner: if the code is right, amend the row
(telltale row amend {n} ROW --text ... --from p0#K --why ...); if the row stands, decline the proposal
(telltale row decline {n} --from p0#K --why ...) and change the code.
"""


def locked_ids(spec: core.Spec) -> list[str]:
    return [core.row_id(r.get("id")) for r in spec.rows()["decisions"] if r.get("grade") == "LOCKED"]


def cmd_audit(root: Path, a: argparse.Namespace) -> int:
    if a.spec is None:
        if a.done is not None:
            raise TelltaleError("name the spec the audit was of: telltale audit NNNN --done SUMMARY")
        found = [(s, locked_ids(s)) for s in core.all_specs(root)]
        found = [(s, ids) for s, ids in found if ids]
        if not found:
            print("no spec has a LOCKED row; there is nothing to audit")
            return 0
        for s, ids in found:
            print(f"{s.number:04d}  {len(ids):>3} LOCKED  {'audited ' + str(core.audited(s)) if core.audited(s) else 'never audited'}  {s.title()}")
        print(f"telltale audit NNNN prints the brief for one spec: one fresh subagent per spec, {len(found)} in all; "
              "several can run at once")
        return 0
    spec = core.get_spec(root, a.spec)
    if a.done is not None:
        n = core.add_note(spec, core.AUDIT, a.done, key="audit")
        waiting = [h for h, _ in core.pending(spec) if h.startswith("p0#")]
        print(f"audit p0#{n} in {spec.rel(spec.log_file(core.AUDIT))}")
        if waiting:
            print(f"for the owner: {', '.join(waiting)} (telltale pending {spec.number})")
        return 0
    ids = locked_ids(spec)
    if not ids:
        print(f"spec {spec.number:04d} has no LOCKED row; there is nothing to audit")
        return 0
    print(AUDIT.format(n=spec.number, folder=spec.rel(spec.path), rows=spec.rel(spec.rows_file), ids=", ".join(ids), k=len(ids)),
          end="")
    return 0


def cmd_done(root: Path, a: argparse.Namespace) -> int:
    act = core.active(root)
    if act is None:
        raise TelltaleError("no active phase to end (telltale status shows the state; telltale start NNNN pN begins one)")
    spec = core.get_spec(root, str(act.spec))
    edited = sorted({t["path"] for t in core.touches(root, act.since)})
    if edited and not core.has_review(spec, act.phase):
        print(f"FAIL  phase {act.phase} of spec {spec.number:04d} changed {len(edited)} file(s) ({', '.join(edited[:3])}"
              f"{', ...' if len(edited) > 3 else ''}) and has no review. Run telltale review: a fresh reviewer compares the "
              "change with the spec; fix or log what it finds, record it with telltale review --done, then telltale done")
        return 2
    base = core.merge_base(root)
    rep = core.check(root, [spec], base)
    if rep.problems:
        for line in rep.lines():
            print(line)
        print(f"FAIL  phase {act.phase} of spec {spec.number:04d} stays active: fix the problems above, then telltale done")
        return 2
    core.end_phase(root)
    entries = spec.log(act.phase)["entries"]
    taken = core.answered(spec)
    halted = [h for h in (f"p{act.phase}#{e['n']}" for e in entries if e.get("action") == "halted") if h not in taken]
    waiting = [h for h, _ in core.pending(spec) if h.startswith(f"p{act.phase}#")]
    print(f"done: phase {act.phase} of spec {spec.number:04d}, {len(entries)} entries")
    if halted:
        print(f"halted: {', '.join(halted)} — each needs the owner's decision")
    if waiting:
        print(f"proposals for the author: {', '.join(waiting)} — telltale pending {spec.number}, before the next phase starts")
    print_choices(core.choices(spec, act.phase))
    if spec.says_draft():
        print(f"status: {spec.rel(spec.design)} still says {spec.status().split(' — ')[0] or 'nothing'}; set it to "
              "🚧 In progress, with what this phase built (spec-writer, workflow B)")
    shared = core.shared_files(root, act.since)
    if shared:
        print(f"{len(shared)} file(s) were edited by more than one agent; if they worked in parallel, the phase was too big to be one writer's")
    return 0


def cmd_log_add(root: Path, a: argparse.Namespace) -> int:
    spec, phase = core.resolve(root, a.spec, a.phase)
    n, e = core.add_entry(spec, phase, a.decision, a.claim, a.evidence, a.cls, a.kind, a.proposal, a.attempt, a.action, a.by,
                            a.option, a.lean)
    print(f"logged p{phase}#{n} in {spec.rel(spec.log_file(phase))}: decision {e['decision']} ({e['grade']}), {e['action']}")
    if phase == core.AUDIT and e["action"] == "halted":
        print(f"Row {e['decision']} is {e['grade']}: build nothing around it; the owner decides. The entry waits in "
              f"telltale pending {spec.number} until the row is amended or the proposal declined.")
    elif phase == core.AUDIT:
        print(f"The owner answers it: telltale pending {spec.number} lists what it proposes until a row or a decline answers it.")
    elif e["action"] == "halted":
        offer = f" Options: {'; '.join(e['options'])}." if e.get("options") else " Give the owner the options with --option and your --lean next time."
        print(f"STOP. Row {e['decision']} is {e['grade']}: do not build around it. Tell the owner: "
              f"halted on {e['decision']} ({e['grade']}): {e['claim']} — entry p{phase}#{n}, needs a human decision.{offer} "
              f"The phase stays active: once the owner has answered (row amend ... --from p{phase}#{n}, or a decline), "
              f"read the rows again (telltale show {spec.number}) and carry on.")
    elif e["decision"] == "unlisted":
        print("The proposal waits for the author: telltale pending lists it until a row or a decline answers it.")
    return 0


def cmd_log_note(root: Path, a: argparse.Namespace) -> int:
    if len(a.args) not in (1, 3):
        raise TelltaleError(f"telltale log {a.logcmd} [NNNN pN] TEXT")
    spec, phase = core.resolve(root, *(a.args[:2] if len(a.args) == 3 else (None, None)))
    n = core.add_note(spec, phase, a.args[-1], a.by, key=a.logcmd)
    print(f"{a.logcmd} p{phase}#{n} in {spec.rel(spec.log_file(phase))}")
    if a.logcmd == "plan":
        print("Before code: if the plan lists three or more load-bearing decisions the spec does not settle, "
              "the spec is not ready — report that and stop.")
    return 0


def cmd_row_add(root: Path, a: argparse.Namespace) -> int:
    spec = core.get_spec(root, a.spec)
    core.guard_rows(root, spec, a.owner)
    grade, text = a.grade, a.text
    if a.source and (grade is None or text is None):
        g, t = core.proposed_row(str(core.proposal(spec, a.source)["proposal"]))
        grade, text = grade or g, t if text is None else text
    if grade is None or text is None:
        raise TelltaleError("give --grade and --text, or --from pN#K to take them from that entry's proposal "
                            "(its grade when it starts with one, as in 'ASSUMED: ...')")
    rid = core.add_row(spec, grade, text, a.path or [], a.source, a.owner, a.lean, a.option)
    print(f"row {rid} added to {spec.rel(spec.rows_file)}{f', answering {a.source}' if a.source else ''}")
    return 0


def cmd_row_grade(root: Path, a: argparse.Namespace) -> int:
    spec = core.get_spec(root, a.spec)
    core.guard_rows(root, spec, a.owner)
    core.change_row(spec, a.row, a.why, a.owner, grade=a.grade)
    print(f"row {a.row} is {a.grade.upper()}; the history keeps what it was")
    return 0


def cmd_row_amend(root: Path, a: argparse.Namespace) -> int:
    spec = core.get_spec(root, a.spec)
    core.guard_rows(root, spec, a.owner)
    if a.text is None and a.path is None and a.option is None and a.lean is None:
        raise TelltaleError("amend what? --text, --path, --option, --lean")
    core.change_row(spec, a.row, a.why, a.owner, text=a.text, paths=a.path, lean=a.lean, options=a.option, source=a.source)
    print(f"row {a.row} amended{f', answering {a.source}' if a.source else ''}; the history keeps what it was")
    return 0


def cmd_row_decline(root: Path, a: argparse.Namespace) -> int:
    spec = core.get_spec(root, a.spec)
    core.guard_rows(root, spec, a.owner)
    core.decline(spec, a.source, a.why)
    print(f"{a.source} declined in {spec.rel(spec.rows_file)}")
    return 0


def cmd_migrate(root: Path, a: argparse.Namespace) -> int:
    if a.source == "torve":
        from . import migrate_torve

        return migrate_torve.run(root, dry_run=a.dry_run)
    from . import migrate

    return migrate.run(root, dry_run=a.dry_run)


def choice_args(s: argparse.ArgumentParser) -> None:
    s.add_argument("--option", action="append", help="an alternative and what it costs; repeat for each")
    s.add_argument("--lean", help="the option its writer would take")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="telltale", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", help="repository root (default: the git top level of the working directory)")
    p.add_argument("--version", action="version", version=f"telltale {version()}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list").set_defaults(fn=cmd_list)
    s = sub.add_parser("start")
    s.add_argument("spec")
    s.add_argument("phase")
    s.set_defaults(fn=cmd_start)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("done").set_defaults(fn=cmd_done)
    s = sub.add_parser("review")
    s.add_argument("--done", metavar="SUMMARY", help="record the review: what it found and what became of each finding")
    s.add_argument("--also", action="append", metavar="REPO@REV",
                   help="the phase's change in another repository, a commit or A..B, reviewed with this one's; repeat it")
    s.set_defaults(fn=cmd_review)
    s = sub.add_parser("audit")
    s.add_argument("spec", nargs="?")
    s.add_argument("--done", metavar="SUMMARY", help="record the audit: rows that hold, are not built, superseded, contradicted")
    s.set_defaults(fn=cmd_audit)
    s = sub.add_parser("show")
    s.add_argument("spec")
    s.add_argument("what", nargs="?")
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser("pending")
    s.add_argument("spec", nargs="?")
    s.add_argument("--check", action="store_true")
    s.set_defaults(fn=cmd_pending)
    s = sub.add_parser("render")
    s.add_argument("spec")
    s.set_defaults(fn=cmd_render)
    s = sub.add_parser("rows")
    s.add_argument("paths", nargs="+", metavar="PATH")
    s.set_defaults(fn=cmd_rows)
    s = sub.add_parser("check")
    s.add_argument("spec", nargs="*")
    s.add_argument("--base", help="a git ref, or auto for the merge base with origin")
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("new")
    s.add_argument("title")
    s.set_defaults(fn=cmd_new)
    s = sub.add_parser("migrate")
    s.add_argument("--from", dest="source", choices=("rfcs", "torve"), default="rfcs",
                   help="rfcs: Markdown RFCs and logs (the default); torve: torve's YAML specs, read with PyYAML")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_migrate)

    log = sub.add_parser("log").add_subparsers(dest="logcmd", required=True)
    s = log.add_parser("add")
    s.add_argument("spec", nargs="?")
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
    choice_args(s)
    s.set_defaults(fn=cmd_log_add)
    for verb in ("note", "plan"):
        s = log.add_parser(verb)
        s.add_argument("args", nargs="+", metavar="[NNNN pN] TEXT")
        s.add_argument("--by")
        s.set_defaults(fn=cmd_log_note)

    row = sub.add_parser("row").add_subparsers(dest="rowcmd", required=True)
    s = row.add_parser("add")
    s.add_argument("spec")
    s.add_argument("--grade", help="with --from, defaults to the grade the proposal starts with")
    s.add_argument("--text", help="with --from, defaults to the proposal")
    s.add_argument("--path", action="append")
    s.add_argument("--from", dest="source")
    s.add_argument("--owner", action="store_true", help=argparse.SUPPRESS)
    choice_args(s)
    s.set_defaults(fn=cmd_row_add)
    s = row.add_parser("grade")
    s.add_argument("spec")
    s.add_argument("row")
    s.add_argument("grade")
    s.add_argument("--why", required=True)
    s.add_argument("--owner", action="store_true", help=argparse.SUPPRESS)
    s.set_defaults(fn=cmd_row_grade)
    s = row.add_parser("amend")
    s.add_argument("spec")
    s.add_argument("row")
    s.add_argument("--text")
    s.add_argument("--path", action="append")
    s.add_argument("--from", dest="source", help="the entry whose proposal the change answers, pN#K")
    s.add_argument("--why", required=True)
    s.add_argument("--owner", action="store_true", help=argparse.SUPPRESS)
    choice_args(s)
    s.set_defaults(fn=cmd_row_amend)
    s = row.add_parser("decline")
    s.add_argument("spec")
    s.add_argument("--from", dest="source", required=True)
    s.add_argument("--why", required=True)
    s.add_argument("--owner", action="store_true", help=argparse.SUPPRESS)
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
