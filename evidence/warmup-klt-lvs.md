# Warm-up `klt lvs` — recorded run (append-only)

`CLAUDE.md` §4 and §5: the published warm-up layout and its own synthesized
gate-level netlist come from a flow that is not `klt`'s, so this is the one
canary check where `klt lvs` meets a third-party layout with published ground
truth. This is what was actually executed. Re-run it with
`./scripts/warmup-klt-lvs.sh` (needs `puzzle/`, fetched by
`./scripts/fetch-puzzle.sh`, and a sky130 PDK), then re-verify the committed
envelopes from the repo root with
`klt lvs --check evidence/warmup-klt-lvs-01.json` (and `-02`).

The upstream files are not vendored (`CLAUDE.md` §3). The envelopes record
verdicts, counts, layout-side names and hashes; the script elides the
reference-side net and instance names (`net_correspondence`, and
`mismatches[].instance.reference`), as `evidence/warmup-regression.md` does.

Verified with the cheap `klt lvs --check` (exit 0 for both envelopes, run from
the repo root). Full mode (`--check --rerun`) was tried and fails by design for
these reports: it reconstructs the request without `reference.form`, so the
Verilog reference is re-read as plain-element SPICE (the tool says so in its
error). That is documented upstream behaviour (klayout-tools#2250), not a new
finding.

> **2026-11-14 (Run 2): both sentences above have stopped being true of the
> committed envelopes, for two separate reasons.** The `--rerun` limitation is
> gone — Run 2's envelopes carry a `reference_conversion` block echoing
> `form`/`library`/`pdk`, and a probe with the reference outside `puzzle/`
> re-runs clean (exit 0, `status: match`), so klayout-tools#2250 no longer
> applies. But cheap `--check` no longer exits 0 either: `puzzle/` is a git
> clone, and the klt that writes the envelope records a reference path relative
> to *that* nested repo while `--check` resolves it against this one
> (klayout-tools#5631, closed upstream 2026-11-16; see Run 3). Both are
> detailed in Run 2 below; Run 1's text above is left as recorded.

## Run 1 — 2026-10-17

Environment: Linux (AWS dispatch worker), `klt 0.7.1.dev1743+g7ee09483b748`,
klayout 0.30.12, PDK `sky130A` (open_pdks `f6eeac7dad08…`, found under
`~/.ciel`; `klt pdk find --pdk sky130A` resolves it, the bare name `sky130`
does not). klayout-tools commit: `7ee09483b748` (from the version string; a
dev build, `deck.released: false`).

Commands (as scripted, `scripts/warmup-klt-lvs.sh`):

```
klt extract puzzle/warmup/04_final.gds --deck sky130 --pdk sky130A --top adder_demo \
  --abstract-cells 'sky130_fd_sc_hd__*' --def-pins puzzle/warmup/03_post_place_and_route.def \
  -o build/warmup-klt-lvs.spice --format json
PDK=sky130A klt lvs - --format json   # request on stdin, once per reference below
  # {"layout": {"netlist": "build/warmup-klt-lvs.spice", "top": "adder_demo"},
  #  "reference": {"netlist": "puzzle/warmup/<ref>.v", "top": "adder_demo",
  #                "form": "gate-level-verilog", "library": "sky130_fd_sc_hd"}}
```

Extraction: 120 nets, 8 pins (`A B S VGND VPWR clk en rst_n`, all 8 promoted
from the DEF's PINS section by `--def-pins`; no unmatched), 230 abstracted
instances over 18 cell types, 0 extracted devices (everything is a black box,
as intended). `--def-net-names` was not used: it needs DEF net-name properties
on the GDS shapes, which a GDS from another flow does not carry, and
`--def-net-connections` requires `--spef`. Internal nets therefore come out as
anonymous `$N`; `klt lvs` is topological so this does not matter.

| Reference | `status` | `power_connectivity.status` | `body_verification.status` | mismatches | Envelope |
|---|---|---|---|---|---|
| `01_netlist.v` (signal-only) | **match** | `match` | `unchecked` | 2 warnings, 0 errors | `warmup-klt-lvs-01.json` |
| `02_netlist_with_power_rails.v` (PG pins) | **mismatch** | `unchecked` | `unchecked` | 159 (158 errors) | `warmup-klt-lvs-02.json` |

### `01_netlist.v` — match

The extracted layout is LVS-equivalent to the published netlist. The two
warnings are informational: `topology.power_only_pruned` (the tap cell is a
power-only master and is removed from both sides before comparing) and
`topology.top_level_pins_anchored` (the 6 signal pins `A B CLK EN RST_N S`
were matched by name).

`power_connectivity` is `match`, which is **not** what the issue text
predicted (`unchecked`, since the reference is signal-only). It derived the
power pins `VGND`/`VPWR` from the reference library's pin-order data
("declared by every instantiated master", 18 masters, corroborated) and found
no findings over 230 instances. That is a statement about the layout's
power wiring as seen through the black boxes' power pins, not about transistor
bodies. `body_verification` is `unchecked` because a pre-extracted netlist
carries no deck, so nothing is established about device bodies (`klt lvs`
says so itself).

### `02_netlist_with_power_rails.v` — mismatch, tool-side

The same layout against the PG-pin form of the same netlist does **not**
match: 122 `topology` errors, 34 `net.unmatched`, and 2 `hints.rejected` (the
`VGND`/`VPWR` name anchors the comparer could not confirm). `power_connectivity`
is `unchecked` with reason "no power/ground pin universe could be derived from
the reference library's own pin-order data".

Cause, as far as it was established: `klt extract --abstract-cells` drops the
substrate pin `VNB` from every std-cell black box (the extraction warns, per
cell type, that the port "resolves only through the deck's synthesized global
net 'vsubs'"), so each abstracted subcircuit carries one pin fewer than the
library cell, while the `02` reference connects all of
`VGND/VNB/VPB/VPWR`. Passing `--abstract-cell-lef` with the PDK's
`sky130_fd_sc_hd.lef` (the warning's own suggested remedy) left the emitted
pin list unchanged and the verdict identical (run once, scratch directory, not
committed). This is the likely cause, not a controlled isolation: a one-instance
synthetic fixture built from the PDK's own `inv_1` reproduces the same
`mismatch` / `unchecked` shape, but it also has no top-level pins, so it
cannot separate the two effects. Filed generically, see below.

The mismatch is the tool's, not the layout's: `01` is the same netlist minus
the PG connections and matches.

### Upstream findings (filed toolkit-first, synthetic reproducers)

- [2AMLogic/klayout-tools#3748](https://github.com/2AMLogic/klayout-tools/issues/3748):
  `klt lvs` cannot select the PDK variant. With `gf180mcuA` and `sky130A` both
  installed it resolved `gf180mcuA` for a `sky130_fd_sc_hd` library and failed;
  `export PDK=sky130A` is the only workaround found.
- [2AMLogic/klayout-tools#3749](https://github.com/2AMLogic/klayout-tools/issues/3749):
  `--abstract-cells` omits `VNB` from std-cell black boxes, so a power-rail
  gate-level reference cannot match.

### Not done

Scope item 3 (optional: `puzzle.gds` against `evidence/puzzle-extracted.v`) was
not run. It is self-consistency, not ground truth, and the warm-up result is
the deliverable here.

## Run 2 — 2026-11-14

Why: both tool-side findings Run 1 filed were closed upstream
(klayout-tools#3748 by PR #3759, #3749 by PR #3763). This re-runs the same
check on a build that contains both, to see what actually changed on a
third-party layout with published ground truth.

Environment: Linux (AWS dispatch worker), `klt 0.9.2.dev1022+g2a9c52b27ce7`,
klayout 0.30.13, PDK `sky130A` (open_pdks `f6eeac7dad08…`, found under
`~/.ciel`). klayout-tools commit `2a9c52b27ce7` (from the version string).
Run 1 was `klt 0.7.1.dev1743+g7ee09483b748` / klayout 0.30.12. klt warns on
every invocation that 0.30.13 is not the klayout it was tested against
(0.30.12) and that counts may differ from a 0.30.12 report; the verdicts
below are unaffected by that, since the no-flag control reproduces Run 1's
numbers exactly (see "What the flag changed").

Two things in `scripts/warmup-klt-lvs.sh` changed for this run, both because
Run 1's findings turned out to be incompletely stated:

1. **`--abstract-cell-lef` is now passed** to `klt extract`, resolved from
   `klt pdk find --pdk "$PDK" --format json`'s `libs_ref` asset. PR #3763's fix
   for #3749 is opt-in: `_merge_lef_pins` returns early for any cell absent
   from the `--abstract-cell-lef` macro table, so without the flag the fix is
   inert and this run would have re-recorded Run 1's result on a build that
   contains it.
2. **The PDK variant is named in the request** (`reference.pdk`) instead of
   exported as `$PDK`. `reference.pdk`/`reference.pdk_root` are request fields
   that already existed at Run 1 — upstream's fix for #3748 was message-only
   ("No JSON field or resolution behavior changed"); it made the error name
   `request.reference.pdk`/`$PDK` rather than adding a selector. Run 1's note
   that `klt lvs` has "no request field for the PDK variant" was wrong, and
   `evidence/upstream.md`'s row for #3748 has been corrected.

Commands (as scripted, `scripts/warmup-klt-lvs.sh`):

```
klt extract puzzle/warmup/04_final.gds --deck sky130 --pdk sky130A --top adder_demo \
  --abstract-cells 'sky130_fd_sc_hd__*' \
  --abstract-cell-lef <libs_ref>/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef \
  --def-pins puzzle/warmup/03_post_place_and_route.def \
  -o build/warmup-klt-lvs.spice --format json
klt lvs - --format json   # request on stdin, once per reference below
  # {"layout": {"netlist": "build/warmup-klt-lvs.spice", "top": "adder_demo"},
  #  "reference": {"netlist": "puzzle/warmup/<ref>.v", "top": "adder_demo",
  #                "form": "gate-level-verilog", "library": "sky130_fd_sc_hd",
  #                "pdk": "sky130A"}}
```

The whole run was executed with `env -u PDK -u PDK_ROOT`, so the `$PDK`
export Run 1 relied on was demonstrably not in play.

Extraction: 121 nets, 8 pins (unchanged, all promoted from the DEF's PINS
section), 230 abstracted instances over 18 cell types, 0 extracted devices.
17 of the 18 cell types record a `lef_path` — the exception is
`sky130_fd_sc_hd__tapvpwrvgnd_1`, whose two pins the in-cell labels already
supplied, so nothing was merged into it. The net count is one higher than Run
1's 120; the extra net is `vsubs`, and that one net is the whole story below.

| Reference | `status` | `power_connectivity.status` | `body_verification.status` | mismatches | Envelope |
|---|---|---|---|---|---|
| `01_netlist.v` (signal-only) | **match** | `match` | `unchecked` | 2 warnings, 0 errors | `warmup-klt-lvs-01.json` |
| `02_netlist_with_power_rails.v` (PG pins) | **mismatch** | `unchecked` | `unchecked` | 243 (242 errors) | `warmup-klt-lvs-02.json` |

Verdict shape is unchanged from Run 1. `01` still matches; `02` still does
not — and now mismatches *harder* (243 vs Run 1's 159).

### Black-box pin lists: the #3749 fix did engage

Run 1's black boxes carried no `VNB`. Run 2's do, for every std cell that
declares one in the PDK LEF. From `build/warmup-klt-lvs.spice`:

```
.SUBCKT sky130_fd_sc_hd__xor2_2 A B VGND VNB VPB VPWR X          (7 pins)
.SUBCKT sky130_fd_sc_hd__dfrtp_2 CLK D Q RESET_B VGND VNB VPB VPWR
.SUBCKT sky130_fd_sc_hd__tapvpwrvgnd_1 VGND VPWR                 (unchanged)
```

Control, same build, same GDS, flag omitted (`build/baseline-noflag.spice`):

```
.SUBCKT sky130_fd_sc_hd__xor2_2 A B VGND VPB VPWR X              (6 pins)
.SUBCKT sky130_fd_sc_hd__dfrtp_2 CLK D Q RESET_B VGND VPB VPWR
```

So the pin list is attributable to `--abstract-cell-lef` and nothing else.
This matches PR #3763's own reported shape for `inv_1` (6 pins, was 5).

**The tie warning PR #3763 describes is not what this layout emits.** There is
a tie warning — 74 instances, "resolved two or more of their separately
declared pins onto the same net" — but every grouping it names is
`pins VPB, VPWR -> net 'VPWR'`, not `VGND, VNB`. It appears *identically in
the no-flag control*, so it is not a consequence of the merge. No warning
mentions `VNB` at all.

### `02_netlist_with_power_rails.v` — still mismatch, and why

The merged `VNB` pin does not land on the ground rail. It lands on the deck's
synthesized substrate global `vsubs`:

```
.SUBCKT sky130_fd_sc_hd__a21bo_2 A1 A2 B1_N VGND VNB VPB VPWR X
Xsky130_fd_sc_hd__a21bo_2_0 \$50 \$32 \$55 VGND vsubs VPWR VPWR \$123
                                           ^^^^ ^^^^^
                                           VGND  VNB
```

`VPB` resolves onto the real `VPWR` net; `VNB` resolves onto `vsubs`. Nothing
in the netlist connects `vsubs` to `VGND` — the one cell that physically makes
that tie, `sky130_fd_sc_hd__tapvpwrvgnd_1`, is itself a black box whose PDK LEF
declares only `VGND` and `VPWR`. The `02` reference ties each instance's body
pins to the rails, so the two sides disagree on every instance:

| | Run 1 (no flag) | Run 2 (flag) |
|---|---|---|
| `topology` errors | 122 | **205** |
| `net.unmatched` | 34 | **35** |
| `hints.rejected` | 2 | 2 |
| total mismatches | 159 | 243 |

The extra `net.unmatched` is `VSUBS` — "layout net has no reference
counterpart". `power_connectivity` is still `unchecked` for the same reason as
Run 1 (no power/ground pin universe derivable from the reference library's
pin-order data), and `body_verification` is still `unchecked` because a
pre-extracted netlist carries no deck.

**Filed upstream as klayout-tools#5632.** This is the "the merge happened and
the compare still fails" case, not "the merge did not happen" — the pin list
above establishes which. The finding is that the two fixes are in practice
mutually exclusive: passing `--abstract-cell-lef` restores the pin #3749
dropped and makes the gate-level compare strictly worse, omitting it gives up
the fix, and neither reaches `match`. Upstream has already **rejected**
modelling tap continuity in abstract extraction (#4363's
`_GROUND_SUBSTRATE_CAVEAT`), which is defensible — but the topology compare
then has no way to express the same exclusion. Options tried before filing,
none of which applies:

- `options.ignore_mos_bulk` (added for #5125) disconnects the `B` terminal of
  MOS *devices*; this netlist has `device_count: 0`, so it is a no-op.
- `hints.same_nets: [["vsubs", "VGND"]]` makes it worse — 429 mismatches, the
  35 `net.unmatched` becoming 35 `net.split`, `topology` 205 → 391,
  `hints_applied: null`. Same shape #5125 reported for the device case.
- `reference.device_bulk` only adds a terminal to the reference side.

Run 1 attributed the `02` mismatch to the dropped `VNB` pin. Run 2 shows that
was the proximate cause but not the whole one: restoring the pin does not
restore the match, because the pin has no path to the rail.

### What the flag changed, and what it did not

Re-running `02` against the no-flag extraction on this same build gives
**159 mismatches (158 errors), `topology` 122, `net.unmatched` 34** — Run 1's
numbers exactly. So Run 1's result reproduces on klt 0.9.2, and the entire
159 → 243 delta is attributable to `--abstract-cell-lef`. `01` is `match`
either way.

### `01_netlist.v` — match, unchanged

Still `match` with 2 informational warnings (`topology.power_only_pruned`,
`topology.top_level_pins_anchored` over 6 signal pins). `power_connectivity`
is `match` over 230 instances with 0 findings, derived from 18 masters,
corroborated — the same as Run 1. The extra `vsubs` net does not disturb it:
the signal-only reference declares no body pins, so nothing is asserted about
them.

### `klt lvs --check` on the committed envelopes — now fails, new finding

**Cheap `--check` does not exit 0 on either envelope**, which Run 1's preamble
says it should. It exits 3, `status: drifted`:

```
  [OK]       environment.layout_sha256
  [DRIFTED]  environment.reference_sha256
      actual: None (input not found: <repo>/warmup/01_netlist.v)
```

The recorded reference path lost its `puzzle/` segment. Run 1's envelope
recorded `puzzle/warmup/01_netlist.v`; Run 2's records `warmup/01_netlist.v`.
Cause: `puzzle/` is a git clone (`scripts/fetch-puzzle.sh`), and klt's
`env_provenance.repo_root_for()` anchors an input's `{path, scope}` on *the
input's own* nearest enclosing repo — which for `puzzle/warmup/*.v` is
`puzzle/`, not this repo. `--check` then resolves that path against the repo
the *report* lives in. The two roots disagree, so the round-trip cannot close.

Isolated with a synthetic reproducer needing no PDK — an outer git repo, a
nested git repo inside it, one trivial SPICE netlist in each — and **filed
upstream as klayout-tools#5631**. Removing the nested `.git` makes both the
recorded path and `--check` correct, which pins the cause to the nesting and
nothing else. There is no workaround from the request side: `repo_root_for`
takes `abspath` before walking up, so relative, `./`-prefixed and absolute
request paths all anchor the same way, and `--check --layout PATH` overrides
only the layout side — there is no `--reference` counterpart.

This is a repo-side regression in verifiability that no change here can fix
without either papering over the tool bug or changing how `puzzle/` is
fetched; it is left red and reported, per `CLAUDE.md` §2.

### `--check --rerun` — klayout-tools#2250 no longer applies

On the committed envelopes `--rerun` exits 1 with
`reference netlist not found`, i.e. it fails on #5631's path problem before
reaching the replay, so it says nothing about #2250 either way.

Probed separately with the reference copied to `build/` (inside this repo, so
outside the nested clone) and otherwise the identical request: **`--check`
exits 0 and `--check --rerun` exits 0 with `status: match`.** Run 2's
envelopes carry the `reference_conversion` block Run 1's lack —
`{"form": "gate-level-verilog", "library": "sky130_fd_sc_hd", "pdk":
"sky130A", "pdk_root": null, "pin_order_files": null}` — so the reference form
is no longer lost on reconstruction, and the #2250 limitation Run 1 recorded
is genuinely gone. (#5631 has since been fixed upstream; see Run 3.)

### Does `klt lvs --check` need a PDK?

Two separate halves, both worth stating:

- **The command needs no PDK.** Cheap `--check` re-hashes recorded inputs; it
  resolves no PDK and runs no compare engine. It completes and prints a
  verdict with `PDK` unset and `PDK_ROOT=/nonexistent`. (`--check --rerun`
  does need one, since it re-runs the compare and re-reads the library's
  pin-order data.)
- **But two of its recorded inputs are not committed here.** The envelopes
  name `build/warmup-klt-lvs.spice` (gitignored — derived from an unlicensed
  upstream GDS, `CLAUDE.md` §3) and `puzzle/warmup/*.v` (gitignored, fetched).
  So a fresh clone cannot verify them at all: it needs
  `./scripts/fetch-puzzle.sh` **and** a fresh extraction, and the extraction
  is the step that needs the PDK. A CI step built on `--check` has to
  provision both (Run 3 below does).

### PDK selector

`$PDK` is no longer exported. The variant is named in the request
(`reference.pdk: "sky130A"`), and `klt extract` takes `--pdk` as it always
did; `$PDK` survives in the script only as the default for both. Verified by
running the whole pipeline under `env -u PDK -u PDK_ROOT`. `klt lvs` still has
no `--pdk` CLI flag, which is correct and not a gap — the request field is the
documented selector, and upstream's #3748 fix was to say so in the error text.

### Upstream findings (filed toolkit-first, synthetic reproducers)

- [2AMLogic/klayout-tools#5631](https://github.com/2AMLogic/klayout-tools/issues/5631):
  an input inside a nested git repo records an inner-repo-relative path that
  `klt lvs --check` resolves against the outer repo, so the report can never be
  re-verified. Reproducer: two nested `git init`s and a trivial SPICE netlist.
- [2AMLogic/klayout-tools#5632](https://github.com/2AMLogic/klayout-tools/issues/5632):
  the substrate pin `--abstract-cell-lef` merges lands on the isolated `vsubs`
  global, so a PG-pin gate-level reference cannot match — in the topology
  compare, which #4363's `power_connectivity` work did not cover. Reproducer:
  one inverter and one tap cell from the PDK's own GDS, ~20 lines of
  `klayout.db`.

Neither references this repository, the puzzle, or any file under `puzzle/`.

## Pinned expectation — 2026-11-20 (#158)

`evidence/warmup-klt-lvs-expected.json` now pins Run 2's verdicts — `01`
`match`; `02` `mismatch`, 243 mismatches (242 errors) — and
`scripts/warmup-klt-lvs.sh` exits nonzero when either moves: after both
references have run, `tools/lvs-verdict` (PDK-free, self-tested on canned
envelopes by `tools/test-lvs-verdict`, in CI) compares the two envelopes
against the pin, so one run reports both verdicts and names any moved value
with its direction. `02` turning into `match` is reported as a **stale pin**,
not a pass: the fix is to promote the expectation once klayout-tools#5632
lands, never to loosen the gate. This replaces the old "exit 0 means the runs
completed" contract; Run 1 and Run 2 above are unchanged.

Before pinning, the run was repeated on `klt 0.9.3.dev2572+g75c6350d487d`
(engine klayout **0.30.12** — the version this klt was tested against, so the
Run 2 version-mismatch warning is gone, `klayout_version_mismatch: false`):
the verdicts are identical — `01` `match` (2 warnings, 0 errors), `02`
`mismatch` with the same category counts (`topology` 205, `net.unmatched` 35,
`hints.rejected` 2). The committed envelopes are from this confirming run.
Beside the version fields, the only differences from Run 2's envelopes are
additive schema detail (`net.layout_id`/`net.reference_id` on mismatch
entries) and `reference.path`, which records `puzzle/warmup/…` again — and
with it, cheap `klt lvs --check` exits 0 on both committed envelopes from the
repo root (verified 2026-11-20, both `[OK]`), so the klayout-tools#5631
nested-clone path anchoring no longer reproduces on this build. That is #159's
concern, recorded here because the refreshed envelopes are where it shows.

## Run 3 — 2026-11-21 (#159): `--check` under CI, and which klt carries the #5631 fix

Executed in a throwaway venv (`python3 -m venv build/venv092`, then
`pip install "klayout==0.30.13" "klayout-tools==0.9.2"` — the CI pin, #157), with
`puzzle/` freshly fetched and a PDK root provisioned the way CI does it
(`ciel enable --pdk sky130 f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 -l
sky130_fd_sc_hd`, `PDK_ROOT=build/pdk-root`). `klt --version` = `klt 0.9.2`,
klayout 0.30.13. The host `klt` was not modified.

1. **0.9.2 does not carry the #5631 fix.** `scripts/warmup-klt-lvs.sh` on 0.9.2
   re-records the envelopes with `reference.path` = `warmup/01_netlist.v` (no
   `puzzle/` segment, i.e. Run 2's anchoring); `klt lvs --check` on those fresh
   envelopes exits **3**, `status: drifted`, `reference_sha256 actual: None (input
   not found …/warmup/01_netlist.v)`, for both `01` and `02`. Verdicts are
   unaffected (`01` match, `02` mismatch/243, as pinned). The fix (klayout-tools
   #5896) merged after the v0.9.2 tag, as the 0.9.2 result confirms; the first
   release carrying it is the next one after 0.9.2 (none published as of this run).
   Re-recording must wait for that pin bump; the committed envelopes were not
   re-recorded here.
2. **The committed envelopes (recorded on `0.9.3.dev2572`, which has the fix, with
   `reference.path` = `puzzle/warmup/…`) pass on 0.9.2.** `klt lvs --check
   evidence/warmup-klt-lvs-01.json` and `-02.json` from the repo root: exit **0**,
   `layout_sha256` `[OK]`, `reference_sha256` `[OK]`; the only output besides is
   informational `DRIFT` for `provenance.klt_version` and `klayout_version`.
3. **The extracted netlist reproduces.** Two independent extractions on 0.9.2 /
   klayout 0.30.13 gave `build/warmup-klt-lvs.spice` sha256
   `9e7223ccfa2a3b1c116a3a0eafcd45e73a5cf9a57e188cbf3a3d0341a46c1b2b` both times,
   and that is the `layout_sha256` recorded by the committed envelopes on a
   different klt build and klayout (0.30.12). Same-host and cross-build
   reproducible; the CI runner itself is shown only by the CI step below.
4. **CI step.** `scripts/warmup-klt-lvs.sh --check-only` calls
   `scripts/fetch-puzzle.sh` if `puzzle/warmup/04_final.gds` is missing.
   CI fetches the puzzle files before the warm-up regression, so the later
   "Warm-up LVS envelopes reproduce" step reuses them. It re-extracts the
   layout and runs `klt lvs --check` on both committed envelopes without
   rewriting them. Replacing the recorded `layout_sha256` prefix in `01`
   with zeros made the script exit 3. Running it with no arguments would
   re-record the envelopes with 0.9.2's broken reference paths.

Not shown here: that the job is green on a GitHub runner (CI result pending at PR
time) and a non-fix-carrying release recording usable envelopes (point 1).

## Run 4 — 2026-12-17 (#289): the envelopes re-recorded on the pinned release, 0.10.0

The pin bump Run 3 was waiting for. `klayout-tools` 0.10.0 is the first release
past the pad-route join (klayout-tools#6742, commit `9edf835f5ac6`), which the
reference extractor now accounts for, so CI's pin and
`evidence/puzzle-extracted.v` move together (`evidence/klt-extract.md`, Run 6).
This run covers the step the bump touches here: whether the committed envelopes
still reproduce, and what re-recording them changes.

Executed in a throwaway environment (`uv venv build/venv-ci`, then
`klayout==0.30.13` and `klayout-tools==0.10.0`), with `puzzle/` at upstream
`ffd53e0ba24e` and a PDK root provisioned the way CI does it (`ciel==3.2.0`,
`ciel enable --pdk sky130 f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 -l
sky130_fd_sc_hd --pdk-root build/pdk-root`, `PDK_ROOT=build/pdk-root`).
`klt --version` = `klt 0.10.0`, klayout 0.30.13. The host `klt` was not
modified. A second venv held the old pin for the control.

1. **Control, 0.9.2 against the committed envelopes.**
   `scripts/warmup-klt-lvs.sh --check-only`: exit **0**, `layout_sha256`
   `[OK]` for both. The extracted netlist is still
   `9e7223ccfa2a3b1c116a3a0eafcd45e73a5cf9a57e188cbf3a3d0341a46c1b2b`, as Run 3
   recorded.
2. **0.10.0 against the same envelopes fails the CI step.** `--check-only`:
   exit **3**, `status: drifted`, `environment.layout_sha256` expected
   `9e7223cc…`, actual `7ad9375a97be4d20e06d1a20809c0eeeac5bf3ce85226c72351dcb91d61bfb04`;
   `reference_sha256` `[OK]`. So `klt extract` emits a different layout netlist
   on 0.10.0 with no verdict involved: a pin bump past 0.9.2 has to re-record
   the envelopes, or this step is red. The same drift appeared first with
   `PDK_ROOT=~/.ciel` (the same open_pdks commit), so it is not the PDK root's
   doing.
3. **Re-record on 0.10.0.** `scripts/warmup-klt-lvs.sh` in recording mode:
   `01_netlist: status=match power_connectivity=match body_verification=unchecked
   mismatches=2`, `02_netlist_with_power_rails: status=mismatch
   power_connectivity=unchecked body_verification=unchecked mismatches=243`,
   then `lvs-verdict: 01 verdict as pinned` and `lvs-verdict: 02 verdict as
   pinned`. Exit **0**: both verdicts equal the pins, and `02` is still the
   tool-side klayout-tools#5632 mismatch (243 mismatches, 242 errors).
   `reference.path` records `puzzle/warmup/…` on both, so Run 3's point 1 no
   longer applies: a recording made on the pinned release is usable as
   committed.
4. **What the new envelopes change.** Against the previous committed pair:
   `status`, `mismatch_count`, `error_count`, `category_counts`,
   `category_error_counts` and the elided `mismatches` lists are all identical.
   What differs is `layout_sha256`, the provenance block (`klt 0.10.0`, klayout
   0.30.13, the PDK root named by `PDK_ROOT`), and fields 0.10.0 reports that
   earlier versions did not — `top_level_pin_anchoring`, `pin_set_difference`,
   `ignored_layers`, `warnings`, `mismatches_omitted`, `options.normalize_stacks`,
   `power_connectivity.well_pin_method` and `.substrate_pin_method`, and
   `environment.layout_netlist_closure`. None carries a verdict:
   `tools/lvs-verdict` reads status and the mismatch and error counts.
5. **CI step on the re-recorded envelopes.** `--check-only` with 0.10.0 and
   `PDK_ROOT=build/pdk-root`: exit **0**; `layout_sha256`, `reference_sha256`
   and `provenance.pin_order_sources[0].sha256` are `[OK]` on both, with no
   `DRIFT` line left, since the envelopes now record the pinned version itself.
   `tools/lvs-verdict evidence/warmup-klt-lvs-expected.json 01:… 02:…` from the
   repo root: both as pinned, exit 0. `tools/test-lvs-verdict`: 20 passed.

`evidence/warmup-klt-lvs-expected.json` is unchanged in its pins; its
`confirmed_on` block now names this run.

Not shown here: the job green on a GitHub runner (the first CI run on the PR is
the evidence). Not re-recorded: the puzzle LVS baseline
(`evidence/puzzle-klt-lvs-*`), which no CI step runs. Its envelope records the
previous `evidence/puzzle-extracted.v`, and its pinned verdict tracks
klayout-tools#7561, so it needs its own run on 0.10.0.
