# telltale

A Claude Code plugin for design documents that agents execute. An RFC carries
graded decision rows; each phase built from it keeps a log of every place the
build departed from it; the author folds the accepted entries back into the RFC,
so the next phase starts from a document that already says what the code taught.

telltale checks the RFCs and logs as they are written, and stops a session from
ending on a log that fails its check.

## Install

```text
/plugin marketplace add morzecrew/telltale
/plugin install telltale@telltale
```

The hooks and scripts need `python3` and `git`; nothing else is installed.

## The loop

1. **Write the RFC** with the `rfc-writer` skill: a decision table graded
   `LOCKED`, `ASSUMED` or `OPEN`, rejected alternatives, and phasing. A value the
   design depends on is written out, never pointed at.
2. **Build a phase** with the `flag-dont-flip` skill: plan before code, then
   record every departure, every open choice settled and every gap filled in
   `logs/rfc-NNNN-pN.md` (phase N of RFC NNNN), ending with a `**Drift count: N**`
   line. Halt on a `LOCKED` row; depart from an `ASSUMED` one and say so.
3. **Reconcile**: the RFC's author runs `reconcile.py NNNN`, which lists every
   proposal in `logs/rfc-NNNN-p*.md` the RFC has not answered, and appends each
   accepted one as a new row citing the entry it came from. Rows are never
   renumbered and the RFC's prose is never retrofitted.

## What runs on its own

| Hook | When | What it does |
|---|---|---|
| `PostToolUse` | A file under `logs/` or `rfcs/` is written | Runs the log checker or the RFC collection check on it; a problem goes back to the session at once. |
| `Stop` | The session is about to end | Checks every log the branch changed; a failing one blocks the stop once, with the problems. |

A hook that cannot run (no git, a malformed event) lets the session carry on.

## Scripts

| Script | What it does |
|---|---|
| `plugin/skills/rfc-writer/scripts/rfc_index.py` | `check`, `next` and `new` for an RFC collection and its `INDEX.md`. |
| `plugin/skills/rfc-writer/scripts/reconcile.py` | Lists the proposals in an RFC's phase logs that the RFC has not answered; `--check` exits 2 while any is pending. |
| `plugin/skills/flag-dont-flip/scripts/log_check.py` | Checks one log: entry schema, grade-to-action legality, the drift count, evidence citations, and with a task file the silence check on `LOCKED` areas. |

Each prints its usage with `--help`, and runs in CI as well as in a session.

## Why this shape

telltale began as checks on the log traces a scenario prints. Measured against
a plain Claude Code session, they found almost nothing the change's own tests
missed and cost about 1.8 times as much, so they were removed. What held up was
the document. A session about to build phase n, given the RFC with the earlier
phases' accepted entries folded in, answered 93% of what it needed correctly
against 86% from the RFC as first written, at 15% less cost; the raw logs on top
added nothing more. A blind audit of eight real phases found 48 material
departures from the RFC, and the phase logs recorded every one of them, three
only in part. [docs/charter.md](docs/charter.md) has the goals and how each is
measured.

## Development

```bash
cd tests && python3 -m unittest discover -s . -p 'test_*.py'
claude plugin validate --strict plugin
```

The two skills come from [morzecrew/agent-skills](https://github.com/morzecrew/agent-skills).

## License

MIT
