# Working in telltale

telltale is a Claude Code plugin: `plugin/` is what installs, everything else
is for working on it.

## Commands

```sh
cd tests && python3 -m unittest discover -s . -p 'test_*.py'
claude plugin validate --strict plugin
claude plugin validate --strict .claude-plugin/marketplace.json
python3 .agents/skills/keep-a-changelog/scripts/validate_changelog.py --house-rules CHANGELOG.md
```

## Rules

- [docs/charter.md](docs/charter.md) is what telltale is for. A pull request
  names the goal it moves (G1 to G4) and the cheapest check that shows it; a
  change outside the charter's scope waits for the charter to change first.
- The scripts and hooks use the Python standard library only, and a hook that
  cannot run lets the session carry on.
- `plugin/skills/` holds skills that started in morzecrew/agent-skills. A
  change of general value is offered there too.
- New logic carries its test. A bug fix carries the test that failed before it.
- Commit messages and pull request titles follow the `gitmoji-conventional`
  skill; check one with
  `python3 .agents/skills/gitmoji-conventional/scripts/check_commit_msg.py --file MSG`.
- A user-visible change adds a `CHANGELOG.md` entry under `[Unreleased]`,
  following the `keep-a-changelog` skill.
- Public text (commits, pull requests, issues, docs) names no machine: no home
  paths, hostnames, ports or addresses.
