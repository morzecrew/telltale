---
name: pin
description: Write a change's requirements as telltale log-trace checks and the scenarios that drive them, before any code, and hand them to the user to lock. Use when the user asks to pin, specify or write requirements for a change in a repository that uses telltale, or starts a change with /telltale:pin.
---

# Pin a change before writing it

You write what the change must do as checks on the logs its scenarios print.
The user reads them, runs `telltale lock`, and from then on the Stop hook keeps
the session working until they pass. You write no product code in this skill.

## 1. Know what the logs can show (about 5 minutes)

- Read `.telltale/` if it exists: intent files, scenarios, `ignore`.
- Find how the code logs. A record's marker is its `kind`, else `msg`, else
  `event`; its other fields are what a check can condition on.
- Run an existing scenario, or the program with JSON logs, and look at real
  records. Write checks against markers you have seen, or against log lines
  the change will add.
- When the behaviour is a side effect the code does not log (a file written,
  a row stored, a request sent), plan a probe: the scenario measures it and
  prints one JSON line, for example
  `echo "{\"kind\":\"probe.fs\",\"hash\":\"$(find "$TELLTALE_TMP/repo" -type f | sort | xargs sha256sum | sha256sum | cut -c1-12)\"}"`.
  Print the value the program produced, trimmed of its final newline and
  nothing else, and build the line with a JSON encoder (`jq -n --arg`,
  `python3 -c 'import json, sys; ...'`) when it may hold quotes or newlines.
  A value reshaped by `tr` or `sed` is one your check cannot predict, and
  you will find that out only after the files are locked.

## 2. Write the intent

One file per change: `.telltale/intent/NNNN-short-slug.yaml`, the next free
number. The files already in `.telltale/` are approved, merged or locked:
leave them as they are, and if one is wrong for this change, say so when you
hand over. Ids are `R-1`, `R-2` within the file; reports call them `0003/R-1`. Each requirement is one sentence a user would recognise, with its
checks under `expect` and `absent`; `context` is optional prose for people.
When the change comes from a written decision, a design document, a decision
record or a spec, `cites` names it, `path#anchor` from the repository root;
the anchor is a Markdown heading's slug or a YAML entry's `id`. Cite the
section the requirements come from, so a reviewer reads them against it and
telltale can say when it changes. Put it on a requirement when the file's
requirements come from different sections.

```yaml
title: Dry run changes nothing
context: |
  Why the change, in a few lines. Nothing reads this but people.
cites: docs/design.md#dry-run
requirements:
  - id: R-1
    text: A dry run plans every step and runs none.
    expect:
      - dry-run → plan{dry_run=true}
      - dry-run → probe.fs{hash=unchanged}
    absent:
      - dry-run → step.started
  - id: R-2
    text: A real run still runs the plan.
    expect:
      - apply → step.started
```

Quote a value that holds `: ` or ` #`, or starts with a backtick. Decoding is strict: an unknown key, a
malformed check or a requirement without checks stops `telltale verify`.

Rules that make a check worth having:

1. **Pair every refusal with an acceptance.** Code that refuses everything
   passes "bad input is refused". For each `absent:` or refusal, write the
   scenario where valid input goes through.
2. **Check the field that tells right from wrong.** `plan` alone also passes a
   real run; `plan{dry_run=true}` does not. `k=v` is equality, `k~v` contains.
3. **Never check volatile values.** Times, ids, durations and the scratch path
   are normalized away; do not condition on them.
4. **Every trace ends with `scenario.exit{code=N}`.** Check it when the exit
   code is part of the behaviour.
5. **Take every expected value from a source.** The document's own words,
   the code that produces the value today, or the installed program printing
   it. A spelling, a case, a type name or a format written from memory is the
   commonest reason a locked check turns out wrong: the user has to unlock,
   and you write the check twice. When a value depends on a library or the
   database underneath, run it once and copy what it prints.

## 3. Write the scenarios

`.telltale/scenarios/<name>.sh`, one per situation the checks name. Each runs
from the repository root with bash and a fresh scratch directory in
`$TELLTALE_TMP`:

- build into `$TELLTALE_TMP`, run there, print the JSON logs to stdout or
  stderr;
- touch nothing outside `$TELLTALE_TMP`: no services, no network, no
  containers on the host;
- be deterministic: same code, same trace.

## 4. Prove the checks can fail

Run `telltale verify`. Before the code exists, every check about new
behaviour must FAIL. A check that already passes proves nothing about the
change: tighten it, or say plainly that it guards behaviour that exists today.
Read the trace line each failing check was compared with: it must fail
because the behaviour is missing, not because the probe prints the value in
a shape the check does not expect.
Exit 3 means the workspace does not parse or a scenario cannot run: fix that
first.

## 5. Hand it to the user

Show the user the intent file, each scenario, and the `telltale verify`
output, and say which checks fail and why that is expected. Then stop and ask
them to review it and run, in their own terminal:

```sh
telltale lock
```

Do not run `telltale lock`, `unlock` or `accept` yourself: approving the
requirements is the user's act, and the hooks refuse it. Do not start the
implementation until the user says the branch is locked.

## After the lock

- `.telltale/` is read-only for the session. If a requirement turns out wrong,
  stop and tell the user; they unlock, edit and lock again.
- Before you finish, run `telltale verify` and make every check pass. The Stop
  hook reads that run and sends you back while a check fails on the current
  tree.
- New scenarios have no baseline until the user runs `telltale accept` and
  commits `.telltale/traces/`.
