# Spike 001: requirements judged from morzer's log

**Question.** Can requirements be checked from the log a real program writes,
instead of from tests written for them, and does that catch real bugs?

**Setup.** [morzer](https://github.com/morzecrew/morzer), a Go CLI that already
logs through `log/slog` and mirrors its engine events into the log under
`--verbose --log-format json`. Five requirements, four scenarios (`init`,
`apply --dry-run`, `release verify` on a valid and on a malformed bundle), 51
lines in all. None of them touches Docker: `apply` without `--dry-run` would
drive the host's containers, and no scenario runs it.

One change to morzer was needed first: its log mirror dropped the payload of
an event (whether a plan was a dry run, which steps it held, what a check
said), so a requirement about any of those had nothing to read. That is
[morzer#581](https://github.com/morzecrew/morzer/issues/581).

## What happened

| Change made to morzer | Result |
|---|---|
| none, verified three times | no drift |
| a dry run that writes its record to the journal | caught by R-3, **only by the scenario's own probe** (a hash of the files before and after); the program's log looked clean |
| a malformed manifest reported as an internal error | caught by R-4; the report names both changed lines |
| a refactor: identifiers renamed in the engine | every check passes, no drift |
| a step's description reworded | drift only, exit 2, no requirement cited |
| `release verify` refuses every bundle | **passed** R-4, which only said "a bad bundle is refused"; caught once R-5 said "a good bundle verifies" |

A full verify took about 3 to 5 seconds, most of it building morzer once per
scenario.

## What it taught

1. A log shows what the program chose to log. A side effect it does not log
   needs a probe in the scenario, printed as one more JSON line.
2. A requirement that only refuses is satisfied by refusing everything. Each
   needs its acceptance.
3. Coverage depends on how a program logs. `release verify` publishes no
   events, so its scenario reads the command's `--json` result instead. The
   first step in a new repository is reading what its log carries.
4. Two conditions on one field in one check overwrote each other in the
   prototype's map. Real data found it; a regression test now holds it.
5. The list of markers no requirement checks came for free, and is the start
   of drift on pull requests.
