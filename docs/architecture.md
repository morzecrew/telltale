# Architecture

telltale is a core with ports, and adapters around it. The core never imports
an adapter; an adapter never imports another.

```text
                    driving side                              driven side
   Claude Code hooks ─► harness/claudecode ─┐           ┌─ shell.Runner    (bash on the host)
   other harnesses ─────────────────────────┼─► core ───┼─ jsonl.Decoder   (JSON-lines logs)
   CI, a person ─► cmd/telltale (CLI, --json)┘           ├─ workspace.FS    (.telltale/ files)
                                                        └─ gitstate.Git    (pins, run records)
```

`cmd/telltale` is the composition root: the only package that imports both a
harness and the adapters.

## The core (`internal/core`)

The domain and the use cases: requirements and the check grammar, traces
normalized from log records, `Verify`, and the report. It holds no `os/exec`
and no file I/O, so every rule in it is tested with fakes. The intent file's
format is the workspace adapter's: it decodes YAML into requirements.

## Ports

| Port | Does | Adapter today | Later |
|---|---|---|---|
| `Runner` | runs one scenario, returns its output and exit | `shell`: bash in the repository root, its own process group, a timeout | a devcontainer, a docker run |
| `Decoder` | turns output into log records | `jsonl`: one JSON object per line | logfmt, OTLP |
| `Workspace` | reads intent, scenarios and ignore rules; reads and writes baselines; digests its files | `workspace.FS` on `.telltale/` | none planned |
| `State` | keeps a branch's pin, names the working tree's content, records each full verify run | `gitstate.Git`: pins in the git directory, run records in `.telltale/cache/` | none planned |

## Harnesses

A harness reaches telltale through the CLI, never through Go: `--json` for a
report, `telltale hook <harness> <event>` for a hook. The hook's decisions
live in `internal/harness/<name>`, pure functions from what the hook read to
what it answers, tested without a session; `cmd/telltale` does the reading.

Claude Code is the first harness (`internal/harness/claudecode`,
`plugins/claude-code/`):

| Hook | Event | Does |
|---|---|---|
| guard | PreToolUse on Edit, Write, MultiEdit, NotebookEdit, Bash | denies writes into a pinned `.telltale/` and into the git directory's telltale state, and `telltale lock`, `unlock` or `accept` from the session |
| stop | Stop | sends the session back while a pinned file changed or the working tree has no passing run, at most three times in a row and once per working tree; on the first green run, asks for the critic |
| subagent-stop | SubagentStop | remembers that the critic ran |

A pin is a person's act, written outside any sandbox, so it lives in the git
directory, shared by every worktree. A run record is written by `telltale
verify` wherever the session runs it, so it lives in the worktree, in a cache
directory that ignores itself, and is keyed by a name for the working tree's
content that staging and committing do not change.

## Isolation

telltale adds none of its own. A scenario runs where the harness runs
commands: under Claude Code, inside its sandbox. That is why no hook runs a
scenario: hooks run outside the sandbox with the user's full access. The
session runs `telltale verify` through its own shell, and the Stop hook only
reads the record that run left. A scenario that needs a container starts one
itself, or a `Runner` adapter does it for every scenario.
