# Working in telltale

## Commands

```sh
gofmt -l .                 # must print nothing
go vet ./...
go test -race ./...
go build ./cmd/telltale
```

## Rules

- `internal/core` imports no adapter and does no I/O: no `os`, no `os/exec`.
  A new capability that touches the host is a port in `core/ports.go` and an
  adapter under `internal/adapters/`. See `docs/architecture.md`.
- A harness reaches telltale through the CLI: the `--json` report, or
  `telltale hook <harness> <event>`. A harness's decisions live in
  `internal/harness/<name>`, which imports `core` and no adapter;
  `cmd/telltale` wires them to the adapters.
- New logic carries its test. A bug fix carries the test that failed before it.
- Commit messages and pull request titles follow the `gitmoji-conventional`
  skill; check one with
  `python3 .agents/skills/gitmoji-conventional/scripts/check_commit_msg.py --file MSG`.
- A user-visible change adds a `CHANGELOG.md` entry under `[Unreleased]`,
  following the `keep-a-changelog` skill.
- Public text (commits, pull requests, issues, docs) names no machine: no home
  paths, hostnames, ports or addresses.
