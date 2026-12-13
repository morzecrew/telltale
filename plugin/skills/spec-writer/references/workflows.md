# The workflows

The `telltale` command applies the conventions; this file is the procedure
around it.

## Layout

```text
.telltale/specs/
  0014-session-storage/
    design.md          prose; edited by hand
    decisions.yaml     rows; telltale row
    phases/p1.yaml     phase 1's log; telltale log
    phases/p2.yaml
```

Numbers are four digits and never reused or renumbered; the folder's number and
the `# Spec NNNN — Title` line (a migrated one keeps `# RFC NNNN — Title`) agree (`telltale check` says when they do not).
`telltale list` is the index: there is no index file to keep in step.

Statuses, on the `- **Status:**` line of `design.md`, annotated freely:

- 📝 **Draft** — proposed, not started (a "design locked, demand-gated" spec is still Draft)
- 🚧 **In progress** — partially shipped
- ✅ **Complete** — fully shipped
- ❌ **Rejected / withdrawn** — keep the folder; a recorded rejection prevents re-litigating

Whether `.telltale/` is committed or ignored is the owner's call. Never edit
`.gitignore` for it unless asked.

## A — Create

1. `telltale new "Title"` — it takes the next number, makes the folder, and writes `design.md` from the template with its Decisions section pointing at `decisions.yaml`.
2. Investigate the actual code before writing "Current state". This is most of the work.
3. Write the prose, scaled to the design's weight ([authoring.md](authoring.md)).
4. Add the rows: `telltale row add NNNN --grade G --text T`, with `--path GLOB` (repeatable) on every row that governs files.
5. `telltale check NNNN`.

## B — Update after work ships

1. Update the `Status` line in `design.md`, annotated with what shipped and when ("Shipped 2026-06-29: …; only P3 remains").
2. What execution found is in the phase logs, and reaches the spec as rows: workflow C. Do not restate a log's narrative in the prose; the two will disagree later.
3. Rejected designs get ❌ and stay.

## C — Reconcile a phase's proposals

Do it before the next phase starts: the next session reads the rows, not the logs.

1. `telltale pending NNNN` lists every proposal no row or decline has answered, by handle (`p2#3` is phase 2's entry 3), then the choices made on the owner's behalf that no row has settled since. `telltale pending` alone lists every spec that waits. `/telltale:settle NNNN` puts each item to the owner.
2. For each, read the entry (`telltale show NNNN p2`), then either:
   - accept: `telltale row add NNNN --grade G --text T --from p2#3`, the text written as the row should read, values stated; or
   - decline: `telltale row decline NNNN --from p2#3 --why "..."`, one sentence the next proposer will read.
3. A proposal that supersedes a row is a new row whose text names the row it replaces; the old row stays.
4. A choice is kept or flipped by writing that into its row (`telltale row grade` or `amend`, with `--why`); `telltale row decline NNNN --from p2#4 --why "..."` keeps the row as written, and the code follows it in a later phase.
5. `telltale pending NNNN --check`, or `telltale pending --check` for every spec, exits 2 while a proposal is unanswered, for CI.

## D — Move a repository's Markdown RFCs in

`telltale migrate --dry-run`, then `telltale migrate`, from the repository root.
Each `rfcs/NNNN-*.md` becomes a folder: the decision table's rows go to
`decisions.yaml` and the rest, word for word, to `design.md`. Each
`logs/rfc-NNNN-pN.md` becomes `phases/pN.yaml` (divergence blocks as entries,
prose as notes); other logs move under `.telltale/` as they are, and stay
frozen: the hooks refuse edits to them, and new work is logged in a phase of
the spec it builds. Links and path mentions across the tree are rewritten, and
a row that cites a proposal's log file and instant gets its `from`. Review the
diff and commit it as one change.

## E — Move a repository's torve specs in

`telltale migrate --from torve --dry-run`, then without `--dry-run`, from the
repository root; it reads torve's YAML with PyYAML. Each `.torve/specs/S-NNNN/`
and `.torve/archive/S-NNNN/` becomes spec NNNN. Rows keep torve's numbers (D-3 is
row 3; a retired number stays unused), so a comment citing `S-0003/D-1` still
names Spec 0003 row 1. A row's consequence, check and successor join its text;
its rationale, the extra sections, alternatives, questions, invariants and
phasing go into `design.md`. Amendments and execution landings stay in git.
Then `telltale audit`: no migrated log checked the `LOCKED` rows against the code.
