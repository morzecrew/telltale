---
name: run
description: Run one phase of a telltale spec from start to finish without supervision — start it, plan, build, log every divergence, check, end it, report. Invoked as /telltale:run NNNN pN.
argument-hint: NNNN pN
disable-model-invocation: true
---

# Run a phase: $ARGUMENTS

Work through these steps in order, without asking anyone; nobody is watching. The
rules for what to do when the code contradicts a row are the `spec-log`
skill's: load it first.

1. `telltale start $ARGUMENTS`. It prints the rows; read the design with
   `telltale show` and the file it names. Read the rejected alternatives.
2. Plan, then `telltale log plan "..."`: the files you will touch, the row
   behind each non-trivial choice, and the decisions the spec does not settle.
   Code edits are refused until the plan is logged. Three or more load-bearing
   unsettled decisions: the spec is not ready. Note that, `telltale done`, report,
   and stop.
3. Build. Log each divergence before acting on it (`telltale log add ...`). When
   an edit shows you the row that governs a file, that row is the contract for
   the edit. Short of a `STOP`, never ask: decide, log with `--option` and
   `--lean`, carry on. A command that answers `STOP` ends the build: go to step 5.
4. Subagents only for work split by file, each told which files are its own.
   They are given the rows and log for themselves.
5. Run the tests the phase touches. Then `telltale review`, with `--also
   ../other@COMMIT` for each commit the phase made in another repository. Give
   the brief it prints, as written, to a fresh subagent in the foreground, which compares the
   change with the spec without your account of it, and wait for its report:
   while it runs, change nothing. Fix or log each finding the log does not
   hold, record the review with `telltale review --done "..."`, then `telltale
   done`. It refuses while the spec fails its check, or while a phase that
   changed files has no review, and says what to fix. Close-outs owed for
   `LOCKED` rows are among the things it reports.
6. Report in this order: halts (each needs the owner, with its options and your
   lean), proposals for the author (`telltale pending NNNN`), the choices
   `telltale done` listed as made on the owner's behalf, drift, then what was
   built and how it was tested, and last the Status line when `telltale done`
   says it still reads Draft. The owner settles the proposals and choices with
   `/telltale:settle NNNN`.
