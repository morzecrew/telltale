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
  intent/0001-refuse-overstock.md   requirements and their checks, one file per change
  scenarios/reserve-over.sh         drives the behaviour and prints the log
  traces/reserve-over.trace         the accepted trace, committed
  ignore                            markers and fields that never enter a trace
```

An intent file is markdown. Lines that start with `- R-n` are requirements; the
indented `expect:` and `absent:` lines under one are its checks. Everything
else is prose for people.

```markdown
# 0012 Refuse reservations over stock

- R-1 Over-stock reservation is refused.
  expect: reserve-over → order.reserve.refused{reason=stock}
  expect: reserve-over → scenario.exit{code=0}
- R-2 A refused reservation leaves stock unchanged.
  expect: reserve-over → stock.level{after=3}
  absent: reserve-over → order.reserved
```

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
  R-1   PASS  expect: reserve-over → order.reserve.refused{reason=stock}
  R-1   PASS  expect: reserve-over → scenario.exit{code=0}
  R-2   FAIL  expect: reserve-over → stock.level{after=3}
        A refused reservation leaves stock unchanged.
        trace: stock.level after=0 before=3 sku=a1
  R-2   PASS  absent: reserve-over → order.reserved
        uncited markers: cache.hit
        trace drifted from its baseline:
        - stock.level after=3 before=3 sku=a1   [R-2]
        + stock.level after=0 before=3 sku=a1   [R-2]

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

- `expect: S → m` holds when scenario `S`'s trace has a line with marker `m`;
  `absent: S → m` holds when it has none.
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

## Status

Pre-alpha. The plan, in order:

- [x] `verify` and `accept`, text and JSON reports
- [ ] Claude Code adapter: a skill that writes the intent and scenarios before
      the code, a Stop hook that keeps the session working while a check
      fails, a hook that keeps the session from editing what was pinned, and
      a critic agent that probes the change
- [ ] measured against a plain Claude Code session before it is called useful
- [ ] drift on pull requests: governed drift, uncited markers, requirements
      whose markers no longer fire

The design is in [docs/architecture.md](docs/architecture.md).

## Licence

MIT
