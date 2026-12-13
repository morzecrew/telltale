---
name: status
description: Show the owner what waits for them across this repository's specs (the active phase, proposals and choices to settle, a Status line or an audit fallen behind) without changing anything. Invoked as /telltale:status.
disable-model-invocation: true
---

# What waits for the owner

Read only: change nothing, and run nothing that writes.

1. `telltale status`: the phase that is active, if any.
2. `telltale pending`: each spec that waits for the owner, and why.
3. Report, most urgent first: the active phase in one line; each spec that
   waits, with the one step that answers it (`/telltale:settle NNNN`, or
   `telltale audit NNNN` when only an audit is due); then the share of
   proposals answered. When nothing waits, say so in one line.
