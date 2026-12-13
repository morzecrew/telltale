---
name: spec-writer
description: Use when asked to write a spec, design proposal, design doc, technical spec, or architecture proposal; to record a decision and the alternatives it beat before building; to answer the proposals a phase log made; or to update a spec's status after shipping. Not for user-facing documentation.
---

# Spec authoring and reconciliation

A spec captures a design before (or while) it is built: the problem, the current
state of the code, the graded decisions with their rationale, and what is
deliberately out of scope. It exists so decisions survive context loss, so a
picked-up design is one small change, and so rejected alternatives stay
rejected. The reader that matters most is the next agent session that builds a
phase of it: write for that reader.

## The mechanical half is a command

A spec is a folder, `.telltale/specs/NNNN-slug/`:

| File | Holds | Written by |
|---|---|---|
| `design.md` | the prose: header, motivation, current state, design, phasing | you, by hand |
| `decisions.yaml` | the graded rows, append-only, with each change's history | `telltale row` |
| `phases/pN.yaml` | what phase N found, entry by entry | `telltale log` (`spec-log`) |

```bash
telltale new "Title"                                  # next number, folder, design.md from the template
telltale row add 14 --grade ASSUMED --text "..." [--path "src/session/**"]
telltale row add 14 --grade OPEN --text "..." --option "A: cost" --option "B: cost" --lean "A"
telltale row grade 14 3 OPEN --why "..."              # history keeps what it was
telltale row amend 14 3 --text "..." --why "..."
telltale show 14 | telltale list | telltale render 14 # read; render is Markdown for people
telltale check                                        # every rule the hooks apply
```

Hand edits to the YAML are refused; the command keeps it valid and append-only.
Numbering, folders, and the spec list are the command's; what follows is what no
command decides. Section anatomy and prose style:
[references/authoring.md](references/authoring.md); the procedures:
[references/workflows.md](references/workflows.md).

## Decision grades

| Grade | Meaning | What it asks of an executor |
|---|---|---|
| `LOCKED` | Settled. Reopening is expensive, or the consequences reach beyond this spec. | Halt on conflict and surface it. The owner decides. |
| `ASSUMED` | Believed correct, not load-bearing. | Depart if building proves it wrong, and log the departure. |
| `OPEN` | Deliberately delegated to implementation. | Decide it, and log the decision with its rationale. |

**Grade honestly — most rows are `ASSUMED`.** `LOCKED` is not a way of saying "I
mean it". Routine halts get waved through, which costs the one signal the grade
exists to send. Regrading or amending a `LOCKED` row is the owner's act, and
so is adding one once a spec is past Draft: its Status line says so, or a
phase is logged, whichever comes first. The command refuses these from a
session, and `--owner` goes to the owner's permission prompt, or is refused
where nobody is asked.

**`OPEN` is not the same as leaving a row out.** An absent row records nothing:
the question still gets answered, by whoever reaches it first, invisibly.

**An `OPEN` row may carry the options and your lean.** When you can see the
alternatives, give each with `--option` (the alternative and what it costs) and
the one you would take with `--lean`. The builder takes the lean unless the code
says otherwise, and is shown it as it edits a governed file. Grading the row
settles it: its options and lean move to the history. Options and a lean on any
other grade are refused, because a settled row states its value in its text.

## What makes a row work

- **State the value, not where to find it.** A row that says "the default the option declares" leaves the executor to guess; one that says the default is `rwc`, or names `path::Symbol` that declares it, does not. The same for messages (verbatim, with named placeholders), bounds, and orderings.
- **One obligation per row.** A row packing seven obligations gets one of them dropped.
- **`--path` on a row that governs files.** It is what lets the stop hook catch silence: a `LOCKED` row whose files the branch changed and no entry cites. A row without paths is never checked for silence.
- **Self-contained.** The row is the contract the next session reads first, and the one shown to an agent as it edits a file the row governs; it must not need the prose to be understood.

## Sizing a phase

A phase is one writer's work: one session, which may hand read-only work or work on separate files to subagents. A phase that needs several agents editing the same files at once is too big; split it, so each phase's log has one account of what happened.

## Reconciling what execution learned

Execution proposes rows in its phase log; the author answers each one.

```bash
telltale pending 14                                   # proposals no row or decline has answered, and choices to settle
telltale pending                                      # every spec that waits, and what has fallen behind
telltale row add 14 --from p2#3                       # the row as proposed: "ASSUMED: ..." is graded ASSUMED
telltale row add 14 --grade ASSUMED --text "..." --from p2#4   # or as you would word it
telltale row decline 14 --from p2#5 --why "..."
telltale row amend 14 3 --text "..." --from p0#2 --why "..."   # an amendment answers too
```

- **An accepted row carries `--from`.** It is what makes the row credible: it was forced by contact with the code. `pending` matches on it exactly.
- **Review what the builder chose for you.** `telltale done`, then `telltale pending`, list every entry where the builder decided or departed on the owner's behalf, with what it passed over and its lean. Keep or flip one by writing that into its row (`row grade`, `row amend`, or a row answering its proposal); `row decline --from` keeps the row as written. A choice leaves the list once its row has changed since. The owner can have each put to them with `/telltale:settle NNNN`.
- **Audit the rows against the code once after a migration, and whenever code changed outside any phase.** `telltale audit` lists the specs with `LOCKED` rows; `telltale audit 14` prints a brief for one fresh subagent per spec, which reads and reports. Each contradiction that stands is logged in `p0`, the spec's log outside any phase, and waits in `pending`: amend the row if the code is right, or decline the proposal and change the code. A builder shown the rows does not check them; a fresh reader asked only this question does.
- **Rows are never removed or renumbered.** A reversed decision gets a new row naming the one it supersedes; the old row's text stays.
- **Never amend the prose to match what was built.** A spec visibly out of date tells the reader to check; a quietly retrofitted one does not. What changed lives in the rows and the logs.
- **Fold accepted rows in before the next phase starts.** A session given the updated spec answered 93% of phase questions correctly against 86% with the spec as first written, and the raw logs added nothing on top: the rows are how context carries forward.

## References

- `references/authoring.md` — the sections, and how the prose behaves
- `references/workflows.md` — create, update, reconcile, migrate from Markdown RFCs or torve

## Related skills

- `spec-log` — executes a phase against the grades and writes the log whose proposals this skill answers.
