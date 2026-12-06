# telltale

Checks what code actually did, from its own logs. Requirements are written
before the code; each is judged by the log trace a scenario produces when it
runs; a trace that changes against its accepted baseline is drift, named by
the requirement it touches.

It is built for coding agents. An agent's own tests pass by construction; the
trace of a real run is evidence it cannot argue with, and it is the same log a
person reads when production misbehaves.

## How it works

```text
.telltale/
  intent/0012-refuse-overstock.yaml requirements and their checks, one file per change
  scenarios/reserve-over.sh         drives the behaviour and prints the log
  traces/reserve-over.trace         the accepted trace, committed
  ignore                            markers and fields that never enter a trace
```

An intent file is YAML, one per change, named `NNNN-slug.yaml` with a number
no other file uses: a title, optional `context` prose for people, and the
requirements, each with an id, a sentence, and its checks under `expect` and
`absent`. An id is written `R-1` and reported with its file's number,
`0012/R-1`, so two changes can each have an R-1.

```yaml
title: Refuse reservations over stock
context: |
  Orders over stock used to reserve anyway and oversell.
cites: docs/design/orders.md#stock-limits
requirements:
  - id: R-1
    text: Over-stock reservation is refused.
    expect:
      - reserve-over → order.reserve.refused{reason=stock}
      - reserve-over → scenario.exit{code=0}
  - id: R-2
    text: A refused reservation leaves stock unchanged.
    expect:
      - reserve-over → stock.level{after=3}
    absent:
      - reserve-over → order.reserved
```

`cites` names the decision the requirements come from: a path from the
repository root and an optional anchor, which is a Markdown heading's slug or
the `id` of a YAML entry, such as a decision row. Written beside the title it
covers every requirement; written on one requirement it covers that one. The
report lists each cited section with the grade it gives, read from a
`grade: LOCKED`, `ASSUMED` or `OPEN` label in it, and marks a citation stale
when the section changed since its requirement was approved: on the base, or
when it was locked. A stale citation fails nothing; the Stop hook tells the
user, who decides whether the requirement still holds. `telltale lock` refuses
a citation that names nothing.

Decoding is strict, because a requirement that drops without an error is a
check that never runs. These stop the run with the file and line: an unknown
key, a malformed check, a duplicate id, a requirement with no checks, any
other file in `intent/`, and a trailing comment, since ` #` would cut an
unquoted value short. Quote a value that holds `: ` or starts with a backtick.

A scenario is a bash script run from the repository root, with a fresh
scratch directory in `$TELLTALE_TMP`. Every line it prints that is one JSON
object is a log record; its marker is the record's `kind`, else `msg`, else
`event`.

```sh
go build -o "$TELLTALE_TMP/app" ./cmd/app
"$TELLTALE_TMP/app" reserve --sku a1 --qty 5 --log-format json
```

`telltale verify` runs every scenario, judges every check against its trace,
and diffs each trace against its baseline. `telltale accept` writes the traces
as the new baselines; commit them, so a change in behaviour is a diff someone
reads.

```text
scenario reserve-over  0.8s  exit 0  4 events
  0012/R-1   PASS  expect: reserve-over → order.reserve.refused{reason=stock}
  0012/R-1   PASS  expect: reserve-over → scenario.exit{code=0}
  0012/R-2   FAIL  expect: reserve-over → stock.level{after=3}
        A refused reservation leaves stock unchanged.
        trace: stock.level after=0 before=3 sku=a1
  0012/R-2   PASS  absent: reserve-over → order.reserved
        uncited markers: cache.hit
        trace drifted from its baseline:
        - stock.level after=3 before=3 sku=a1   [0012/R-2]
        + stock.level after=0 before=3 sku=a1   [0012/R-2]

3/4 checks pass, trace drift in: reserve-over
```

`--json` prints the same report as one JSON document, for hooks and CI.

| Exit | Meaning |
|---|---|
| 0 | every check passes and no trace drifted |
| 1 | a check failed |
| 2 | every check passes, but a trace drifted from its baseline |
| 3 | could not run: no `.telltale/`, a malformed intent file, a scenario that timed out |

### Checks

- A check `S → m` under `expect` holds when scenario `S`'s trace has a line
  with marker `m`; under `absent`, when it has none. `->` works as the arrow.
- `m{k=v}` also needs field `k` equal to `v`; `m{k~v}` needs it to contain `v`.
  Every condition must hold on the same line.
- Every trace ends with `scenario.exit{code=N}`: a refusal is behaviour too.
- Traces are normalized so they are equal across runs: times, ids and
  durations are dropped, the scratch directory reads `$TMP`, and ULIDs and
  UUIDs read `<id>`. `.telltale/ignore` drops more, one `marker NAME` or
  `field KEY` per line.
- `uncited markers` lists what a scenario emitted that no requirement checks:
  behaviour nobody asked for, or a requirement nobody wrote down.

### Writing requirements that hold

From the first spike ([docs/spikes/001-morzer.md](docs/spikes/001-morzer.md)):

1. **A log only shows what the code chose to log.** A side effect it does not
   log needs a probe in the scenario: hash the files before and after, and
   print the result as a JSON line.
2. **Pair every refusal with an acceptance.** Code that refuses everything
   passes a requirement that only says "bad input is refused".
3. **Make the log carry what requirements check.** An event that logs only its
   kind cannot be told apart from another of the same kind.

## Install

```sh
go install github.com/morzecrew/telltale/cmd/telltale@latest
```

## With Claude Code

Install the binary, then the plugin from this repository's marketplace:

```sh
go install github.com/morzecrew/telltale/cmd/telltale@latest
```

```text
/plugin install telltale --marketplace morzecrew/telltale
```

Requirements are approved in two ways: you lock them on a branch, or they are
merged. A repository where nothing is approved behaves as if the plugin were
not there. Otherwise:

1. `/telltale:pin` writes the change's intent and scenarios before any code,
   in new files beside the approved ones, runs `telltale verify` to show the
   new checks fail, and stops for you.
2. You review them and run `telltale lock` in your own terminal. It records a
   digest of every file in `.telltale/` for this branch. Once merged, the
   files stay approved on every branch cut afterwards, with no lock: the base
   a branch was cut from approves what it carries.
3. The session cannot edit an approved file, add an ignore file or a
   baseline, or run `telltale lock`, `unlock` or `accept`. It can add
   requirement and scenario files: drafts, until you lock them.
4. When the session tries to finish, the Stop hook sends it back while the
   working tree has no passing `telltale verify` run, or while an approved
   file changed. When only drafts fail, it lets the session stop and asks you
   to review them. It sends the session back at most three times in a row,
   and not twice for the same working tree: a session that stops again
   without changing a file has an answer the hook cannot give, often that a
   check is wrong. A session that changed nothing is never held.
5. On the first green run, it asks the session to run the `telltale:critic`
   subagent and wait for it; the critic runs its own probes and judges each
   requirement. A session that stops before the critic reports is sent back
   once more to wait for the verdict; if it stops again, you are told the
   critic did not report.

`telltale status` shows what is approved and how, what changed, the drafts,
and the last run on the working tree; `telltale unlock` removes the pin. The
base is the merge base of HEAD with the remote's default branch
(`origin/HEAD`, else `origin/main` or `origin/master`); a local commit
approves nothing, since a session can make one. Without a remote,
`TELLTALE_BASE` names the base commit. Pins live in the git directory; where
telltale cannot write it, as in a sandbox that mounts it read-only,
`TELLTALE_PIN_DIR` names a directory for this repository's pins instead.
A pin belongs to the checked-out branch, so a detached HEAD cannot be pinned;
where the checkout is a commit by design, as in a CI job or a sandbox,
`TELLTALE_BRANCH` names the branch it pins under.

The hooks never run a scenario. They run outside Claude Code's sandbox, so the
session runs `telltale verify` itself, under its own sandbox and permissions;
verify records the result against the working tree's content in
`.telltale/cache/`, which git ignores, and the Stop hook reads that record.

Limits: the guard sees tool calls, so a shell command can still write to
`.telltale/`; the Stop hook catches that by digest. A session that forges a
run record by hand, runs `lock` under another name for the binary, or deletes
the remote branch the base is read from is not caught. telltale keeps an
honest session on track; it is not a jail. A clone without the remote's
default branch, as a shallow CI checkout usually is, has no base, so nothing
merged is enforced there unless `TELLTALE_BASE` names it.

## Status

Pre-alpha. What telltale is for, what it will not do, and the roadmap are in
[docs/charter.md](docs/charter.md). Progress:

- [x] `verify` and `accept`, text and JSON reports
- [x] Claude Code adapter: a skill that writes the intent and scenarios before
      the code, a Stop hook that keeps the session working while a check
      fails, a hook that keeps the session from editing what was pinned, and
      a critic agent that probes the change
- [ ] measured against a plain Claude Code session before it is called useful
- [ ] drift on pull requests: governed drift, uncited markers, requirements
      whose markers no longer fire

The design is in [docs/architecture.md](docs/architecture.md).

## Licence

MIT
