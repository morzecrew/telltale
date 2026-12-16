# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- ...

### Changed

- ...

### Deprecated

- ...

### Removed

- ...

### Fixed

- ...

### Security

- ...

## [0.8.0] - 2026-12-16

### Added

- telltale runs in dsh as a bundle installed beside dsh's Claude Code hooks bridge, with the same hooks and skills; the owner's commands are `/telltale-run`, `/telltale-settle` and `/telltale-status`. The README names what the bridge cannot carry.

## [0.7.1] - 2026-12-13

### Fixed

- `telltale review`, and every command that reads git's output, no longer crashes on a change holding bytes that are not UTF-8, such as a Latin-1 file committed as text. Such bytes read as the replacement character.

## [0.7.0] - 2026-12-13

### Added

- `/telltale:run` can be handed to a background agent or a subagent, not only typed by the owner, so phases can run in parallel, each in its own worktree. A run that cannot start the reviewing subagent stops before the review and leaves it to the session that started it.

## [0.6.0] - 2026-12-13

### Added

- A fix made straight from an issue, outside any phase, logs what it departs from in the spec's `p0`, with no plan and no review. The `spec-log` skill says how, and an edit outside a phase shows the `p0` command beside the row.

### Changed

- `p0` is the spec's log outside any phase, holding a fix's departures as well as an audit's findings. `telltale render` titles it so, and a halt logged there says the owner decides.

## [0.5.0] - 2026-12-13

### Added

- The hooks refuse edits to the Markdown logs `telltale migrate` kept as written (`.telltale/logs/`, a spec's `logs/`), and to new files beside them, and point at logging the work in a phase instead.

- `telltale done` says when the spec's Status line still reads Draft, and the line to set; `/telltale:run` reports it last.

### Fixed

- A spec with a logged phase counts as past Draft whatever its Status line says, so adding a `LOCKED` row to it is the owner's act. Before, a built spec left at Draft took new `LOCKED` rows from any session.

## [0.4.0] - 2026-12-13

### Added

- `/telltale:settle NNNN` puts each proposal and each choice made on the owner's behalf to the owner, and applies the answers. With no number it walks every spec that waits.

- `/telltale:status`, and `telltale pending` with no number, list every spec that waits for the owner and the share of proposals answered. They also flag a Status line still at Draft once a phase is logged, and code under `LOCKED` rows changed since the spec last did.

- `telltale row decline --from pN#K` also declines a choice made on the owner's behalf: the row stands as written.

- The README shows how to run `telltale` outside Claude Code: a launcher that finds the newest installed version on each run, and a CI step.

### Changed

- `telltale pending NNNN` also lists the choices made on the owner's behalf in every phase. A choice leaves the list once its row has changed since, and a migrated log's entries are left out.

## [0.3.0] - 2026-12-13

### Added

- `telltale migrate --from torve` moves torve's specs, archive included, into `.telltale/specs/`. Each row keeps its number, so code that cites `S-0003/D-1` still names Spec 0003 row 1. It needs PyYAML to read torve's files.

- `telltale row add NNNN --from pN#K` takes the row as the proposal wrote it, graded as the proposal starts (`ASSUMED: ...`); `--grade` and `--text` still override it.

- Evidence in another repository, pinned to a commit: `../other@1a2b3c4:path:line`. The command checks that the commit holds the file and the lines.

- `telltale review --also ../other@COMMIT` (or `A..B`, repeatable) adds a phase's change in another repository to the reviewer's diff.

### Changed

- A session's `telltale ... --owner` call goes to the owner's permission prompt instead of being refused, so the owner approves their act instead of pasting it. Where nobody is asked (`bypassPermissions`, `dontAsk`, or an unknown mode), it is still refused.

- The owner can answer a halt while its phase stays active: `row amend`, `row grade`, `row add` and `row decline` with `--owner` no longer wait for `telltale done`. The session's own row changes still do.

- A refused `telltale log add` lists every problem at once, and says how to fix the evidence: a command in backticks, the tracked file a bare name may mean.

- Evidence that is a bare path outside the repository is refused: cite the file pinned to a commit instead (`../other@1a2b3c4:path:line`).

### Fixed

- `telltale done` and `telltale status` no longer list a halt or a choice whose proposal the owner already answered.

- `telltale migrate` suggests `telltale audit` only when it migrated rows.

## [0.2.0] - 2026-12-12

### Added

- `telltale audit` checks the code as it stands against each `LOCKED` row,
  outside any phase: once after `telltale migrate`, and whenever code changed
  with no phase. Each contradiction a fresh subagent finds is logged in `p0`,
  the spec's audit log, and waits in `telltale pending` for the owner.

- `telltale row amend --from pN#K` answers a proposal by amending the row it
  is about, so `pending` stops listing it.

- `decisions.yaml` and each new phase log open with a comment that names the
  `telltale` command that writes them and what each grade asks. An agent
  without the plugin reads the files right and leaves them alone, where before
  it wrote log entries by hand that `telltale check` refused.

### Changed

- Every refusal names the next step: the command to run, the flag to give or
  drop, or the values allowed.

- `telltale check`, `telltale done` and the stop hook end with a hint when a
  YAML file was edited by hand: undo the edit and make the change with the
  command.

### Fixed

- `telltale migrate` reads a decision table whose text column is headed
  `Row`. Its rows came out with no text before, and failed the check.

## [0.1.0] - 2026-12-12

### Added

- telltale is a Claude Code plugin: install it with `/plugin marketplace add morzecrew/telltale` and `/plugin install telltale@telltale`. It needs `python3` 3.9 or newer and `git`, and no binary.

- A spec is a folder, `.telltale/specs/NNNN-slug/`: `design.md` holds the prose, `decisions.yaml` the rows graded `LOCKED`, `ASSUMED` or `OPEN`, and `phases/pN.yaml` the log of phase N.

- The `telltale` command writes the rows and the log entries: `new`, `row add|grade|amend|decline`, `log add|note`. An entry gets its row's grade, its instant and the action the grade allows, and evidence that cannot be located is refused, so a malformed entry cannot be written.

- `telltale pending NNNN` lists the proposals no row or decline has answered; an accepted row names its entry with `--from pN#K`.

- `telltale check` checks every spec; with `--base REF` it also refuses a rewritten log entry, a removed row or a row changed without history, and a `LOCKED` row whose `--path` files changed with no entry citing it.

- `telltale render NNNN` prints a spec with its rows and logs as Markdown, for people.

- `telltale --version` prints the plugin's version.

- `telltale rows PATH` lists the rows, across every spec, that govern a file or directory, so an agent reading code can find its contract without editing it.

- `telltale migrate` moves Markdown RFCs, `rfcs/NNNN-*.md` and `logs/rfc-NNNN-pN.md`, into `.telltale/specs/` word for word, rewriting links across the repository.

- The `spec-writer` and `spec-log` skills, written for the command. Their names differ from the Markdown-era `rfc-writer` and `flag-dont-flip` a repository may still carry, so the two never answer to one name.

- `telltale start NNNN pN` makes a phase active: `log add`, `log note` and the new `log plan` may leave out the spec and phase, `telltale status` reports it, and `telltale done` checks it before ending it. Until its plan is logged, code edits are refused; until it ends, its spec is read-only.

- `/telltale:run NNNN pN` runs one phase from start to finish without supervision: start, plan, build, log, check, done, report.

- The first time a session or a subagent edits a file a row governs, the row and what its grade asks are put in front of it, whether the file was written with an edit tool or from the shell.

- A choice carries its options and a lean: `--option` and `--lean` on an `OPEN` row are the author's advice, shown to the builder at edit, and on a log entry what the builder passed over. `telltale done` lists every choice made on the owner's behalf, to flip; grading a row settles its options.

- `telltale review` prints a brief for a fresh subagent to compare a phase's whole diff with its spec and list each departure; `telltale done` refuses a phase that changed files until `telltale review --done` records what the review found.

- Subagents started during an active phase are given its rows and how to log. A subagent's stop is blocked once while a file it edited is governed by a `LOCKED` row no entry cites; `--by` names the writer of an entry.

- Hooks: a hand edit to a `.telltale/**/*.yaml` file is refused with the command to use instead; `--owner`, which changes a `LOCKED` row, is refused from a session; a `design.md` is checked as it is written; and a session cannot stop, the first time, while a spec it touched fails its check.

[unreleased]: https://github.com/morzecrew/telltale/compare/v0.8.0...HEAD
[0.8.0]: https://github.com/morzecrew/telltale/compare/v0.7.1...v0.8.0
[0.7.1]: https://github.com/morzecrew/telltale/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/morzecrew/telltale/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/morzecrew/telltale/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/morzecrew/telltale/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/morzecrew/telltale/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/morzecrew/telltale/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/morzecrew/telltale/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/morzecrew/telltale/releases/tag/v0.1.0
