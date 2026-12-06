# Charter

What telltale is for, what it will and will not do, and how a change earns
its place. A pull request names the goal it moves; one that moves none waits.

## Goals

Each goal has a measure. A claim about telltale is a claim about one of these
numbers.

| | Goal | Measure | Instrument |
|---|---|---|---|
| G1 | Beat a plain Claude Code session | Pass rate on hidden checks, paired against plain Claude Code on the same model and task | Measured batch: rare, costs quota |
| G2 | An informed session wastes less | Cost per passing change; file reads before the first edit; repeated reads | Transcripts of runs already made: free |
| G3 | A structured change | Share of changes whose requirements were pinned before the code, with proof each check failed first; approvals a person gives per change | Git and pins: free |
| G4 | Checks that catch wrong code | Share of a change's mutants that telltale's checks catch, against the change's own tests | Offline mutation run: CPU, no model calls |

Project context is the means to G2, and quota is its measure.

## Scope

telltale does:

1. The behaviour contract: intent, checks on logs, the scenarios that drive
   them, traces and their baselines.
2. The approval lifecycle of intent: drafted, pinned, enforced. Approval is
   given by a person, by a merge, or by the grade of the decision an intent
   cites.
3. Enforcement inside the harness: a write guard, a Stop gate, one critic.
4. Behavioural context for the session: which requirements cover the files it
   touches, whether they pass, and a trace it can read instead of the code.
5. Evidence for review on the pull request: each check failing before the
   change and passing after it, trace drift, the critic's verdicts.

telltale does not:

1. Orchestrate. No task queues, schedules, workers or sandboxes: the harness
   does the work, and telltale informs and constrains it.
2. Own a design-document format. An intent cites any file by path and anchor.
3. Run model loops. No generated sabotage and no review rounds: at most two
   model calls per change, a critic of the intent before the code and of the
   change after it.
4. Index or navigate code. Code-intelligence tools do that.
5. Limit the harness. Hooks fail open; the only refusals are writes to
   approved intent and the commands that approve it.

Claude Code is the only harness until the goals are met on it. Another
harness is an adapter, not a redesign.

## How a change earns its place

1. A pull request names its goal and the cheapest check that shows the goal
   moved.
2. Cheapest evidence first: unit tests, then replaying recorded trials, then
   one live trial, then a measured batch. A batch decides a milestone, and its
   hypothesis and stop rule are written before it runs.
3. A measured batch uses tasks that discriminate: the baseline passes some
   trials and fails others. A task every arm passes spends quota and separates
   nothing.
4. A milestone that misses its measure is reverted or rethought before
   anything is built on it.
5. Formats last. Every file format carries a version and a JSON Schema, the
   core does no I/O, and a format change ships with its migration instead of
   breaking a repository.

## Lessons we start from

An earlier engine of ours spent much of its measurement budget for weak
results. Its mistakes are the rules above:

- Machinery came before evidence that each piece paid for itself.
- Its batches ran on tasks every arm passed, which cost quota and separated
  nothing.
- Its only instrument was a full live run, so every question cost quota.
- Its baseline carried the engine's own hooks, so beating it said nothing
  about a plain session.

## Roadmap

Each milestone is a hypothesis with its measure.

| | Milestone | Hypothesis | Goals |
|---|---|---|---|
| M0 | Measured against a plain session | telltale passes more hidden checks at a bounded extra cost | G1, G2 |
| M1 | Approval at a higher level: merged intent stays approved, intent cites its source, each requirement takes the grade of the decision it cites | Approvals per change fall while the pass rate holds | G3, G1 |
| M2 | `lock` proves each check failed first; one offline mutation calibration | telltale's checks catch at least as many mutants as the change's tests | G4 |
| M3 | Behavioural context for the session | Fewer reads before the first edit and lower cost, at the same pass rate | G2 |
| M4 | Drift on pull requests | Regressions are caught before merge | G4, G3 |
| M5 | Autonomy: a critic of the intent before the code, and requirements the cited decision leaves open approved by the session | The pass rate with no person approving matches the pass rate with one | G1, G3 |
