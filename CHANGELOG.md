# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- The `rfc-writer` skill: RFCs with a decision table graded `LOCKED`, `ASSUMED` or `OPEN`, rejected alternatives and phasing, numbered and indexed by `rfc_index.py`.

- The `flag-dont-flip` skill: a session executing an RFC halts on a `LOCKED` row it would contradict, departs from an `ASSUMED` one and decides an `OPEN` one, recording each in the phase's log, `logs/rfc-NNNN-pN.md`, checked by `log_check.py`.

- `reconcile.py NNNN` lists every proposal in an RFC's phase logs that the RFC has not answered yet; `--check` exits 2 while any is pending, for CI.

- A hook checks a log or an RFC each time the session writes one, and sends any problem straight back to the session.

- A hook keeps the session from ending while a log the branch changed fails its check; a second stop in a row goes through.

### Changed

- telltale is a plugin only: install it with `/plugin marketplace add morzecrew/telltale` and `/plugin install telltale@telltale`. It needs `python3` and `git`, and no binary.

### Removed

- The log-trace engine: the `telltale` binary, `.telltale/` intent, scenario and trace files, the `/telltale:pin` skill, the critic subagent and the hooks that guarded pinned files. Measured against a plain session it caught almost nothing the change's own tests missed, at about 1.8 times the cost.
