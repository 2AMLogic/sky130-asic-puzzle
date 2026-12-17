# Work Plan

Prioritized roadmap regenerated from current GitHub label state by the Guide
triage agent. Everything between the markers below is machine-generated and
overwritten wholesale on each update — do not hand-edit it. See
`.loom/roles/guide.md`'s Document Maintenance phase for how this file is
maintained.

<!-- guide:plan-body:start -->
_Generated: 2026-12-17T11:27:12Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#289**: Account for contacted internal pads in the puzzle reference extractor

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#269**: Run the layout-independent extractor checks once in CI
- **#273**: Reuse B-side signatures within each comparator branch decision
- **#286**: Run cell-table fixture checks once per CI job
- **#289**: Account for contacted internal pads in the puzzle reference extractor
- **#291**: Classify each distinct GDS cell name once in the inventory census
- **#292**: Collect net propagation candidates during neighbourhood validation

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#279**: perf: run layout-independent extractor checks once in CI — closes #269
- **#284**: perf: group B signatures once per tools/compare branch decision — closes #273
- **#290**: perf: run each celltable self-test group once in CI — closes #286

## Proposed

Issues carrying `loom:curated`.

- **#289**: Account for contacted internal pads in the puzzle reference extractor *(curated)*

## Proposed (Architect / Hermit)

- **#230**: Make the puzzle LVS bus-port diagnostic opt-in *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 0 |
| Important | 1 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 6 |
| Held, no other bucket | 1 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 3 |
| Curated | 1 |
| Architect / Hermit proposals | 1 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
