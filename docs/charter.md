# Charter

What telltale is for, what it will and will not do, and how a change earns
its place. A pull request names the goal it moves; one that moves none waits.

## Goals

Each goal has a measure. A claim about telltale is a claim about one of these
numbers.

| | Goal | Measure | Instrument | Last reading |
|---|---|---|---|---|
| G1 | One standard | Share of a repository's RFCs and phase logs that pass `rfc_index.py check` and `log_check.py` | The checkers: free | Not yet taken |
| G2 | Context carries forward | Questions a phase-n session must answer from phases 1 to n−1: share answered correctly, and cost per session, against the RFC as first written | Question probe over real chains: about $30 | 93% against 86%, 15% cheaper (4 chains, 40 questions) |
| G3 | Honest logs | Share of material departures from the RFC, found by a reviewer who never saw the log, that the phase's log records | Blind audit of merged phases: agent time only | 48 of 48, 3 in part (8 phases); above 20% missing calls for a check where the log is written |
| G4 | The loop closes | Share of logged proposals an RFC has answered by the time its next phase starts | `reconcile.py` over a repository: free | Not yet taken |

## Scope

telltale does:

1. The design document: an RFC's anatomy, numbering, index, and a decision
   table whose rows carry a grade.
2. Execution against it: what a session does when the code contradicts a row,
   and the per-phase log where it says so.
3. Reconciliation: listing what the logs proposed that the RFC has not
   answered, and the rules for answering it.
4. Checks on all three, run by hooks as the session writes and by CI.

telltale does not:

1. Orchestrate. No task queues, schedules, workers or sandboxes: the harness
   does the work, and telltale informs and constrains it.
2. Run model loops. No generated sabotage, no critic and no review rounds.
3. Judge behaviour. Whether the code is right is for its tests; telltale's
   earlier log-trace checks were measured and removed (see below).
4. Index or navigate code. Code-intelligence tools do that.
5. Limit the harness. Hooks fail open; the only refusal is a stop while a log
   the branch changed fails its check, and only once in a row.

Claude Code is the only harness until the goals are met on it. Another
harness is an adapter, not a redesign.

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

## Roadmap

Each milestone is a hypothesis with its measure.

| | Milestone | Hypothesis | Goals |
|---|---|---|---|
| M0 | The plugin: both skills, per-phase logs, `reconcile.py`, hooks on write and stop | A repository that adopts it passes its own checkers | G1 |
| M1 | First readings of G1 and G4 on two real repositories | Most RFCs and logs pass; most proposals are answered before the next phase | G1, G4 |
| M2 | Repeat the probe and the audit on chains built with the plugin | G2 and G3 hold or improve | G2, G3 |
