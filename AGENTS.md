# Working in telltale

telltale is a Claude Code plugin: `plugin/` is what installs, everything else
is for working on it.

## Commands

```sh
cd tests && python3 -m unittest discover -s . -p 'test_*.py'
scripts/validate-plugin.sh
ruff check .
pyright
python3 .agents/skills/keep-a-changelog/scripts/validate_changelog.py --house-rules CHANGELOG.md
```

## Rules

- [docs/charter.md](docs/charter.md) is what telltale is for. A pull request
  names the goal it moves (G1 to G4) and the cheapest check that shows it; a
  change outside the charter's scope waits for the charter to change first.
- `plugin/lib/telltale/` is the package: the command (`plugin/bin/telltale`)
  and the hooks both import it, so a rule lives in one place. It uses the
  Python standard library only, YAML included (`yamlish.py`, a subset that
  reads back what it writes). A hook that cannot run lets the session carry
  on, so code the oldest supported Python cannot run fails silently: it
  supports Python 3.9, the `python3` a Mac ships, and `pyright` and CI check
  against it.
- `plugin/skills/` holds skills that started in morzecrew/agent-skills. A
  change of general value is offered there too.
- New logic carries its test. A bug fix carries the test that failed before it.
- Commit messages and pull request titles follow the `gitmoji-conventional`
  skill; check one with
  `python3 .agents/skills/gitmoji-conventional/scripts/check_commit_msg.py --file MSG`.
- A user-visible change adds a `CHANGELOG.md` entry under `[Unreleased]`,
  following the `keep-a-changelog` skill.
- A release is the owner's. A pull request moves `[Unreleased]` into
  `## [X.Y.Z] - YYYY-MM-DD` and sets `version` in
  `plugin/.claude-plugin/plugin.json`; once it merges, the owner pushes the tag
  `vX.Y.Z`, and the Release workflow publishes that section as the release
  notes.
- Public text (commits, pull requests, issues, docs) names no machine: no home
  paths, hostnames, ports or addresses.
