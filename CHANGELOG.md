# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `telltale verify` runs each scenario, judges every requirement's checks against the log trace it printed, and reports drift from the accepted baseline, naming the requirements a changed line touches. It exits 0 on a pass, 1 on a failed check, 2 on drift alone and 3 when it cannot run.

- `telltale accept` writes each scenario's trace as its new baseline, so a change in behaviour reaches review as a diff.

- `--json` prints the verify report as one JSON document, for hooks and CI.

- Traces are normalized to be equal across runs: times, ids and durations are dropped, the scratch directory and minted ULIDs and UUIDs are masked, and an ignore file drops chosen markers and fields.

- A scenario that outlives its timeout is killed with every process it started, so a background child cannot hold the run open.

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
