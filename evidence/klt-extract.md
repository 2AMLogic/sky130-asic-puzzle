# `klt extract --abstract-cells` — recorded run

Per `CLAUDE.md` §5: what was executed, append-only. Re-run with
`./scripts/fetch-puzzle.sh` then `./scripts/warmup-regression.sh --no-fetch`
(warm-up) or `tools/klt-extract puzzle/puzzle.gds -o build/puzzle-klt.v` and
`tools/compare build/puzzle-klt.v evidence/puzzle-extracted.v` (puzzle).
Upstream identifiers are not reproduced here (`CLAUDE.md` §3).

## Run 1 — 2026-10-17

- Toolkit: `klt 0.7.1.dev1743+g7ee09483b748` (klayout-tools commit
  `7ee09483b748`), on Linux 7.0.0 (aws), single local `klt extract` per layout.
- Command: `klt extract <gds> --deck sky130 --abstract-cells 'sky130_fd_sc_hd__*'`,
  converted by `tools/klt-extract` (no `--abstract-cell-lef` needed: every cell
  type resolved its pins from in-cell labels).

### Warm-up: `04_final.gds` vs published `01_netlist.v`

`tools/compare` reports **EQUIVALENT**: 6 ports matched by name, 79 signal
cells matched 1:1, 84 nets matched, 151 fill cells matched by count
(58 decap, 93 tap), independent re-check of the mapping passed. Also gated by
`scripts/warmup-regression.sh` step 5, including a mutation check (an instance
removed from the converted netlist is rejected).

### Puzzle: `puzzle.gds` vs `evidence/puzzle-extracted.v` (`tools/extract`)

No published ground truth exists, so the claim is agreement between two
independent extractors. `tools/compare` reports **EQUIVALENT**: 13 ports
matched by name, 728 signal cells matched 1:1, 739 nets matched, 890 fill
cells matched by count (204 decap, 10 diode, 676 tap). The 728 logic and
sequential instances plus the 10 diodes give the 738 count in #46.

The confirmed floating input is reproduced: in each netlist exactly one net,
not a port, feeds cell inputs and is driven by no cell output — the net
`net_00575` in `evidence/puzzle-extracted.v` and the anonymous net `$840` in
the `klt` netlist, each feeding the `A1` pins of one `a31oi_2` and one
`a311o_2`.

### Advisories and differences

- No disagreement with ground truth or with `tools/extract`; nothing filed
  upstream. `klt` printed informational advisories (substrate net `vsubs`
  dropped from abstracted pin lists, VPB/VPWR tied on 74 warm-up instances,
  dead metal, layers outside the deck) that do not affect the comparison.
- `klt`'s anonymous net numbering is not stable across versions (its own
  docs say so); the comparison is topological, so this does not matter here.
- Live CI verification not performed: CI installs only the `klayout` wheel, so
  step 5 is SKIPPED there. Out of scope per #46.

## Run 2 — 2026-11-06

- Toolkit: `klt` 0.9.1 (`klayout-tools==0.9.1` from PyPI, the version pinned in
  `.github/workflows/ci.yml`), installed into a throwaway venv, on Linux 7.0.0
  (aws). Same command and `tools/klt-extract` conversion as Run 1.
- Command: `PATH=<venv>/bin:$PATH ./scripts/warmup-regression.sh --no-fetch --require-klt`.

### Warm-up: `04_final.gds` vs published `01_netlist.v`

Step 5 reports `klt cross-check: PASSED (equivalent to 01_netlist.v)`:
`tools/compare` **EQUIVALENT**, 6 ports, 79 signal cells matched 1:1, 84 nets,
151 fill cells by count (58 decap, 93 tap), independent re-check passed, and
the mutation check (instance removed) was rejected. No disagreement, so nothing
filed upstream.

### `--require-klt` failure mode

With `klayout` importable but `klt` off `PATH`, `--require-klt` prints
`FAILED — --require-klt was given but klt is not on PATH.` and exits 1; without
the flag the same environment prints `SKIPPED` and exits 0.

### CI status

CI now installs the pinned klt and passes `--require-klt`, so this step is a
live signal there and the Run 1 caveat "Live CI verification not performed" is
superseded. The CI log itself is not yet observed by this entry: the first CI
run on the PR carrying this change is the evidence, and this line should be
amended by a later run entry if it differs.

## Run 3 — 2026-11-07

- Toolkit: `klt 0.9.1` (`klayout-tools==0.9.1`, the version pinned in
  `.github/workflows/ci.yml`), installed into a throwaway venv, on Linux 7.0.0
  (aws).
- Command: `PATH=<venv>/bin:$PATH ./scripts/puzzle-regression.sh --no-fetch --require-klt`
  (new in #68; ~30 s). Outputs went to gitignored `build/`.

### Puzzle: both extractors vs `evidence/puzzle-extracted.v`

`tools/extract` and `tools/klt-extract` each reported **EQUIVALENT** from
`tools/compare`: 13 ports, 728 signal cells matched 1:1, 739 nets, 890 fill
cells by count. `tools/floating-nets` found exactly one non-port, loaded,
undriven net in each netlist (two load pins), as in Run 1. The mutation check
(an instance removed from the klt netlist) was rejected. Exit 0.

### Failure modes exercised

- With `klt` off `PATH`, `--require-klt` prints `FAILED — --require-klt was
  given but klt is not on PATH.` and exits 1.
- A local `klt 0.9.2.dev244+g92e2b15a66f2` gave the same results.

No disagreement between extractors, so nothing filed upstream. Live CI
verification not performed: the first CI run on the PR is the evidence.

## Run 4 — 2026-11-20

The pin-bump run (issue #157): `klayout-tools` 0.9.2 was published and CI moved
from 0.9.1 to 0.9.2. Both gates were run once, locally, before pushing.

- Toolkit: `klt 0.9.2` (`klayout-tools==0.9.2` from PyPI, now the version pinned
  in `.github/workflows/ci.yml`), with `klayout==0.30.13`, installed into a
  throwaway venv, on Linux 7.0.0 (aws).
- Commands: `PATH=<venv>/bin:$PATH ./scripts/warmup-regression.sh --no-fetch
  --require-klt` and `PATH=<venv>/bin:$PATH ./scripts/puzzle-regression.sh
  --no-fetch --require-klt` — one local `klt extract` per layout, as in Runs 2
  and 3.

### Warm-up: `04_final.gds` vs published `01_netlist.v`

Step 5 reports `klt cross-check: PASSED (equivalent to 01_netlist.v)`:
`tools/compare` **EQUIVALENT**, 6 ports, 79 signal cells matched 1:1, 84 nets,
151 fill cells by count (58 decap, 93 tap), independent re-check passed, and the
mutation check (an instance removed from the converted netlist) was rejected.
Identical counts to Run 2 on 0.9.1.

### Puzzle: `puzzle.gds` vs `evidence/puzzle-extracted.v`

`tools/extract` and `tools/klt-extract` each reported **EQUIVALENT** from
`tools/compare`: 13 ports, 728 signal cells matched 1:1, 739 nets, 890 fill
cells by count (204 decap, 10 diode, 676 tap) — identical counts to Runs 1 and
3. `tools/floating-nets` found exactly one non-port, loaded, undriven net in
each netlist (two load pins), the confirmed floating input of Run 1. The
mutation check (an instance removed from the klt netlist) was rejected. Exit 0.

### Verdict on 0.9.2

No regression on either layout and no disagreement between extractors, so
nothing was filed upstream and `evidence/upstream.md` is unchanged. Live CI
verification not performed at recording time: the first CI run on the PR
carrying the pin bump is the evidence; this entry is amended by a later run if
CI differs.

## Run 5 — 2026-12-17

**The layout supports the join at `a31oi_2.A1`.** Two routes land on separate
local-interconnect (LI) pads. Inside the cell, contacts connect both pads to
one polysilicon conductor. The reference extractor starts at LI and misses
that path. This revises Run 1’s interpretation of the two-load net at this site.

### Extraction and warm-up control

Canary `6ee49c3f7b67`, layout `ffd53e0ba24e`, KLayout 0.30.14 throughout.
For each row I ran the following from the repo root with that build’s `klt`
on `PATH`. The raw count comes from `klt`. The signal-net count and verdict
come from the graph comparison.

```sh
klt extract puzzle/puzzle.gds --deck sky130 --abstract-cells 'sky130_fd_sc_hd__*' -o build/check.sp
tools/klt-extract --from-spice build/check.sp -o build/check.v
tools/compare build/check.v evidence/puzzle-extracted.v
tools/floating-nets build/check.v
```

| klt build | Raw nets | Signal nets | Comparison with reference | Undriven nets with loads |
|---|---:|---:|---|---:|
| 0.9.2 (CI release) | 868 | 739 | EQUIVALENT | 1 (two loads) |
| `262c5454952a` (parent) | 868 | 739 | EQUIVALENT | 1 (two loads) |
| `9edf835f5ac6` (first affected, #6742 pad join) | 867 | 738 | NOT EQUIVALENT | 0 |
| `0.10.6.dev130+gbd2c51c51fe4` | 867 | 738 | NOT EQUIVALENT | 0 |

The first affected and development builds both printed the same diagnostic:

```text
--abstract-cells joined routed pads of the same pin: sky130_fd_sc_hd__a31oi_2_0.A1: $840 and $788
```

Identify the nets by their endpoints. In the reference, `net_00575` feeds
`a31oi_2.A1` and `a311o_2.A1`. Separately, `and2_2.X` drives `nor3_2.C`
on `net_00557`. In the development output all four pins share one net.
`tools/compare` reports `net-correspondence-conflict` at `a31oi_2.A1` with
728 signal cells on each side. The anonymous numbers in the warning are run-specific.

I also ran `scripts/puzzle-regression.sh --no-fetch --require-klt` and
`scripts/warmup-regression.sh --no-fetch --require-klt` with 0.9.2 and
`bd2c51c51fe4`. The puzzle gate passed with 0.9.2 and exited 1 at step 5
on the development build. Both warm-up runs matched the published netlist
(79 signal cells, 84 nets) and rejected the dropped-instance mutation.

### Contact trace at the disputed input

Coordinates are in µm in the top cell. At `a31oi_2_172770_89520` the four
`A1` markers (67/16) sit on one LI rectangle (67/20), from (174.895, 90.865)
to (175.605, 91.485). A separate, unlabelled LI rectangle lies 0.240 µm to
its left. Each route has a landing on its own pad:

| Route in the reference | External landing | Connection inside the cell |
|---|---|---|
| Two `A1` loads | Met1 reaches labelled LI through an mcon (67/44) centred at (175.490, 90.950). | Two licons (66/44), centred at (174.980, 91.320) and (175.410, 91.320), connect this LI to poly (66/20). |
| `and2_2.X` to `nor3_2.C` | Met2 reaches the unlabelled LI through via1 (68/44), met1 and mcon at (174.570, 91.290). | A licon centred at (174.570, 91.320) lands on the **same continuous poly polygon**. |

I checked the four endpoints independently of `klt`’s pin resolution. In
KLayout I flattened the full top cell’s drawing layers (datatype 20) and
connected adjacent layers through their cuts (datatype 44) with
`LayoutToNetlist`. The LI probe points for `and2_2.X`, `nor3_2.C`,
`a31oi_2.A1` and `a311o_2.A1` were respectively (169.050, 86.190),
(175.465, 96.730), (175.005, 90.950) and (179.165, 91.290).

| Conductor stack and in-memory control | Components among those four probes |
|---|---|
| LI through met5 (67–72) | Two pairs, exactly as in the reference |
| Add poly and licon (66/20 and 66/44) | All four pins together |
| Omit only the unlabelled pad’s licon from the full stack | Two pairs again |
| Restore that licon and omit only the mcon on that pad | Two pairs again |

<details>
<summary>Reproduce the four connectivity checks with the KLayout Python wheel</summary>

Run from the repo root after fetching the layout. Coordinates below are in
integer database units (1 nm).

```python
import klayout.db as db

layout = db.Layout()
layout.read("puzzle/puzzle.gds")
top = layout.top_cell()
probes = [(169050, 86190), (175465, 96730), (175005, 90950), (179165, 91290)]

def components(first_layer, omit=None):
    tracer = db.LayoutToNetlist("trace", layout.dbu)
    metal = {}
    for layer in range(first_layer, 73):
        shapes = top.begin_shapes_rec(layout.layer(layer, 20))
        metal[layer] = db.Region(shapes).merged()
        tracer.register(metal[layer], f"draw{layer}")
        tracer.connect(metal[layer])
    for layer in range(first_layer, 72):
        cuts = db.Region(top.begin_shapes_rec(layout.layer(layer, 44))).merged()
        if omit and layer == omit[0]:
            x, y = omit[1:]
            cut = cuts.interacting(db.Region(db.Box(x-1, y-1, x+1, y+1)))
            assert cut.size() == 1
            cuts -= cut
        tracer.register(cuts, f"cut{layer}")
        tracer.connect(cuts)
        tracer.connect(metal[layer], cuts)
        tracer.connect(cuts, metal[layer + 1])
    tracer.extract_netlist()
    ids = [tracer.probe_net(metal[67], db.Point(*xy)).cluster_id for xy in probes]
    return [ids.index(net) for net in ids]  # First probe on each component.

assert components(67) == [0, 0, 2, 2]
assert components(66) == [0, 0, 0, 0]
assert components(66, (66, 174570, 91320)) == [0, 0, 2, 2]
assert components(66, (67, 174570, 91290)) == [0, 0, 2, 2]
```

</details>

### Pin and reference recommendation

Keep CI at `klayout-tools==0.9.2` / `klayout==0.30.13` for this investigation.
Before moving the pin, update the reference extractor to account for proven
cell-internal pin connections, and re-evaluate the golden netlist and
floating-net expectation against this trace. Any change to the extractor or
pin should cite these contacts and rerun both regressions with the graph
comparison and mutation checks enabled.

The existing upstream report proposes keeping these routes separate. I posted
the contact trace and a synthetic two-pad control there. On the synthetic
layout the development build joins the tips with both licons present and
separates them when one is removed. [Upstream results and reproducer](https://github.com/2AMLogic/klayout-tools/issues/9968#issuecomment-7803205397)

## Run 6 — 2026-12-17

**The reference extractor accounts for contacted internal pads, the golden is
regenerated from it, and the CI pin moves with it.** This is the follow-up Run 5
asked for. Canary `0118e514deed` plus this change, and every command below
repeated on `4977104b5f56` plus this change after the pre-push sync, with the
same results; layout `ffd53e0ba24e`, KLayout 0.30.13 in the throwaway
environments and 0.30.14 under the host build's own interpreter.

### The reference extractor

`tools/gds_extract.py` now extends a signal pin with the `li1` pads that
cell-internal poly contacts to it (`_add_contacted_pads`). The rule is scoped
to a pin: poly is followed from the pin's own `li1` islands through `licon`
(66/44) contacts, pad to pad, and never into an `li1` island another pin
anchors.

Putting poly and licon into the global conductor stack was tried first and is
wrong. It gives the puzzle 728 nets, not 738: `sky130_fd_sc_hd__conb_1` ties
`HI` to the `VPWR` rail and `LO` to `VGND` through a poly strap, so all six
instances' `HI` and `LO` nets were absorbed into the supply rails. The same
stack on `a31oi_2.A1` is the join Run 5 traced, so the difference between the
two cells is not geometric by itself: it is that one pad belongs to no other
pin and the other belongs to a supply pin.

One net is merged on `puzzle.gds`, pin for pin and nothing else: every pin of
all 1,618 instances maps from exactly one previous net to one new net, no net
splits, and the only merge is `net_00557` with `net_00575`, the four endpoints
of Run 5. `warmup/04_final.gds` is unchanged against `01_netlist.v`.

Generated net names are now assigned after the last union rather than at a
pin's first touch. A pin whose pads land on two nets joins them, and naming at
first touch left one physical net under two names whenever the second pad's
net had been named already; `tools/test-extract` caught it on a synthetic
layout. Warm-up numbering stays the same. In the puzzle, the merged net keeps
`net_00557` and the nets following the old `net_00575` shift down by one.

`tools/test-extract` covers the join in two places, and both failed on the
previous extractor:

- **Synthetic.** A one-pin cell reaches an unlabelled pad through one poly
  strap, with a route landed on that pad. Driver, pin and load share one net.
  Three controls must not join: the pad's licon removed, the route's mcon
  onto the pad removed, and the pad tied to a `VPWR` rail inside the cell.
- **The layout.** The four Run 5 endpoints, found by their probe points, share
  one net in the netlist the CLI writes. Removing the unlabelled pad's licon
  (`66/44` at 174.570, 91.320 µm) or its mcon (`67/44` at 174.570, 91.290 µm)
  in memory restores the previous two pairs: `and2_2.X` with `nor3_2.C`, and
  `a31oi_2.A1` with `a311o_2.A1`. The mcon is drawn by a `VIA_L1M1_PR_MR`
  definition placed 2,696 times, so the control re-points that one instance
  at a private copy of the definition.

### The regenerated golden

```sh
./tools/extract puzzle/puzzle.gds -o evidence/puzzle-extracted.v \
    --json evidence/puzzle-netlist.json --stats
```

738 emitted signal instances, 890 fill, 92 flip-flops (84 `dfrtp`, 4 `dfstp`,
4 `dfxtp`), **738 nets**, 13 named ports. Every other line of the report is the
one `evidence/extraction-notes.md` recorded, including the via counts. The
Verilog and JSON fixtures agree instance for instance. `tools/floating-nets`
reports **0** on the new golden and **1** (two loads) on the previous one,
which an explicit `--expect 0` rejects. The old `net_00575` is now part of
`net_00557`. The new golden uses the name `net_00575` for the former
`net_00576`, so references to these generated names depend on the golden revision.

### The answer on the corrected golden

Stage 8's command, `python3 -m tools.sim.run_answer --netlist
evidence/puzzle-extracted.v --active-cycles 121 --observe-cycles 30`, with
`iverilog`, the `sky130_fd_sc_hd` models of the pinned open_pdks commit and
`python-sat==1.9.dev12`, run on the previous golden (sha256 `cd9599dd…`, the
one `evidence/independent-review.md` records) and then on this one
(`21a3197d…`). The two run logs differ only in the CNF size (108,609 against
108,633 clauses) and the solve time. Both re-solve to the 121-bit word
`evidence/puzzle-answer.md` records, both report `RESULT PASS` with `success`
asserting at cycle 129 in the gate-level simulation, and both decode the same
bytes under either bit order, `(* TWO STARS *)` among them. For the solved
input the join changes no output, so `evidence/puzzle-answer.md` stands on the
corrected netlist. Not re-run: the failure-message records in
`evidence/easter-eggs.md`, which read the undriven net as a free input.

### klt builds

Run 5's command sequence, against the corrected `evidence/puzzle-extracted.v`:

| klt build | Raw nets | Signal nets | Comparison with reference | Undriven nets with loads |
|---|---:|---:|---|---:|
| 0.9.2 (previous CI release) | 868 | 739 | NOT EQUIVALENT | 1 (two loads) |
| 0.10.0 (PyPI, the new CI pin) | 867 | 738 | EQUIVALENT | 0 |
| `0.10.6.dev130+gbd2c51c51fe4` (Run 5's dev build) | 867 | 738 | EQUIVALENT | 0 |

Both post-join builds print the same diagnostic as Run 5,
`--abstract-cells joined routed pads of the same pin:
sky130_fd_sc_hd__a31oi_2_0.A1: $840 and $788`, and `tools/floating-nets
--expect 0` fails on 0.9.2's netlist. 0.10.0 was published 2026-12-05, after
the pad-route join of 2026-11-22 (`9edf835f5ac6`), and depends on
`klayout>=0.30`, so CI keeps `klayout==0.30.13`.

### Both regressions

| Build | `scripts/puzzle-regression.sh --no-fetch --require-klt` | `scripts/warmup-regression.sh --no-fetch --require-klt` |
|---|---|---|
| 0.10.0, `klayout==0.30.13` | exit 0: `tools/extract` and `klt` each EQUIVALENT to the golden (13 ports, 728 signal cells 1:1, 738 nets, 890 fill); 0 floating nets on both; dropped instance rejected | exit 0: EQUIVALENT to `01_netlist.v` (6 ports, 79 signal cells, 84 nets, 151 fill) from both extractors; dropped instance rejected |
| `0.10.6.dev130+gbd2c51c51fe4` | exit 0, same counts and verdicts | exit 0, same counts and verdicts |

`scripts/puzzle-regression.sh` passes the expected floating-net count to both
`tools/floating-nets` calls explicitly; it is 0 since this run.

### CI pin

`.github/workflows/ci.yml` moves `klayout-tools==0.9.2` to `0.10.0` in the same
change as the golden. Neither lands alone: the old pin extracts the two-pair
graph this golden no longer holds, and the new pin extracts the joined graph
the old golden does not hold. The bump also moved the warm-up LVS layout
hash, so `evidence/warmup-klt-lvs-{01,02}.json` are re-recorded on 0.10.0
with unchanged verdicts (`evidence/warmup-klt-lvs.md`, Run 4).

Live CI verification not performed at recording time: the first CI run on the
PR carrying this change is the evidence, and this entry is amended by a later
run if CI differs. Not re-recorded: the puzzle LVS baseline
(`evidence/puzzle-klt-lvs-*`), which no CI step runs.
