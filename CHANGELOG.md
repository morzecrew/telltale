# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `telltale verify` runs each scenario, judges every requirement's checks against the log trace it printed, and reports drift from the accepted baseline, naming the requirements a changed line touches. It exits 0 on a pass, 1 on a failed check, 2 on drift alone and 3 when it cannot run.

- `telltale accept` writes each scenario's trace as its new baseline, so a change in behaviour reaches review as a diff.

- `--json` prints the verify report as one JSON document, for hooks and CI.

- Requirement ids are reported with their intent file's number, `0012/R-1`, so two changes can each have an R-1. Intent files are named `NNNN-slug.yaml`, and two files with one number stop the run.

- Intent files are YAML, decoded strictly: an unknown key, a malformed check, a duplicate requirement id, a requirement without checks or a stray file in `.telltale/intent/` stops the run, naming the file and line.

- Traces are normalized to be equal across runs: times, ids and durations are dropped, the scratch directory and minted ULIDs and UUIDs are masked, and an ignore file drops chosen markers and fields.

- A scenario that outlives its timeout is killed with every process it started, so a background child cannot hold the run open.

- `telltale lock` pins `.telltale/` on the current branch by digest, `unlock` removes the pin, and `status` shows it with the last run on the working tree. On a pinned branch, `verify` fails when a pinned file changed, and `accept` refuses unless only baselines changed.

- A requirement can cite the decision it comes from, `cites: path#anchor`, a Markdown heading or a YAML entry. The report shows the grade the decision gives, and marks the requirement stale when its decision changed since the requirement was approved.

- Requirements merged into the remote's default branch stay approved on every branch cut from it, with no lock. `TELLTALE_BASE` names the base commit where there is no remote.

- New requirement and scenario files are drafts until a person locks them: the session may write them, and the Stop hook lets it stop when only drafts fail and asks the person to review them.

- `TELLTALE_PIN_DIR` keeps a repository's pins outside its git directory, for a sandbox that mounts the git directory read-only.

- `TELLTALE_BRANCH` names the branch a detached HEAD pins under, for a CI job or a sandbox that checks out a commit.

- `telltale verify` records each full run against the working tree's content, so a hook can tell whether the tree it sees was verified and how it fared.

- A Claude Code plugin: `/telltale:pin` writes requirements and scenarios before the code, hooks keep the session from editing what is pinned and from finishing while a check fails, and a critic subagent probes the change before the session finishes.

- The Stop hook sends a session back once per working tree: one that stops again without changing a file is let go, and the user is told the checks still fail.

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
