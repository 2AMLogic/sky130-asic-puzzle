# Roadmap

`sky130-asic-puzzle` points [`klayout-tools`](https://github.com/2AMLogic/klayout-tools)
(`klt`) at a sky130 standard-cell layout that another flow produced, with published ground
truth, so the toolkit is tested on something it did not build itself. The puzzle is solved
and closed out; what the repository drives toward now is a regression that stays green on
every pinned `klt` release (the warm-up extraction equivalent to the published netlist
first, `CLAUDE.md` §4), with every toolkit gap it finds filed upstream and re-verified
from this side once fixed (`CLAUDE.md` §2).

Status as of 2026-12-21, `main` @ `08a5858`. This file orders the work. The evidence of
record is in `evidence/` (append-only run records), `.github/workflows/ci.yml` (what is
gated) and `evidence/upstream.md` (what was filed); `WORK_PLAN.md` is a generated snapshot
of the tracker, not direction.

## Where it stands

**The solve (done, not reopened).** All eight stages of `spec/puzzle.md` are complete. The
answer was submitted on 2026-08-10 (`SUBMISSION.md`, `evidence/puzzle-solve.md`,
`evidence/puzzle-answer.md`) and confirmed by Jane Street's results post of 2026-10-02; the
reconciliation is in the addenda of `evidence/easter-eggs.md`, and the lessons are in
`NOTES-FOR-NEXT-TIME.md`.

**The regression (`.github/workflows/ci.yml`).** CI pins `klayout-tools==0.10.0` and
`klayout==0.30.13` since 2026-12-17 (#289; `evidence/klt-extract.md`, Run 6).

| Check | Evidence | State |
|---|---|---|
| Warm-up `04_final.gds` to a gate-level netlist with `tools/extract`, equivalent to the published `01_netlist.v` | `scripts/warmup-regression.sh`, `evidence/warmup-regression.md` | in CI |
| Same layout through `klt extract --abstract-cells`, equivalent to `01_netlist.v`, with a mutation check | `evidence/klt-extract.md` Run 2, Run 4 and Run 6; `--require-klt` | in CI |
| `puzzle.gds` through both extractors, equivalent to `evidence/puzzle-extracted.v`, 738 signal nets, no floating net | `scripts/puzzle-regression.sh`, `evidence/klt-extract.md` Run 6 | in CI |
| No upstream puzzle file tracked (`CLAUDE.md` §3) | `scripts/check-embargo.sh` | in CI |
| Warm-up `klt lvs` verdicts as pinned: `01_netlist.v` **match**; `02_netlist_with_power_rails.v` **mismatch**, tool-side, 243 mismatches / 242 errors (klayout-tools#5632) | `evidence/warmup-klt-lvs-expected.json`, `tools/lvs-verdict`, `evidence/warmup-klt-lvs.md` Run 4 | in CI; a moved verdict fails the gate, and `02` turning `match` is a stale pin to promote, not a pass(#158, #186) |
| Warm-up LVS envelopes reproduce (`klt lvs --check`) | `scripts/warmup-klt-lvs.sh --check-only`, `evidence/warmup-klt-lvs.md` Run 3 and Run 4 | in CI; envelopes re-recorded on 0.10.0, verdicts unchanged (#159, #289) |
| `klt lvs` of `puzzle.gds` against this repo's own `evidence/puzzle-extracted.v` | `evidence/puzzle-klt-lvs.md` Run 2, `evidence/puzzle-klt-lvs-expected.json` | **not in CI**; pinned **mismatch**, tool-side, 31 mismatches / 29 errors (klayout-tools#7561), recorded 2026-11-23 on a throwaway dev build and not re-recorded since (#165) |

**The golden netlist changed on 2026-12-17 (#289, #281).** The net the record had carried
as undriven is driven after all: inside one cell a second pad sits on the input's gate poly
and a driven route lands on it (`evidence/klt-extract.md`, Run 5). The reference extractor
now follows that contact, `evidence/puzzle-extracted.v` was regenerated with 738 signal nets
and none undriven, and `klt` agrees from 0.10.0 on, so the pin and the golden moved together
(Run 6). The answer reproduces on the corrected golden; the other simulation records in
`evidence/` were made on the previous, 739-net golden and were not re-run (README, "Status"
and the 2026-12-17 amendment).

**Upstream findings.** Twelve toolkit gaps have been filed from this repo
(`evidence/upstream.md`): klayout-tools #619, #620, #673, #674, #675, #3748, #3749, #5631,
#5632, #5693, #7561 and #9968. As this repository records them: ten are closed upstream;
#7561 (the pad-route join that shorts anonymous nets into a named rail) is open; #9968 (the
join of two anonymous routes at one pin) was open when recorded on 2026-12-17, and the
contact trace posted from this side supports that join rather than the report's proposal to
keep the routes separate. Nine of the ten closed findings have been re-verified from this
side against a `klt` that contains the fix, each with a dated row or run in `evidence/`.
The tenth, #5632, has not: Run 4 found `02` still mismatching at 243/242 on 0.10.0, and
nothing here records whether 0.10.0 carries that fix.

**Since the last refresh (2026-11-24).** Forty-five issues have closed since, all on
2026-12-17, nearly all small performance, refactor and test-hygiene changes to `tools/` and CI, alongside the
#289 extractor fix above. None changed what the regression claims.

**Tracker.** Four issues are open as of 2026-12-21 (read from the API): #325, #230, #328
and #30, the automated merge-hold digest, which is not work. Labels move quickly and are
not restated here. Whether this paragraph should exist at all is #328.

## Now

- **#325, fold the warm-up LVS argument checks into the report self-test.** Approved and
  ready to build; the only item in the ready queue. Test scripts and one CI step.
- **#230, make the puzzle LVS bus-port diagnostic opt-in (`--probe`).** A deliberate
  reversal of `scripts/puzzle-klt-lvs.sh`'s two-stage design. Option (a) was auto-selected
  on 2026-12-21 and is marked on the issue as not an operator ruling; it is back in triage.

## Next

Recorded gaps that follow from the 2026-12-17 pin and golden change. None has an issue yet;
each is filed and curated before it is built.

- **Re-record the puzzle `klt lvs` baseline.** The pinned verdict predates both the 0.10.0
  pin and the corrected golden, and no CI step runs it (`evidence/klt-extract.md`, Run 6,
  "Not re-recorded"). A run that reports `match` means the upstream fix landed and is
  promoted, never loosened (`evidence/puzzle-klt-lvs-expected.json`).
- **Close the loop on klayout-tools#5632.** Establish whether a released `klt` carries the
  fix and re-check the `02` comparison against it; promote the warm-up pin if it matches.
- **The simulation records made on the 739-net golden.** The failure-message records that
  read the old floating net as a free input were not re-run (README, 2026-12-17 amendment).

## Later

- **A second third-party layout.** One design from one flow is a narrow sample. Question
  first: is there another published layout with ground truth at every stage and a licence
  or fetch arrangement that satisfies `CLAUDE.md` §3?
- **Retire `tools/extract` as the reference extractor.** It exists because `klt` could not
  do cell-level extraction. Question first: does keeping an independent second extractor
  still catch anything the published warm-up netlist does not, now that both agree? (Run 5
  is one data point: the two disagreed on one net, and the reference extractor was the one
  that changed.)
- **Reuse the Easter-egg checklist.** `NOTES-FOR-NEXT-TIME.md` turns the misses into a
  procedure. Question first: does it belong here as a script over a fetched file set, or in
  the next puzzle's own repository?

## Blocked and waiting

- **A matching puzzle compare** waits on klayout-tools#7561 upstream.
- **A matching warm-up `02` compare** waits on a released `klt` that carries the
  klayout-tools#5632 fix (see "Next" for the check from this side).
- **#328, the shape of this file's tracker passages,** waits on an operator ruling: keep a
  hand-derived snapshot of issue states, replace it with a pointer, or generate it.
- **#30** is the automated merge-hold digest, not work. Nothing else here waits on a person.

## Not planned

- **No evidence ladder.** `spec/puzzle.md` is explicit that this is not a design canary and
  claims no tier.
- **No resubmission and no supplement email.** The draft in `SUBMISSION.md` was never sent
  and should not be sent as written (README, "What the other solutions taught us").
- **No vendoring of the puzzle files** and no fragments of them in documentation
  (`CLAUDE.md` §3).
- **No local workaround for a `klt` defect.** Gaps go upstream (`CLAUDE.md` §2).
- **The next Jane Street entry** is built in
  [`2AMLogic/sg13cmos5l-protocol-emulator`](https://github.com/2AMLogic/sg13cmos5l-protocol-emulator),
  not here.

## Open direction questions

1. Should `ROADMAP.md` keep a hand-derived snapshot of issue states (the "Tracker"
   paragraph), or point to the live tracker instead? This is #328; this refresh kept the
   paragraph, shortened, pending the ruling.
2. Should the puzzle `klt lvs` verdict gate run in CI, as the warm-up one does since #159,
   or stay a hand-run record? The repository records that no CI step runs it and does not
   say whether that is intended.
3. Should the simulation records made on the previous 739-net golden be re-run on the
   corrected one, or left as dated records with the README amendment as the correction?
4. With the puzzle closed out and the "Now" list down to test hygiene, is this repository
   meant to stay an active regression that tracks each `klt` release, or to be frozen at a
   known-good pin until one of the "Later" questions is taken up?
