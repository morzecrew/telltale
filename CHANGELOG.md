# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- An RFC is a folder, `.telltale/rfcs/NNNN-slug/`: `design.md` holds the prose, `decisions.yaml` the rows graded `LOCKED`, `ASSUMED` or `OPEN`, and `phases/pN.yaml` the log of phase N.

- The `telltale` command writes the rows and the log entries: `new`, `row add|grade|amend|decline`, `log add|note`. An entry gets its row's grade, its instant and the action the grade allows, and evidence that cannot be located is refused, so a malformed entry cannot be written.

- `telltale pending NNNN` lists the proposals no row or decline has answered; an accepted row names its entry with `--from pN#K`.

- `telltale check` checks every RFC; with `--base REF` it also refuses a rewritten log entry, a removed row or a row changed without history, and a `LOCKED` row whose `--path` files changed with no entry citing it.

- `telltale render NNNN` prints an RFC with its rows and logs as Markdown, for people.

- `telltale migrate` moves `rfcs/NNNN-*.md` and `logs/rfc-NNNN-pN.md` into `.telltale/` word for word, rewriting links across the repository.

- The `rfc-writer` and `flag-dont-flip` skills, written for the command.

- Hooks: a hand edit to a `.telltale/**/*.yaml` file is refused with the command to use instead; `--owner`, which changes a `LOCKED` row, is refused from a session; a `design.md` is checked as it is written; and a session cannot stop, the first time, while an RFC it touched fails its check.

### Changed

- telltale is a plugin only: install it with `/plugin marketplace add morzecrew/telltale` and `/plugin install telltale@telltale`. It needs `python3` and `git`, and no binary.

### Removed

- The log-trace engine: the Go binary, `.telltale/` intent, scenario and trace files, the `/telltale:pin` skill, the critic subagent and the hooks that guarded pinned files. Measured against a plain session it caught almost nothing the change's own tests missed, at about 1.8 times the cost.
