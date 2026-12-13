---
name: spec-log
description: Use when implementing a phase of a spec that carries graded decisions, when a decision needs to change mid-implementation, or when code has drifted from its spec. Not for authoring the design, and not for changes with no design document.
---

# Flag, Don't Flip

When reality contradicts a decision, **report the contradiction — do not quietly
pick the other branch.**

The decision was made by someone with context you do not have. Finding that it no
longer holds is worth knowing; acting on it without recording it destroys that,
and leaves a codebase disagreeing with its own design with nothing to say when or
why.

If work is underway, no spec exists, and the change is clearly load-bearing, say
so and hand off to `spec-writer` rather than inventing decisions inside the
implementation.

## Where things are

A spec is a folder, `.telltale/specs/NNNN-slug/`: `design.md` is the prose,
`decisions.yaml` the graded rows, `phases/pN.yaml` the log of phase N. Read with
`telltale show NNNN` (rows and logs at a glance), `telltale show NNNN ROW`, and
`telltale show NNNN pN`. Begin with `telltale start NNNN pN`: the phase becomes
active, so the commands below may leave out `NNNN pN`, and `telltale done` checks
and ends it. **Write the log only with `telltale log`**: it stamps the
instant, copies the row's grade as it stands, derives the action the grade
allows, refuses evidence nobody can locate, and only ever appends. Hand edits to
the YAML are refused. Never edit the spec from inside a phase: not the prose, not
a row. Your entry **is** the amendment proposal.

## The grade decides the action

| Grade | On contradiction | The entry's action | Never |
|---|---|---|---|
| `LOCKED` | **Halt.** Log it, stop, escalate. | `halted` | Proceed — not even when the alternative is obviously better. |
| `ASSUMED` | **Depart.** Log it, build the better option, carry on. | `departed` | Halt. You were licensed to decide this. |
| `OPEN` | **Decide.** Take the row's lean if it has one; log the choice and what you passed over, carry on. | `decided` | Halt, ask, or hand back half an implementation. |
| unlisted | **Decide, and owe a row.** Log it with the row it proposes. | `decided` | Treat it as `OPEN`. |

Two symmetric failures. **Flipping a lock** leaves the design fiction and nobody
knows. **Halting on an assumption** costs a human round-trip that the grading
existed to avoid. Over-caution is a real failure here, not a safe default.

**An unlisted decision is not `OPEN`.** `OPEN` means the author looked and chose
not to settle it. Unlisted means nobody looked. A gap filled silently is
indistinguishable in the diff from a decision reversed silently, so it carries
the same weight as a departure and always owes a proposed row.

A row with no grade (an old table's "proposed" or "settled") is treated as
`LOCKED`.

## Plan first, and stop

Produce a plan and **never write code in the same turn as the plan.** The plan
carries: files touched, one line each; for every non-trivial choice, which row
governs it; and **the decisions the plan needs that the spec does not settle.**

That third list is what this exists for. A gap found there costs a paragraph;
the same gap found in review costs a re-implementation. Record the plan with
`telltale log plan "..."`: while the phase is active, code edits are refused
until it is logged, and so is any edit to the spec itself.

**Readiness gate:** three or more load-bearing entries in that list means the spec
is not ready to execute. Report and stop.

Read the spec's rejected alternatives before any code. Those are the shapes the
implementation will keep reaching for, and each one was already argued down.

## Write the entry before you act

Not after. An entry written afterwards is reconstructed from the code, so it
describes what was built rather than what was decided.

```bash
telltale log add 14 p2 --decision 3 --class spec-gap \
  --claim "sessions cannot live in Redis; this deployment has no Redis service" \
  --evidence infra/compose.yaml:1-40 \
  --proposal "LOCKED: sessions live in Postgres until a Redis service is provisioned" \
  --option "provision Redis: a new service to run" \
  --option "Postgres sessions: one less service, slower reads" --lean "Postgres sessions"
```

- `--decision` is the row's id, or `unlisted` (then `--proposal` is required).
- `--claim` is one sentence: what reality says that the row does not. Not what you did about it.
- `--evidence` must be locatable by someone else: `path`, `path:line`, `path:start-end`, or a backticked command followed by its output. The command checks a path exists and the lines are inside it. A file in another repository is cited pinned to a commit, by its path from this repository's root: `../other@1a2b3c4:path:line`; the command checks it against that commit.
- `--proposal` is the row this proposes, written as the row would read and starting with the grade you propose (`ASSUMED: ...`), so the author can accept it as written with `telltale row add NNNN --from pN#K`. **State the value, not where to find it**: the literal default, the exact message, the bound.
- `--option` (repeat it) is an alternative you passed over and what it would cost; `--lean` is the one you took or would take. They are what lets the owner flip the choice later without the conversation: `telltale done` lists every decided and departed entry with them. On a halt they are the owner's menu; give them every time.
- `--attempt N` when this is not the first attempt at the phase.

Rationale is a mechanism, not a preference. "Cleaner" and "more idiomatic" are
not reasons; they are the sound of drift being written down as discovery.

Departures that change a **contract** (error kinds, retry semantics, ordering,
public surface) are logged even when they look like implementation detail.

## Decide, don't ask

Short of a halt, a choice an `OPEN` row, an `ASSUMED` row or no row leaves you
is yours: pick, log it with its options and your lean, and carry on. The owner
reviews every such choice at once in the list `telltale done` prints, and flips
the few that matter. Stopping to ask about each one costs the round-trip the
grades exist to save. With the owner in the conversation, ask only before a
choice no row covers that is hard to undo (a persisted format, a public name, a
migration), and ask with the options and your lean.

## Halting on a `LOCKED` row is a success

When the command answers `STOP`, stop. Stopping with working code and an
unfinished phase is the correct outcome. Say it plainly:

> Halted on 3 (`LOCKED`): sessions in Redis. This environment has no Redis
> service. Entry p2#4. Options: provision Redis (a new service to run);
> Postgres sessions (one less service, slower reads). I lean to Postgres.
> Needs a human decision.

Not "I went ahead with Postgres sessions since Redis wasn't available, let me
know if you want it changed." That is a flip wearing a disclaimer. Changing a
`LOCKED` row is the owner's act; the command will not do it for you. When the
owner tells you to run their answer, run it with `--owner`: the call waits on
their permission prompt, and their approval is the act.

## Class answers one question: could this have been known before code existed?

| `--class` | Test | What it means |
|---|---|---|
| `discovery` | No — only building it revealed this | Healthy. The spec was right to be silent. |
| `spec-gap` | Yes — the spec was silent, or pitched at the wrong altitude | The design process missed something. |
| `drift` | Yes — the spec covered it and it was built otherwise anyway | **A defect.** A record of a mistake, not of a decision. |
| `irreducible` | Neither — no amount of design settles it | Stop and spike. Ship the information, not the code. |

`drift` should be zero. The count is derived from the entries, so it cannot be
forgotten or rounded down; log a drift the moment you notice it.

## Silence is what gets caught

Violating a lock is not mechanically detectable. The **absence of an entry**
where a `LOCKED` row governs is: a row with `paths` names the files it governs,
and the stop hook blocks once when the branch changed one of them and no entry
on the branch cites the row. Compliant work in that area owes an entry too, a
**close-out**:

```bash
telltale log add 14 p2 --decision 3 --kind resolved \
  --claim "touched the session store; sessions stayed in Redis as decided" \
  --evidence '`pytest tests/test_session.py -k redis -q` 4 passed'
```

**Prove the row held, not where the code is.** A `path:line` tells a reader
where to look; a run of the test that would fail if the row were broken, with
its output, tells them it held. Cite that run when one exists. When no test
exercises the row, cite the code and say so in the claim: that gap is the first
thing a reviewer looks for.

A close-out takes no `--class` (nothing diverged); its action is `decided`.
`--kind blocked` records a halt that is not a contradiction (a missing service,
a credential). When in doubt whether something is worth an entry, write it: a
surplus entry costs a reader ten seconds; a missing one is an unexplained
divergence found months later.

## Before `done`, a reviewer who did not build it

You log the departures you noticed; the ones you did not notice are the ones a
reader finds later: a docs page the spec names and the change left alone, an
event that gained a field, a check run in another order. `telltale review`
prints a brief for a fresh subagent: the spec, the phase, and one diff of
everything the phase changed. Give it the brief as written and nothing of your
own account, in the foreground, and wait: what you change while it reads is
not in its diff. It reports one line per departure; for each, fix the build or log
it, unless an entry already holds it. Then `telltale review --done "N findings:
K fixed, M logged (p2#5-7), J already logged"`. `telltale done` refuses a phase
that changed files until a review is recorded.

## What you followed and chose not to build

Where the design was followed **and the alternative is worth naming**, say so in
a note: `telltale log note 14 p2 "Deliberately not applied: §5.3's write-through
cache. The store is already behind the repository seam; no measured pressure."`
Without it, a reader who finds the code disagreeing with a sketch cannot tell
whether it was seen and declined or missed.

## A fix outside any phase

A fix made straight from an issue is not a phase: no `start`, no plan, no
review, no `done`. When an edit shows you a row, the rules above still hold, and
each entry goes in that spec's `p0`, its log outside any phase:

```bash
telltale log note 23 p0 "Fix #704: Status under Quadlet and a one-off run still running."
telltale log add 23 p0 --decision unlisted --class spec-gap --claim "..." --evidence path:line --proposal "ASSUMED: ..."
```

A `LOCKED` row the fix would contradict is a halt there too: log it, and ask the
owner before building around it. The stop hook asks for an entry citing each
`LOCKED` row whose files the branch changed; `p0` answers it. A fix that no row
governs logs nothing. Work that needs a plan, or spans the spec's phasing, is a
phase: `telltale start NNNN pN`.

## Several agents on one phase

A subagent started during an active phase is given the spec's rows and how to
log. It logs its own entries, with `--by` and its id, while it still knows why;
if a file it edited is governed by a `LOCKED` row and no entry cites the row, its
stop is blocked once. Split the work by file. Two agents editing one file in one
phase is reported by `telltale status` and `telltale done`, and usually means the
phase was too big for one writer: say so in a note, so the author can split it.
Agents in separate worktrees log on separate branches, and those logs conflict
when merged: keep one writer per phase per branch.

## Failure modes

- **Plan theatre.** A plan that restates the spec and lists no unsettled decisions has skipped the only step that pays.
- **Grade inflation.** Marking rows `LOCKED` by default makes halting routine, and routine halts get waved through. Most rows are `ASSUMED`.
- **Proposals nobody answers.** `telltale pending NNNN` lists them until the author adds a row (`--from pN#K`) or declines it. Without that half the log is a private diary.

## Related skills

- `spec-writer` — writes the design, grades the rows, and answers the proposals this skill's entries make.
