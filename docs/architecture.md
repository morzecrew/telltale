# Architecture

telltale is a core with ports, and adapters around it. The core never imports
an adapter; an adapter never imports another.

```text
                 driving side                         driven side
   Claude Code hooks ─┐                         ┌─ shell.Runner      (bash on the host)
   other harnesses ───┼─► cmd/telltale ─► core ─┼─ jsonl.Decoder     (JSON-lines logs)
   CI ────────────────┘   (CLI, --json)         └─ workspace.FS      (.telltale/ files)
```

## The core (`internal/core`)

The domain and the use cases: requirements and checks parsed from intent
files, traces normalized from log records, `Verify`, and the report. It holds
no `os/exec` and no file I/O, so every rule in it is tested with fakes.

## Ports

| Port | Does | Adapter today | Later |
|---|---|---|---|
| `Runner` | runs one scenario, returns its output and exit | `shell`: bash in the repository root, its own process group, a timeout | a devcontainer, a docker run |
| `Decoder` | turns output into log records | `jsonl`: one JSON object per line | logfmt, OTLP |
| `Workspace` | reads intent, scenarios and ignore rules; reads and writes baselines | `workspace.FS` on `.telltale/` | none planned |

## Harnesses

A harness reaches telltale through the CLI, never through Go: a hook runs
`telltale verify --json` and reads the exit code and the report. Adding a
harness is adding its hook scripts and manifest; the core does not change.
Claude Code is the first, and the only one until it has shown it is worth
having.

## Isolation

telltale adds none of its own. A scenario runs where the harness runs
commands: under Claude Code, inside its sandbox. A scenario that needs a
container starts one itself, or a `Runner` adapter does it for every
scenario.
