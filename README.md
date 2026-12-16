# telltale

A Claude Code plugin for design documents that agents execute. A spec carries
graded decision rows; each phase built from it keeps a log of every place the
build departed from it; the author folds the accepted proposals back in as rows,
so the next phase starts from a document that already says what the code taught.

The files are for agents first. A program writes the parts with a shape, the
rows and the log entries, so they are always valid and only ever grow; people
read them through `telltale render`.

## Install

```text
/plugin marketplace add morzecrew/telltale
/plugin install telltale@telltale
```

It needs `python3` 3.9 or newer (the one macOS ships will do) and `git`;
nothing else is installed. The `telltale` command
is on the Bash tool's PATH while the plugin is enabled; to run it in your own
terminal or in CI, see [Outside Claude Code](#outside-claude-code).

## Layout

```text
.telltale/specs/0014-session-storage/
  design.md          the prose: scope, current state, design, phasing; edited by hand
  decisions.yaml     the graded rows, each change kept in its history; telltale row
  phases/p2.yaml     what phase 2 found, entry by entry; telltale log
  phases/p0.yaml     outside any phase: an audit's findings, a fix's departures
```

Each YAML file opens with a comment that names the command that writes it and
what each grade asks, so an agent without the plugin reads the files right and
leaves them alone.

## The loop

1. **Write the spec** with the `spec-writer` skill: `telltale new "Title"`, the
   prose, then rows with `telltale row add 14 --grade ASSUMED --text "..."`. A
   value the design depends on is written out, never pointed at; a row that
   governs files names them with `--path`. An `OPEN` row may carry the
   alternatives (`--option`) and the author's `--lean`.
2. **Build a phase** with the `spec-log` skill, or hand it over whole with
   `/telltale:run 14 p2`, which a session can also give to a background agent;
   phases run in parallel take a worktree each. `telltale start 14 p2` makes the
   phase active: code edits wait for `telltale log plan`, the spec is read-only
   until `telltale done`, and every departure, open choice settled and gap
   filled is logged with `telltale log add ...`. The command copies the row's
   grade, stamps the instant, derives the action the grade allows (a `LOCKED`
   row halts), and refuses evidence nobody can locate. Short of a halt the
   builder does not stop to ask: an entry names what it passed over (`--option`)
   and its pick (`--lean`). Before the end, `telltale review` hands a fresh
   subagent the spec and one diff of the phase, to list the departures the
   builder did not notice; each is fixed or logged. A phase whose code lives
   partly in another repository adds that change with `--also ../other@COMMIT`,
   and cites its files as `../other@COMMIT:path:line`. `telltale done` checks
   the phase, and that a phase which changed files recorded its review, before
   it ends it, then lists every choice made on the owner's behalf, for the owner
   to flip any of them. A fix made straight from an issue is no phase: when an
   edit shows it a row, each departure goes in that spec's `p0` (`telltale log
   add 14 p0 ...`), with no plan and no review.
3. **Reconcile**: `telltale pending 14` lists the proposals no row has answered
   and the choices made on the owner's behalf that no row has settled since;
   the author accepts a proposal as written with `telltale row add 14 --from
   p2#3` or declines it with a reason, and keeps or flips a choice by writing it
   into its row. `/telltale:settle 14` puts each one to the owner and applies
   the answers. Rows are never removed or renumbered. A halt waits for the
   owner, not for the phase to end: their `row amend ... --from` answers it
   while the phase stays active. `telltale pending` alone, or
   `/telltale:status`, lists every spec that waits, the share of proposals
   answered, and what has fallen behind: a Status line that still says Draft
   once a phase is logged, and code under `LOCKED` rows changed in commits
   since the spec last changed.
4. **Audit**, after a migration or when code changed outside any phase:
   `telltale audit 14` hands a fresh subagent one question, whether the code as
   it stands holds each `LOCKED` row. Each contradiction it reports, once
   confirmed, is logged in `p0`, the spec's log outside any phase, as a
   proposal that `pending` lists until the owner amends the row (`telltale row
   amend 14 2 ... --from p0#1`) or declines the proposal and changes the code.
   `telltale audit` alone lists the specs with `LOCKED` rows and when each was
   last audited.

## What runs on its own

| Hook | When | What it does |
|---|---|---|
| `SessionStart` | A session opens in a repository with specs | One line: where the specs are and which commands write them. |
| `PreToolUse` | A session edits a `.telltale/**/*.yaml` file by hand, or a Markdown log `telltale migrate` kept as written (`.telltale/logs/`, a spec's `logs/`) | Refuses, and names the command to use. |
| `PreToolUse` | A session passes `--owner` | Changing a `LOCKED` row is the owner's act: the call goes to the permission prompt, whose approval is that act. Where no person is asked (`bypassPermissions`, `dontAsk`), it is refused; in a `-p` run, whatever answers that run's prompts answers it. |
| `PreToolUse` | During an active phase: a code edit before the plan is logged, or an edit to the phase's own `design.md` | Refuses, and says what to do first. |
| `PreToolUse`, `PostToolUse` | A session or subagent first edits a file a row governs (`--path`), with an edit tool or from the shell | Puts the row and what its grade asks in front of it, once per agent. Code written from the shell before a phase's plan is sent back. |
| `PostToolUse` | A session writes a `design.md`; during an active phase, any edit | Checks the design; a problem goes back at once. Notes which agent edited which file. |
| `SubagentStart`, `SubagentStop` | A subagent starts or finishes during an active phase | Gives it the rows and how to log; blocks its stop once while a file it edited is governed by a `LOCKED` row no entry cites. |
| `Stop` | The session is about to end | Checks the specs the branch touched: the rules, append-only against the base, and silence (a `LOCKED` row's files changed with no entry citing it). Blocks the stop once with the problems. |

A hook that cannot run (no git, a malformed event) lets the session carry on.

## Commands

`telltale --help` lists them all. Reading: `list`, `show NNNN [ROW|pN]`,
`pending [NNNN]`, `render NNNN`, `rows PATH` (the rows that govern a file),
`check [--base REF]`, `status`, `audit [NNNN] [--done SUMMARY]`. A phase:
`start NNNN pN`, `log plan|add|note`, `review [--done SUMMARY]`, `done`. The design: `new`, `row
add|grade|amend|decline`. Subagents logging one phase in one tree get distinct
entry numbers, and `--by` names the writer. `telltale migrate` moves a
repository's Markdown RFCs (`rfcs/NNNN-*.md`) and phase logs
(`logs/rfc-NNNN-pN.md`) into `.telltale/specs/`, word for word, rewriting links
across the tree; `telltale migrate --from torve` moves torve's YAML specs, rows
kept under their numbers.

## Outside Claude Code

The plugin's files sit in Claude Code's plugin cache, in a folder named for
the version, so their path changes with each update. To type `telltale` in
your own terminal, put a launcher on your PATH that finds the newest installed
version each time it runs:

```sh
mkdir -p ~/.local/bin && cat > ~/.local/bin/telltale <<'EOF'
#!/bin/sh
# telltale from the Claude Code plugin cache: the newest version installed, found on each run.
bin=$(ls -d "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"/plugins/cache/telltale/telltale/*/bin/telltale 2>/dev/null | sort -V | tail -n 1)
[ -n "$bin" ] || { echo "telltale: the plugin is not installed (in Claude Code: /plugin install telltale@telltale)" >&2; exit 1; }
exec python3 "$bin" "$@"
EOF
chmod +x ~/.local/bin/telltale
```

CI needs no Claude Code: clone a release and run the command from it.

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0 # check --base auto needs the merge base
- run: git clone --quiet --depth 1 --branch v0.7.1 https://github.com/morzecrew/telltale "$RUNNER_TEMP/telltale"
- run: python3 "$RUNNER_TEMP/telltale/plugin/bin/telltale" check --base auto
```

`telltale pending --check` there also fails while a proposal waits.

## On dsh

telltale also runs in [dsh](https://github.com/deepseek-ai/deepseek-harness),
DeepSeek's harness, as a dsh bundle: dsh's Claude Code hooks bridge runs the
same hooks, and the same skills join dsh's catalog. Install it into the profile
you boot (`web`, `tui`, `headless`), with the bridge and its protocol at your
dsh version:

```sh
v=$(dsh --version)
dsh plugin --profile web add "@deepseek-ai/dsh-hooks-claude-code@$v" \
  "@deepseek-ai/dsh-hook-protocol@$v" github:morzecrew/telltale#v0.8.0
```

It installs on dsh 0.3.x and was tried on 0.3.0-rc.2. The `telltale` command is
on the agent's PATH. What differs from Claude Code is what the bridge cannot
carry:

- The owner's commands are `/telltale-run`, `/telltale-settle` and
  `/telltale-status`: dsh does not put a plugin's name before its skills'.
- The rows over a file are shown after its first edit, not before it: the
  bridge drops what a hook adds before a tool runs.
- A subagent's stop is not checked; the session's own stop still checks every
  file the branch changed.
- `--owner` is always refused from a session, since the bridge does not say
  whether a person answers the prompt: the owner runs it.

## Why this shape

telltale began as checks on the log traces a scenario prints. Measured against a
plain Claude Code session, they found almost nothing the change's own tests
missed and cost about 1.8 times as much, so they were removed. What held up was
the document. A session about to build phase n, given the spec with the earlier
phases' accepted proposals folded in, answered 93% of what it needed correctly
against 86% from the spec as first written; the raw logs on top added nothing.
A blind audit of eight real phases found the logs recorded all 48 material
departures, three only in part.

The same content as YAML, or split into this folder layout, read no worse than
Markdown: 95% and 96% correct against 92%, and worse on no question. So the
shape is chosen for writing: a program cannot write a malformed entry, and 16
of 45 hand-written logs in one repository failed their check.
[docs/charter.md](docs/charter.md) has the goals and how each is measured.

## Development

```bash
cd tests && python3 -m unittest discover -s . -p 'test_*.py'
scripts/validate-plugin.sh
```

`spec-writer` and `spec-log` started in [morzecrew/agent-skills](https://github.com/morzecrew/agent-skills).

## License

MIT
