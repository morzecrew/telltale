---
name: settle
description: Put to the owner, one at a time, what a spec's phases left for them (proposals no row answers, choices made on their behalf, a Status line or an audit fallen behind) and apply their answers. Invoked as /telltale:settle NNNN, or with no number for every spec that waits.
argument-hint: "[NNNN]"
disable-model-invocation: true
---

# Settle what waits for the owner: $ARGUMENTS

Whoever invoked this is the owner, and is here. Every answer is theirs: put each
item to them, apply what they choose, and decide nothing for them. The rules for
answering are the `spec-writer` skill's: load it first.

1. `telltale status`, then `telltale pending $ARGUMENTS`. With no number, the
   second lists every spec that waits: tell the owner how many, take them in
   that order, and stop when they say so. A spec whose phase is active is
   read-only until `telltale done`: settle only its halts.
2. For each spec, `telltale pending NNNN` lists the items. For each one, read
   the entry (`telltale show NNNN pN`) and the row it cites (`telltale show
   NNNN ROW`), then ask the owner, up to four items at a time (with the question
   tool when there is one). Each question quotes the claim and offers the
   answers that fit, the writer's lean marked:
   - a proposal: accept it as written (`telltale row add NNNN --from pN#K`),
     accept it reworded (`--grade G --text T --from pN#K`, or `telltale row
     amend NNNN ROW ... --from pN#K --why W` when it changes a row that
     exists), or decline it (`telltale row decline NNNN --from pN#K --why W`);
   - a choice made on their behalf: keep it, or flip it to an option the
     entry passed over, by writing that into its row (an `OPEN` row graded,
     its text stating the value; an `ASSUMED` row amended); or keep the row as
     written (`telltale row decline NNNN --from pN#K --why W`). Code that
     must change to match is built in a phase, not here;
   - any item: leave it for later.
3. Apply each answer once it is given. Every `--why` is the owner's reason, in
   their words or in a sentence they approved: it is what stops the question
   being asked again. A change to a `LOCKED` row, or a new `LOCKED` row once
   the spec is past Draft, carries `--owner`, and its permission prompt is the
   owner's act: say what the command does before it runs.
4. Then what `pending` lists as behind:
   - a Status line that still says Draft: propose the line (🚧 In progress,
     with what shipped) and edit `design.md` once the owner agrees;
   - code changed under `LOCKED` rows since the spec last did: offer
     `telltale audit NNNN`, whose findings come back as proposals to settle.
5. `telltale check NNNN`. Report what was settled (each handle and how), what
   was left for later, and the next spec that waits.
