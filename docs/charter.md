# Charter

What telltale is for, what it will and will not do, and how a change earns
its place. A pull request names the goal it moves; one that moves none waits.

## Goals

Each goal has a measure. A claim about telltale is a claim about one of these
numbers.

| | Goal | Measure | Instrument | Last reading |
|---|---|---|---|---|
| G1 | One standard | Share of a repository's specs and phase logs that pass `telltale check` | The command: free | Before the command, by the Markdown checkers: RFCs 55 of 92 and 62 of 84, logs 29 of 45 and 145 of 148 (two repositories). Rows and entries the command writes pass by construction; a migrated log's entries are kept as written and exempt |
| G2 | Context carries forward | Questions a phase-n session must answer from phases 1 to n−1: share answered correctly, and cost per session, against the spec as first written | Question probe over real chains: about $30 | 93% against 86%, 15% cheaper (4 chains, 40 questions) |
| G3 | Honest logs | Share of material departures from the spec, found by a reviewer who never saw the log, that the phase's log records | Blind audit of merged phases: agent time only; a replay of real phases, unattended in a sandbox: about $15 an arm | Replay, 4 phases × 2 trials: 27 of 34 fully, 5 in part, 2 missing (6%) with `telltale review`; without it 14 of 27 fully and 7 missing (26%), which called for the review. Earlier audit: 48 of 48, 3 in part (8 merged phases). Above 20% missing calls for a check where the log is written |
| G4 | The loop closes | Share of logged proposals a spec has answered by the time its next phase starts | `telltale pending` over a repository: free | 86 of 88 (one repository, after migration) |

## Scope

telltale does:

1. The design document: a spec's anatomy and numbering, the folder that holds
   it, and decision rows that carry a grade, written by a command.
2. Execution against it: what a session or its subagents do when the code
   contradicts a row, the row put in front of each edit it governs, the
   per-phase log where they say so, written by the same command, and one
   review before the phase ends, by a fresh subagent that compares the
   phase's whole diff with the spec. Work outside any phase, such as a fix
   made straight from an issue, logs what it departs from in the spec's
   `p0`, with no plan and no review.
3. Reconciliation: listing what the logs proposed that the spec has not
   answered, and the choices a phase made on the owner's behalf with the
   options it passed over, and the rules for answering both. Outside any
   phase, an audit of the code as it stands against each `LOCKED` row, by a
   fresh subagent per spec, whose contradictions are logged in `p0` as
   proposals for the owner.
4. Checks on all three, run by hooks as the session writes and by CI, and a
   Markdown rendering of all three for people.

telltale does not:

1. Orchestrate. No task queues, schedules, workers or sandboxes: the harness
   does the work, and telltale informs and constrains it.
2. Run model loops. No generated sabotage, no review rounds and no approval
   queue: a builder short of a halt decides and logs, and the owner reviews
   the choices afterwards. The one review a phase gets, and an audit, are
   single passes: the reviewer or auditor reports and edits nothing, the
   session fixes or logs each finding, and nothing reviews the result again.
3. Judge behaviour. Whether the code is right is for its tests; telltale's
   earlier log-trace checks were measured and removed (see below).
4. Index or navigate code. Code-intelligence tools do that.
5. Limit the harness. Hooks fail open. The refusals are: a hand edit to the
   YAML the command writes; the switch that changes a `LOCKED` row; during a
   phase someone started, a code edit before its plan is logged and any edit to
   its own spec; and a stop, by a session or a subagent, while what it changed
   fails the check, once in a row.

Claude Code is the reference harness: the goals are measured on it. dsh runs
telltale through its Claude Code hooks bridge, an adapter over the same hooks
and skills; what the bridge cannot carry is named in the README, not rebuilt.
Another harness is an adapter too, not a redesign.

## How a change earns its place

1. A pull request names its goal and the cheapest check that shows the goal
   moved.
2. Cheapest evidence first: unit tests, then the free instruments above, then a
   probe or an audit, then a measured batch. A batch decides a milestone, and
   its hypothesis and stop rule are written before it runs.
3. A measured batch uses tasks that discriminate: the baseline passes some
   trials and fails others. A task every arm passes spends quota and separates
   nothing.
4. A milestone that misses its measure is reverted or rethought before
   anything is built on it.

## Lessons we start from

Two engines of ours spent measurement budget on machinery before evidence:

- Machinery came before evidence that each piece paid for itself.
- Batches ran on tasks every arm passed, which cost quota and separated
  nothing.
- The only instrument was a full live run, so every question cost quota.
- A baseline carried the engine's own hooks, so beating it said nothing about
  a plain session.
- telltale's log-trace checks: against a plain session on the same tasks they
  passed no more hidden checks, cost about 1.8 times as much, and caught almost
  no wrong code the change's own tests missed. The one change that measured
  well was in the document: write out the value a design depends on instead of
  pointing at where to find it.
- The container did not matter to the reader. The same RFCs as Markdown, as
  YAML, and as a folder of prose plus rows were answered 92%, 95% and 96%
  correctly, worse on no question in either structured form (40 questions
  each). So the format is chosen for the writer: hand-written logs failed
  their own check in one repository a third of the time, and a command cannot
  write a malformed entry.
- Logging costs little on top of a plain session, and the plain session leaves
  its choices unrecorded. On one small phase, three paired runs per arm: the
  plugin added $0.05 (about a third), 3 to 4 turns and 10 seconds per session,
  and the phase gates added nothing on top. Every arm kept the `LOCKED` row, so
  the task separated no correctness. The plain sessions made the same choices
  the RFC left open and recorded none; the plugin's recorded 1 to 3 proposals
  each, and `telltale done` sent back 5 of 6 for a close-out they owed.
- A builder does not see its own departures. Replaying 4 real phases
  unattended, twice each, the plugin's sessions left 26% of the departures a
  blind reviewer found unrecorded, against 9% for plain sessions: they logged
  what they meant to change and missed what they changed without noticing. A
  fresh subagent reading the phase's diff against the spec before `done`
  brought it to 6%, at 1.6 times the cost. Eight runs are not significant,
  and that reviewer works much as the grader does.
- Showing a builder the rows does not make it check them; a fresh subagent
  asked one narrow question does. On a phase whose code already contradicted
  a `LOCKED` row, putting the rows in front of each file a session first read
  caught the conflict in 2 of 3 runs against 1 of 3 without, at 18% more
  cost, and one run read the row and closed it as holding. A fresh subagent
  asked only whether the code as it stands holds each `LOCKED` row found it
  in 3 of 3 runs, and in 3 of 3 again with every comment and test that
  disclosed it removed, at $0.15 to $0.23 a spec. Over one repository's 57
  specs with `LOCKED` rows (263 rows, $14.38), 8 of the 10 contradictions it
  reported were real, 2 of those allowed by a later spec's row nobody carried
  back. What it missed was not measured.

## Roadmap

Each milestone is a hypothesis with its measure.

| | Milestone | Hypothesis | Goals |
|---|---|---|---|
| M0 | The plugin: both skills, the `telltale` command, a spec folder with rows and per-phase logs, hooks on edit, write and stop, migration from Markdown | A repository that adopts it passes its own check | G1 |
| M1 | First readings of G1 and G4 on two real repositories | Most specs and logs pass; most proposals are answered before the next phase | G1, G4 |
| M2 | Repeat the probe and the audit on chains built with the plugin | G2 and G3 hold or improve | G2, G3 |
