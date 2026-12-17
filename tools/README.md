# tools/

Extraction, recognition, and simulation harness for this repo (see
`spec/puzzle.md` for the staged plan this implements against).

## In-stream labels, no PDK required (stages 2–3)

`spec/puzzle.md` originally assumed cell inventory was easy and pin geometry
needed a PDK ("every cell's pins resolved from the PDK, none guessed").
Reconnaissance for issue #1 found that assumption backwards: **pin
geometry is fully recoverable from the GDS stream itself.** Reading
`warmup/04_final.gds` and `puzzle.gds` with KLayout's Python API
(`klayout.db`), every pin — on every `sky130_fd_sc_hd__*` standard cell, and
on the chip's own top-level ports — carries a GDS text label on a known
layer, sitting inside the drawn shape that *is* that pin:

| Layer | Purpose | Where the text lives |
|---|---|---|
| `67/5` li1.label | signal pin names (`A`, `B`, `X`, `Y`, `A1`/`A2`/`A3`/`B1`, `B1_N`, `D`, `Q`, `CLK`, `RESET_B`, `S`, …) | inside each standard-cell definition |
| `68/5` met1.label | `VPWR`, `VGND` | inside each standard-cell definition |
| `64/5` nwell.label | `VPB` (n-well bias) | inside each standard-cell definition |
| `64/59` | `VNB` (substrate bias) — same GDS layer *number* as nwell, but the shape this label actually marks lives on the p-well layer, 122, not 64 (see `gds_layers.PIN_TARGET_LAYER`) | inside each standard-cell definition |
| `70/5` met3.label | top-level (chip) signal port names | drawn directly in the top cell |
| `71/5`, `72/5` met4/met5.label | top-level `VPWR`, `VGND` | drawn directly in the top cell |

So the PDK is a **cross-check, not a dependency**, for both stage 2 (cell
inventory) and stage 3 (pin geometry) of `spec/puzzle.md`. `tools/inventory`
and `tools/pins` need no PDK install to run to completion; `tools/pins
--pdk-crosscheck` uses one opportunistically, if resolvable, purely to
report disagreement — it is off by default and never required for a green
run.

### `tools/inventory` — top-cell instance census

    tools/inventory <path.gds> [--format json|markdown]

Walks the top cell's placed instances and classifies each by cell name:

- **`via`** — `VIA_*` routing cells (the place-and-route tool's via arrays).
- **`fill`** — `sky130_fd_sc_hd__tapvpwrvgnd_*` / `..__decap_*`: no signal
  connectivity, present for physical design rules only.
- **`sequential`** — the library's flip-flop/latch cell families (`dfxtp`,
  `dfrtp`, `dfstp`, …; see `gds_layers.SEQUENTIAL_FAMILIES`).
- **`logic`** — every other `sky130_fd_sc_hd__*` cell.
- **`other`** — anything matching neither a `VIA_*` nor a
  `sky130_fd_sc_hd__*` name. This is a deliberate, reported bucket, not a
  silent default: `puzzle.gds` places 36 instances of two cells named
  `INTERNAL_3` / `INTERNAL_7` (single unlabelled shapes on an otherwise
  unused layer, sized to the standard-cell row height) that are neither —
  see `evidence/inventory-puzzle.json`. Folding them into `via` or `logic`
  on a guess would have made the corrected counts below wrong twice over,
  so they are reported by name instead.

Also reports the top-level port names read off `70/5`/`71/5`/`72/5` (see the
table above), for both streams:

- `warmup/04_final.gds`: `A B S clk en rst_n`
- `puzzle.gds`: `I O[0] O[1] O[2] O[3] O[4] O[5] O[6] O[7] clk enable rst_n success`
  — exactly the variable set `example_inputs.vcd` declares.

Committed evidence: `evidence/inventory-warmup.json`,
`evidence/inventory-puzzle.json`. Running `tools/inventory puzzle/puzzle.gds`
against the stream disagreed with this repo's earlier README table on the
via/logic split (36 `INTERNAL_*` instances are neither, and `VIA_*` by literal
prefix match is 8,221, not 8,214) — the corrected, stream-derived numbers are
what `README.md`'s reconnaissance table now states; see that table for the
full corrected breakdown.

### `tools/pins` — per-cell pin abstracts

    tools/pins <path.gds> [-o DIR] [--keep-going] [--pdk-crosscheck]

For every distinct `sky130_fd_sc_hd__*` cell *definition* the stream uses,
builds a pin abstract — pin name → (layer, polygons in that cell's own local
coordinates, **not** the top-level placement) — by associating each pin-name
label with the drawn shape it lands inside on the corresponding `.pin`
(KLayout purpose datatype 16) layer. See `tools/gds_pins.py`'s module
docstring for the exact algorithm, including why a label's own GDS layer
*number* is not always the layer its pin shape lives on (the `VNB` case
above) and why a pin can have more than one occurrence without every
occurrence needing its own distinct shape (observed on
`sky130_fd_sc_hd__and2b_2`: a second, redundant label along the same net).

**Resolution is total-or-loud**: a pin with zero occurrences landing inside a
`.pin` shape is a hard error naming the cell and the pin (exit 1) — never a
silently empty or skipped pin. `tools/test-pins` proves this is enforced,
not just documented, with a deliberately corrupted synthetic cell.

Cell coordinates, not top-level coordinates: applying the placement's
instance transform to get a top-level polygon is stage 4's job (issue #2),
and keeping the two separate is what makes a cell's pin abstract cacheable
across every instance of that cell.

`--pdk-crosscheck` (optional, off by default) compares the derived pin
*names* per cell against a resolvable sky130 PDK's own behavioural Verilog
(`tools/pdk_crosscheck.py`, reusing `tools/sim/pdk.py`'s resolver). Run for
real against `puzzle.gds` on a machine with `sky130A` installed, it agrees
for 68 of 69 cells and finds one genuine, structural disagreement:
`sky130_fd_sc_hd__tapvpwrvgnd_1`'s library-declared `VPB`/`VNB` ports have no
corresponding label anywhere in the GDS definition for that cell — the tap
cell's well connection is not independently labelled the way every other
cell's is. That is a real property of the stream, not a bug in either the
resolver or the library.

Committed evidence: `evidence/pins-sky130_fd_sc_hd.json` (all 69 cells used
by `puzzle.gds`, zero unresolved pins, `--pdk-crosscheck` off — the default,
green-run form; local PDK install paths are not reproducible across
machines, so they are not baked into committed evidence).

### `tools/gds_layers.py`, `tools/klayout_env.py`

Shared knowledge: `gds_layers.py` holds the layer numbers, cell-name
classification, and pin-label-to-target-layer table above (all derived
empirically, cited inline with which check backs each claim);
`klayout_env.py` resolves an importable `klayout` Python module (preferring
whatever's already importable, then `$KLAYOUT_PYTHON`, then the interpreter
behind `klt` on `PATH` — `klayout-tools` already depends on it, so that
interpreter reliably has it without asking a contributor to `pip install`
anything extra) and re-execs into it if needed; `open_layout()` layers the
whole GDS-open preamble on top of it (existence check, `db.Layout().read()`,
raising `KlayoutResolutionError` / `LayoutReadError` naming the problem).
The CLIs that read a GDS stream all go through that one preamble, so any of
them works from a plain `python3` with no `klayout` package of its own, as
long as `klt` is on `PATH`.

## `tools/extract` — cell-level connectivity extraction (stage 4)

    tools/extract <path.gds> [-o out.v] [--json out.json] [--top NAME] [--stats]

Reads a placed-and-routed sky130 GDS stream directly (no PDK, and — unlike
`klt extract` — no device-level SPICE step) and emits a **gate-level**
Verilog + JSON netlist (`verilog_netlist.SCHEMA`) by tracing physical
connectivity through the routing stack. `-o` writes structural Verilog
(stdout if omitted); `--json` additionally writes the canonical JSON form;
`--stats` prints the extraction report (below) to stderr even when both
outputs are files. Backed by `tools/gds_extract.py`; issue #1's cell
inventory (`gds_layers.classify`) and pin abstracts
(`gds_pins.resolve_cell_pin_shapes`) are the two building blocks this reuses
rather than re-deriving.

### Conductor stack and via handling

The routing stack this reads, bottom to top, and what bridges each
consecutive pair:

| Conductor (drawn, datatype 20) | GDS layer | Via above it (datatype 44) | GDS layer |
|---|---|---|---|
| `li1` | 67 | `mcon` | 67 |
| `met1` | 68 | `via` | 68 |
| `met2` | 69 | `via2` | 69 |
| `met3` | 70 | `via3` | 70 |
| `met4` | 71 | `via4` | 71 |
| `met5` | 72 | — | — |

(Confirmed empirically, not assumed: every `VIA_*` cell definition in both
`warmup/04_final.gds` and `puzzle.gds` draws shapes on *exactly* the
conductor-layer pair its own via-cut layer number predicts — e.g.
`VIA_M2M3_PR` draws on 69/20, 70/20 and 69/44, and nothing else.)

Two independent geometry sources feed each conductor/via layer, both
required:

- **Drawn directly in the top cell** — the P&R tool's own routing shapes
  (`met1`-`met5` carry these; `li1` never does — see below).
- **Drawn inside a `VIA_*` cell definition, transformed by its placement.**
  `VIA_*` instances are the P&R tool's via arrays/singles; their own cell
  definitions draw the *conductor* pads on both sides of the via as well as
  the cut itself (e.g. `VIA_L1M1_PR_MR` draws 67/20, 68/20 **and** 67/44). On
  both designs this repo works with, `li1` conductor geometry at the top
  level comes *exclusively* from `VIA_*` cells — the top cell itself draws
  zero `li1` shapes directly, since `li1` is confined to standard-cell rows.

Same-layer connectivity is a `klayout.db.Region.merged()` over all shapes on
that layer (from both sources above): touching/overlapping shapes on one
layer become one physical "island". Vertical connectivity unions an island on
layer N with an island on layer N+1 wherever a via-layer shape (drawn or
`VIA_*`-cell-contributed, same two sources) touches both. This is a plain
union-find, not `klayout.db.LayoutToNetlist` — the latter's device/circuit
model is built for polygon-to-transistor recognition; this problem only
needs polygon-to-polygon connectivity, so a direct implementation is both
simpler and easier to audit than fitting a black-box-cell shape into an LVS
engine designed for something else.

**Standard cells are black boxes for *naming*, not for *conductivity*.**
Only a cell's declared pins (`gds_pins`) ever become a net *connection* in
the output — nothing about a cell's unlabelled internal geometry is ever
exposed as a signal name. But restricting the conductor *pool* itself to only
`VIA_*`-instance geometry produced false "unconnected pin" errors on real,
connected pins in `warmup/04_final.gds` — traced to two real physical
mechanisms a purely pin-and-via model misses:

1. **A `.pin`-purpose marker is not always a pin's full net extent inside the
   cell.** A high-drive-strength cell (parallel transistor legs, e.g.
   `clkbuf_16`) can expose several separate `.pin` tabs for the same pin,
   tied together by one much larger underlying `li1` "draw"-purpose shape —
   and a via may legally land anywhere on that larger shape, not only inside
   a narrow tab. `gds_extract._expand_pin_shapes` expands each pin's
   marker(s) to the full **cell-local** merged island they sit on (a
   same-layer merge scoped to one cell definition) before transforming to
   top-level coordinates.
2. **Some nets are distributed by direct `li1` abutment between adjacent
   standard-cell instances, with no `VIA_*` cell anywhere nearby.** Confirmed
   directly on `warmup/04_final.gds`: `sky130_fd_sc_hd__dfrtp_2`'s
   `RESET_B` pin (wired `.RESET_B(rst_n)` on all 16 instances in
   `warmup/01_netlist.v`) has no `VIA_*` cell within 1.67 µm of its own pin
   shape — the reset signal reaches it via a neighbouring instance's own
   `li1` geometry touching the pin directly. `gds_extract._gather_regions`
   therefore includes **every** placed instance's own drawn shapes (standard
   cells and fill cells too, not only `VIA_*`) in the global conductor pool.
3. **A pin can offer a landing site that neither a marker nor a label
   announces.** `sky130_fd_sc_hd__a31oi_2` has a second `li1` pad on its `A1`
   gate poly, reached from the labelled pad through a `licon` (66/44) onto one
   `poly` (66/20) strap and back, and `puzzle.gds` lands a route on it
   (`evidence/klt-extract.md`, Run 5). `gds_extract._add_contacted_pads`
   extends each signal pin with the `li1` pads that cell-internal poly
   contacts to it. It follows poly pad to pad but never enters an `li1`
   island another pin anchors: an island a signal pin's marker sits on, or
   one reached from a supply pin's marker through the cell's own via cuts.
   That exclusion is what keeps the rule off `sky130_fd_sc_hd__conb_1`, which
   ties `HI` to the `VPWR` rail and `LO` to `VGND` through a poly strap — one
   conductor at the device level, two pins at the cell level. Poly and licon
   in the global conductor pool instead extract `puzzle.gds` to 728 nets, the
   `HI` and `LO` nets of all six `conb_1` instances absorbed into the rails
   (Run 6).

The first two were found by running the extractor and chasing its first false
"unconnected pin" down to real GDS geometry, not by inspection — see
`evidence/extraction-notes.md` for the full trace of both. The third was
found by the two extractors disagreeing on one net.

### Supply pins (VPWR/VGND/VPB/VNB)

`VPWR`/`VPB` pins collapse to a single net `"VPWR"`; `VGND`/`VNB` collapse to
`"VGND"` — by pin **name**, never resolved geometrically, and never emitted
as a connection on any instance in the output (matching both
`warmup/01_netlist.v`, which never wires power pins, and this repo's own
simulation harness, `tools/sim/icarus.py`, compiled without
`USE_POWER_PINS`). `VPB`/`VNB` resolve to shapes on the nwell/pwell layers
(64/122) entirely outside the `li1`-`met5` stack above, so there is no
top-level routing model to resolve them against even if that were wanted.

The same union-find is still run across the full stack purely as a sanity
check, independent of the name collapse: a net found carrying both a supply
label (`VPWR`/`VGND`, read from met4/met5 text) and a non-supply top-level
port label — or both `VPWR` and `VGND` at once — is a hard `ExtractionError`
("spurious supply short"), and the extraction report
(`tools/extract --stats`) prints the number of distinct physical islands each
supply label resolves to (expected: exactly 1 each) plus the total
name-collapsed connection count per supply, for a rough cross-check against
the fill-cell count. See `evidence/extraction-notes.md` for real numbers from
both designs.

### Pin-transform correctness

Every standard-cell instance's pin geometry is transformed from the cell's
own local coordinates to top-level coordinates via `db.Instance.dcplx_trans`
(KLayout's own placement transform, in microns — handles the 90-degree
rotations and mirrors sky130 rows use heavily without any hand-rolled
trigonometry). Neither design this repo works with uses instance arrays or
magnification (`db.Instance.is_regular_array()` is `False` and
`cplx_trans.mag == 1.0` for all 1,099 / 9,875 top-cell instances, checked
directly), so a plain `db.Trans` always applies. As a direct check on
transform correctness (the "highest-risk detail" issue #2 calls out), every
transformed pin polygon is asserted to lie inside its own instance's
bounding box (`db.DBox`, small tolerance for floating-point rounding) before
it is used for any connectivity query — a transform bug would show up as
this assertion failing, not as a silently wrong net.

### Instance naming

Emitted instance names are `<base-cell-name>_<x>_<y>`, where `(x, y)` is the
instance's own **transformed bounding box**'s lower-left corner in dbu — not
`db.Instance.trans.disp` (the raw placement pivot point), which two
instances can legitimately share while occupying disjoint footprints (e.g. a
`r180`-rotated and an `r0` instance placed in adjacent rows, confirmed on
`warmup/04_final.gds`: two distinct `sky130_fd_sc_hd__and2_2` instances at
the identical `disp`). The transformed bbox corner is unique per instance
(no two placed instances may legally overlap) and fully deterministic.

## `tools/klt-extract` — the second extractor (`klt extract --abstract-cells`)

    tools/klt-extract <path.gds> -o out.v [--abstract-cells GLOB] [--abstract-cell-lef LEF]
    tools/klt-extract --from-spice in.sp -o out.v

`tools/extract` is the independent reference. `tools/klt-extract` runs the
toolkit's own cell-level mode (`klt extract <gds> --deck sky130 --abstract-cells
'sky130_fd_sc_hd__*'`, klayout-tools#619/#620, both closed) and converts the
SPICE it emits (one `.SUBCKT` per cell type giving the pin order, one `X` card
per placed instance) into the Verilog `tools/compare` reads. The conversion is
pin-for-pin; a node-count mismatch or an undeclared cell is a hard error.
`tools/test-klt-extract` covers it with a synthetic fixture (no `klt`, no
puzzle files).

`scripts/warmup-regression.sh` runs it as step 5: with `klt` on `PATH` the
converted warm-up netlist must compare equivalent to `01_netlist.v` (and a
damaged copy must be rejected); without `klt` the step prints `SKIPPED` and is
not counted as a pass. CI installs only the `klayout` wheel, so it skips this
step. Recorded runs, including the puzzle cross-check against
`evidence/puzzle-extracted.v`, are in `evidence/klt-extract.md`.

`scripts/puzzle-regression.sh` runs the same conversion against
`evidence/puzzle-extracted.v`. On `puzzle.gds` the two extractors agree only
from the first `klt` release that joins routed pads of one abstracted pin
through the cell, 0.10.0, because the reference accounts for those pads too
(`_add_contacted_pads`): CI's `klayout-tools` pin and the golden move
together (`evidence/klt-extract.md`, Run 6).

## `tools/vcd` — minimal VCD reader/writer

`tools/vcd/reader.py` / `tools/vcd/writer.py` parse and emit the subset of
IEEE 1364 VCD this repo needs: `$timescale`, `$scope`/`$var`/`$upscope`,
and `$dumpvars`/value-change sections with scalar and vector values. It is
deliberately not a general-purpose VCD library — the format is small enough
that a dependency is optional here, not required (see the module docstrings
in `tools/vcd/model.py`). Round-trips `puzzle/example_inputs.vcd` losslessly
(same signal histories in, same signal histories out).

## `tools/sim` — simulation harness

Builds on `tools/vcd` plus [Icarus Verilog](http://iverilog.icarus.com/)
(`iverilog`/`vvp`) to simulate gate-level `sky130_fd_sc_hd` netlists —
Icarus is what `klt functional-verification` already targets alongside
Verilator, and is sufficient for this repo's 92-flop scale.

| Module | Role |
|---|---|
| `tools/sim/pdk.py` | resolves `sky130_fd_sc_hd`'s behavioural Verilog models (see below) |
| `tools/sim/icarus.py` | thin `iverilog`/`vvp` wrapper with the compile defines the models need |
| `tools/sim/testbench.py` | generates directed-test and VCD-replay Verilog testbenches |
| `tools/sim/directed.py` | the `A + B == 496` directed test (stage 5) |
| `tools/sim/replay.py` | general VCD replay + trace diff (stage 6) |
| `tools/sim/warmup_recorder.py` | records a shift-load stimulus to a VCD (protocol shared with `testbench.py`; used by the replay self-test and the cross-netlist check below) |
| `tools/sim/selftest_replay.py` | self-tests `replay.py` against the warm-up (see `evidence/warmup-sim.md`) |
| `tools/sim/selftest_tracediff.py` | self-tests `replay.py`'s `diff_output_traces` on in-memory VCD documents: directed traces pin the held-value rules (the event written last at a repeated timestamp is the one held, the first output listed is the one reported when two diverge at one time, the recording's last change of any signal is the cutoff, and an output with no value is skipped on the recorded side and reported on the simulated side), 1,000 seeded document pairs agree with the comparator that read each history per lookup, and a history count pins one history per output per document (issue #252: 2 over 2,000 timestamps, where the per-lookup comparator builds 8,004, with a control on that comparator); needs no PDK, `iverilog`, `python-sat` or `puzzle/` file |
| `tools/sim/selftest_testbench.py` | self-tests `testbench.py`'s `build_vcd_replay_testbench` on in-memory VCD documents: directed fixtures pin the replay stimulus rules (signals sharing a VCD identifier each take every change of it, output and unrelated changes are not driven, same-time events on one signal keep their document order, the signals at one timestamp are alphabetical whatever the listed order, an input written out of time order is driven in time order, a scoped signal is found by its name, a vector is driven as one assignment, and an input with no change is only declared), 1,000 seeded documents give the generator's Verilog byte for byte as the generator that read one history per input wrote it, and a change-list pass count pins one pass for one, three or five inputs where that generator scans once per input (issue #266); needs no PDK, `iverilog`, `python-sat` or `puzzle/` file |
| `tools/sim/selftest_pdk.py` | self-tests `pdk.py`'s resolution order and its no-PDK-anywhere failure path (all three sources mocked; needs no PDK) |
| `tools/sim/selftest_portmap.py` | self-tests the multi-bit (per-bit-port) `port_map` connection logic against a synthetic DUT (needs a PDK to compile against, but no sky130 cells) |
| `tools/sim/selftest_cli.py` | self-tests the five `run_*` CLIs' `main()` return contracts: the argparse exit, the nonexistent-input exit code, the `run_solve` `return rc` tail with collaborators mocked, and the PDK-resolution-error exit in both solver CLIs (failure injected in-process; no PDK, no `iverilog`, no `python-sat`) |
| `tools/sim/selftest_celltable.py` | self-tests `celltable.py`'s port-direction parsing: the #98 declaration-style contracts (`input wire A1;` vs bare `input A1;`, `reg`/`logic` keywords, power-only cells staying absent, the two distinct `CellTableError` messages) plus issue #106's supply-pin filter (a no-PDK fixture check, a negative control, and a golden check — resolved via `resolve_sky130_models()` — that the 69-cell port map is unchanged vs `evidence/portmap-sky130_fd_sc_hd.json`) |
| `tools/sim/run_warmup_directed.py` | CLI for the directed warm-up test |
| `tools/sim/run_vcd_replay.py` | CLI for general VCD replay |
| `tools/sim/run_warmup_cross_check.py` | CLI: cross-netlist agreement on `S` between a reference and a candidate warm-up netlist over a shared randomized stimulus (issue #5 acceptance criterion 2) |
| `tools/sim/celltable.py` | measures each standard cell's truth table by simulating the PDK models (stage 7) |
| `tools/sim/seqmodel.py` | cycle-level Boolean model of a netlist: flops + topologically ordered gates (stage 7) |
| `tools/sim/selftest_seqmodel.py` | self-tests `seqmodel.py`'s clock-path checks on six inline netlists (a direct and a buffered clock build the expected model; an undriven clock net, an inverter and a clock cycle raise their exact `ModelError`; a design with no flip-flop builds with no clock walk), counts instance-list scans in `build_model()` to pin the one clock-path index shared by every flip-flop (issue #245: two scans with flip-flops, one without, plus a control that patches the per-flip-flop rebuild back in), and checks that a gate with an input pin left unconnected raises a `ModelError` naming the instance, the cell and the pin rather than a raw `KeyError` (issue #254); needs no PDK, `iverilog`, `python-sat` or `puzzle/` file |
| `tools/sim/structure.py` | flip-flop-level structural analysis: does the state decompose? (stage 7) |
| `tools/sim/selftest_structure.py` | self-tests `structure.py`'s `analyze()` on three models built in memory (two shift registers with hold stages, a cluster with feedback and a counter broadcast to a shift chain build the expected `StructureReport`, field for field), checks 1,000 seeded models against the report as the pre-#299 code wrote it — every cone rebuilding the gate-output index and the primary-input set — and counts gate-list iterations to pin the one depth-and-index pass, with a control on that per-cone reference (issue #299); needs no PDK, `iverilog`, `python-sat` or `puzzle/` file |
| `tools/sim/selftest_sccs.py` | checks the order of strongly connected components against the previous traversal on directed fixtures, all 65,536 four-vertex graphs, and 300 seeded graphs. Exercises the structural report and verifies one sort and one iterator per DFS frame (issue #300). Runs without a PDK, `iverilog`, `python-sat` or fetched files |
| `tools/sim/selftest_shift_chains.py` | checks the shift-register chains against the pass that filtered the flop list on every step of every chain: directed fixtures (a fork, an isolated cycle, independent equal-length chains, a counter broadcast to a chain), all 65,536 four-vertex graphs, and 5,000 seeded graphs in shuffled model order with broadcast sets. Exercises the structural report and verifies two passes over the flop list, with a control on the reference (issue #312). Runs without a PDK, `iverilog`, `python-sat` or fetched files |
| `tools/sim/bmc.py` | bounded model checking — CNF unrolling + SAT (stage 7) |
| `tools/sim/solve.py` | the model → structure → solve → verify-by-simulation pipeline (stage 7) |
| `tools/sim/run_solve.py` | CLI for that pipeline |
| `tools/sim/selftest_solve.py` | known-answer self-test of the whole solver stack against the warm-up |

Which of these run in CI: `scripts/sim-selftests.sh` (issue #108) gates
`selftest_pdk`, `selftest_seqmodel`, `selftest_structure`,
`selftest_sccs`, `selftest_shift_chains`, `selftest_tracediff`,
`selftest_testbench`, `selftest_answer`, `selftest_portmap`,
`selftest_celltable` (gated in by issue #122),
`selftest_replay` and `selftest_solve` (gated in by issue #118), plus the
directed `run_warmup_directed` run — the shift-load
protocol's semantic gate, whose cases carry `expected_s` from `A + B == 496`
(`selftest_replay` alone cannot catch a protocol mutation: it records and
replays against the same netlist, so both sides move together). CI runs the
gate with `--require-pdk` after the fetch step, so a missing `iverilog`, PDK
or `python-sat` fails the job rather than skipping — `selftest_solve`
additionally needs `python-sat`, pinned in CI because the package publishes
no stable release; `selftest_cli` runs separately, ahead of the fetch, on
purpose (#102: embargo-trivial).

### Where the behavioural models come from, and how to install them

Simulating a `sky130_fd_sc_hd` netlist needs the standard-cell library's
behavioural Verilog (`sky130_fd_sc_hd.v` + its UDP primitives,
`primitives.v`) — genuinely external content, unlike the pin geometry the
KLayout tech stream carries. It is **not vendored** here: the sky130 PDK is
Apache-2.0, so vendoring would be permissible, but `CLAUDE.md` §3's fetch-
rather-than-vendor habit is the right default for this too, and a resolver
keeps the repo small and always current with whatever install is actually on
the machine.

`tools/sim/pdk.py::resolve_sky130_models()` resolves it, in order:

1. `klt pdk find --pdk sky130A --format json` — klayout-tools' own PDK
   resolver (its documented search order: `$PDK`/`$PDK_ROOT`, then
   well-known install roots including `~/.volare`), if `klt` is on `PATH`.
2. `$PDK_ROOT/sky130A/...` directly, if `klt` is unavailable or its
   resolution doesn't include a verilog dir.
3. `~/.volare/sky130A/...` directly, matching volare's default install
   location, as a last resort.

If none of these find both `primitives.v` and `sky130_fd_sc_hd.v`,
resolution fails with **one actionable line** and a non-zero exit — never a
silent skip or a green run against an empty model set:

```
No resolvable sky130 PDK found (looked for sky130_fd_sc_hd's behavioural
Verilog via `klt pdk find --pdk sky130A`, $PDK_ROOT, and ~/.volare). Install
one with volare: `pip install volare && volare enable
$(volare ls-remote sky130 --limit 1 -f '{version}')`, or point $PDK_ROOT at
an existing open_pdks sky130A install, then re-run.
```

That failure path is covered by a committed self-test rather than a manual
check — it pins `klt`/`$PDK_ROOT`/`~/.volare` at controlled temporary
directories so the no-PDK-anywhere case is reachable even on a machine that
*does* have a PDK installed, and includes positive controls for all three
sources so the failure assertions cannot pass vacuously:

```sh
python3 -m tools.sim.selftest_pdk
```

It needs no PDK, no `klt` and no simulator; recorded output is in
`evidence/warmup-sim.md`.

Every evidence record this harness produces states which of the three
sources resolved, plus the PDK version and the exact model file paths used
(`ResolvedModels.describe()`) — a simulation whose model provenance is
unstated is not re-runnable (CLAUDE.md §5).

### Compile-time defines

`sky130_fd_sc_hd.v` selects among functional/timing and power-pin/no-power-
pin model variants via `` `ifdef ``. `tools/sim/icarus.py` always compiles
with:

- `FUNCTIONAL` defined — picks the simulation functional model, not the
  SDF-timing-oriented one (no setup/hold checks to violate at zero-delay).
- `USE_POWER_PINS` left **undefined** — this repo's netlists (both
  `warmup/01_netlist.v` and, once it exists, an extracted netlist) don't
  wire `VPWR`/`VGND`/`VPB`/`VNB` explicitly, so the port list without those
  pins is the one that matches.
- `UNIT_DELAY=#1` — the primitive instantiations inside the models
  (`` `UNIT_DELAY dff0 (...) ``) need this macro defined to compile at all;
  `#1` avoids zero-delay races without materially affecting a cycle-level
  functional check.

### Usage

Directed warm-up test (stage 5, no VCD or extractor needed):

```sh
python3 -m tools.sim.run_warmup_directed \
    --netlist puzzle/warmup/01_netlist.v \
    --random 50
```

VCD replay (stage 6, needs an extracted netlist). A netlist extracted
straight from GDS pin labels has no bus abstraction — a multi-bit signal
like `O[7:0]` becomes eight separate scalar, escaped-identifier DUT ports
(`\O[0]` .. `\O[7]`), not one vector port — so `--port-map` accepts a
colon-separated list of per-bit DUT port names (bit 0 first) for such a
signal, in place of a single name:

```sh
python3 -m tools.sim.run_vcd_replay \
    --netlist evidence/puzzle-extracted.v \
    --vcd puzzle/example_inputs.vcd \
    --top puzzle \
    --inputs clk,rst_n,enable,I \
    --outputs O,success \
    --port-map "clk=clk,rst_n=rst_n,enable=enable,I=I,success=success,O=\O[0]:\O[1]:\O[2]:\O[3]:\O[4]:\O[5]:\O[6]:\O[7]"
```

`--port-map` defaults to the identity map (recorded signal name == DUT port
name) when omitted, for netlists that do declare a proper vector port.

Cross-netlist agreement (issue #5 acceptance criterion 2 — an independent,
functional counterpart to the structural comparator): records a randomized
shift-load stimulus against a reference netlist and replays it against a
candidate, diffing `S` cycle-for-cycle:

```sh
python3 -m tools.sim.run_warmup_cross_check \
    --reference puzzle/warmup/01_netlist.v \
    --candidate evidence/warmup-extracted.v \
    --cases 150 --seed 496
```

Replay-engine self-test (exercises the full VCD replay path against the
warm-up, with no dependency on an extractor):

```sh
python3 -m tools.sim.selftest_replay
```

Trace-diff self-test (in-memory VCD documents pin the held-value rules of
`diff_output_traces` — the last event at a repeated timestamp, the listed
output order when two outputs diverge at one time, the recording's last
change as the cutoff, and an output with no value on either side — check
1,000 seeded document pairs against the comparator that read each history
per lookup, and count histories to pin one per output per document, with a
control on the per-lookup comparator; no PDK, `iverilog`, `python-sat` or
fetched file required):

```sh
python3 -m tools.sim.selftest_tracediff
```

Replay-testbench self-test (in-memory VCD documents pin the replay
stimulus `build_vcd_replay_testbench` drives — aliases, document order at
a repeated timestamp, alphabetical order at one timestamp, time order over
a shuffled file, scoped names, vectors and an input with no change — check
1,000 seeded documents against the generator that read one history per
input, byte for byte, and count change-list passes to pin the one pass,
with a control on that generator; no PDK, `iverilog`, `python-sat` or
fetched file required):

```sh
python3 -m tools.sim.selftest_testbench
```

Multi-bit port-map self-test (exercises the per-bit-port `port_map`
connection logic — including a reversed-bit-order negative control and a
corrupted-recording detection check — against a synthetic DUT, no GDS or
sky130 cells needed):

```sh
python3 -m tools.sim.selftest_portmap
```

PDK-resolver self-test (resolution order + the no-PDK-anywhere failure
path; no PDK, `klt` or simulator required):

```sh
python3 -m tools.sim.selftest_pdk
```

CLI `main()` self-test (the five `run_*` entry points' return contracts —
exact `int` return values rather than just the shell exit status, plus the
`run_solve` `--verify` success/failure paths with its collaborators mocked;
no PDK, `iverilog` or `python-sat` required):

```sh
python3 -m tools.sim.selftest_cli
```

Port-direction-parse self-test (the `parse_port_directions` supply-pin
filter: a synthetic no-PDK fixture, a negative control that re-parses the
fixture with the pre-#106 narrow set, and a golden check that the 69-cell
port map is unchanged vs the committed baseline — the golden check resolves
the models with `resolve_sky130_models()` (issue #122: the map is measured
identical across the volare and ciel installs, so it no longer pins the
recorded path) and is skipped, naming the missing prerequisite, only when
no sky130 install resolves. `--only fixture` runs the no-PDK checks alone;
`--only golden` runs the golden check alone, and there a missing PDK is a
failure, not a skip — issue #286):

```sh
python3 -m tools.sim.selftest_celltable
```

Sequential-model self-test (six inline netlists pin the clock-path checks:
the model a direct or buffered clock builds and the exact `ModelError` an
undriven, inverted or cyclic clock raises, and an instance-list scan count
pins the one clock-path index every flip-flop's walk shares — with a control
that patches the per-flip-flop rebuild back in; a seventh checks that a gate
with an input pin left unconnected raises a `ModelError` naming the
instance, the cell and the pin, not a raw `KeyError`, issue #254. No PDK,
`iverilog`, `python-sat` or fetched file required):

```sh
python3 -m tools.sim.selftest_seqmodel
```

Structural-report self-test (three models built in memory pin the
`StructureReport` that two shift registers, a feedback cluster and a
broadcast counter build, field for field; 1,000 seeded models give the report
the pre-#299 code wrote, with every cone rebuilding the gate-output index and
the primary-input set, and a gate-list iteration count pins the one
depth-and-index pass — with a control on that per-cone reference; no PDK,
`iverilog`, `python-sat` or fetched file required):

```sh
python3 -m tools.sim.selftest_structure
```

Strongly connected component self-test. The suite checks component ordering,
deep chains and rings, and the report from `run_solve --structure` with
solver collaborators mocked. It also counts successor-list sorts and
iterator starts. It runs without a PDK, `iverilog`, `python-sat` or fetched
files.

```sh
python3 -m tools.sim.selftest_sccs
```

Shift-register chain self-test. The suite checks the ordered chains of
directed fixtures (a fork, an isolated cycle, independent equal-length
chains, a counter broadcast to a chain), every four-vertex graph and
seeded graphs in shuffled model order with broadcast sets, and the report
from `run_solve --structure` with solver collaborators mocked. It also
counts the entries of the flop list the pass visits — two per flop, where
the pass that filtered the list on every chain step took a full pass per
step — with a control on that reference. It runs without a PDK,
`iverilog`, `python-sat` or fetched files.

```sh
python3 -m tools.sim.selftest_shift_chains
```

All of the above except `selftest_cli` run in CI via
`scripts/sim-selftests.sh --require-pdk` (issue #108), together with the
directed `run_warmup_directed` run that gates the shift-load protocol's
semantics and `selftest_solve` (below), which needs `python-sat` besides
`iverilog` and the models (issue #118).
`selftest_cli` runs as its own earlier CI step, ahead of the puzzle fetch
(issue #102: embargo-trivial). `selftest_celltable` is split across the two
stages so each of its checks runs once per job (issue #286): the early step
runs `python3 -m tools.sim.selftest_celltable --only fixture` — the fixture,
negative control and declaration contracts, which need nothing — and the
gate passes `--celltable-golden-only`, which selects the golden 69-cell check
alone, once the PDK is provisioned and it resolves instead of skipping
(issue #122). With no argument the module and the gate both still run
everything.

See `evidence/warmup-sim.md`, `evidence/puzzle-replay.md` and
`evidence/puzzle-solve.md` for recorded results and current status.

## Solving for an output (stage 7)

Forward simulation answers "what does this design do with these inputs".
Stage 7 asks the inverse — "which inputs make `success` go high" — over a
92-flop state, which no amount of simulation can search. `spec/puzzle.md`
names the tool for that: bounded model checking / SAT.

Four layers, each usable on its own:

1. **`celltable.py` — cell functions are measured, not remembered.** A
   generated testbench instantiates every combinational cell type the netlist
   uses, sweeps all input combinations, and reads the outputs back out of the
   same `sky130_fd_sc_hd` behavioural models everything else here simulates
   against. Port directions are parsed from the model file's own
   declarations. Writing these tables from memory would put an unbacked claim
   underneath every result built on them.
2. **`seqmodel.py` — a cycle-level Boolean model.** Flops (D/Q/clock, async
   set/reset) plus the combinational gates between them in topological order.
   It *checks* the assumptions that make the reduction valid rather than
   assuming them: one clock domain reaching every flop through non-inverting
   buffers, no multiply-driven net, no combinational loop — each a hard error
   naming the offending net.
3. **`structure.py` — the structural question, asked before the solver.** It
   reports the state graph (edge `X -> Y` when flop `X` feeds flop `Y`'s `D`
   cone): weakly-connected components (independent clusters), SCCs
   (feedback), shift-register chains, broadcast flops, and wide-fan-in sinks.
   Whether a design decomposes decides whether a solver is even the right
   tool, and it is answerable without running anything.
4. **`bmc.py` — CNF unrolling + SAT.** Every net at every cycle becomes a
   literal; each gate contributes the clauses of its measured truth table;
   flops are the only thing crossing a cycle boundary. Constants are folded
   during the unroll, which is what keeps a 130-cycle unroll of a 636-gate
   design at ~20k variables. The solver back end is `python-sat` (CaDiCaL by
   default), imported lazily so nothing else in `tools/` gains a hard
   dependency on it.

A solver result is a claim about the *encoding*; only a simulation is a claim
about the *netlist*. `solve.py`'s `verify_by_simulation` closes that gap by
replaying the solved per-cycle stimulus through Icarus against the real
netlist (`testbench.py`'s `build_sequence_testbench`), and `run_solve.py`
`--verify` does it as part of one command.

```sh
pip install python-sat          # the solver back end; not needed by anything else

# known-answer self-test first — warm-up only, nothing embargoed:
#   model-vs-Icarus agreement, exhaustive solution enumeration checked against
#   the 15 pairs with A + B == 496, an Icarus confirmation, a flipped-bit
#   negative control and an UNSAT control.
python3 -m tools.sim.selftest_solve
```

`selftest_solve` runs in CI's gate (gated in by issue #118): besides
`iverilog`, the behavioural models and `puzzle/warmup/01_netlist.v` it needs
`python-sat`, which CI installs pinned because the package publishes no
stable release. On a host without it, `scripts/sim-selftests.sh` reports
the module as a visible skip naming the missing prerequisite rather than
running it.

```sh
# structural report + solve + uniqueness + Icarus verification, in one run
python3 -m tools.sim.run_solve --netlist evidence/puzzle-extracted.v \
    --structure --verify --max-solutions 2 --grid-width 11
```

`--max-solutions N` also answers the uniqueness question: each found
assignment of the free inputs is blocked and the instance re-solved, so an
`UNSAT` on the follow-up is a proof that the previous answers are the only
ones at that bound. Exit status is 0 on success, 1 when the instance is UNSAT
at the given bound (a complete answer, with the bound stated, not a failure),
2 on a usage or environment error.

The robustness and negative-control checks quoted in
`evidence/puzzle-solve.md` come from this script:

```sh
python3 - <<'PY'
import sys, itertools; sys.path.insert(0, ".")
from pathlib import Path
from tools.sim.solve import load_design, windowed_scenario, enumerate_solutions, verify_by_simulation
from tools.sim.seqmodel import simulate, initial_state
from tools.sim.testbench import SequenceExpectation

d = load_design(Path("evidence/puzzle-extracted.v"), work_dir=Path(".sim-work/solve"))
m = d.model
sc = windowed_scenario(m, reset_cycles=3, idle_cycles=1, active_cycles=121, tail_cycles=5,
                       free_ports=["I"], enable_port="enable", reset_port="rst_n",
                       goal_output="success")
act = sc.free_cycles("I")

# (a) uniqueness with the one undriven net left free as well
rep = enumerate_solutions(m, sc, free_ports=["I"], max_solutions=1, undriven_value=None)
print("solutions:", len(rep.solutions), "second solve UNSAT:", rep.exhausted)
base = [{"clk": 1, **{p: rep.solutions[0].inputs[t].get(p, 0) for p in m.inputs if p != "clk"}}
        for t in range(sc.cycles)]

# (b) insensitivity to that net's value
for uv in (0, 1):
    print(f"  undriven={uv}: success =", simulate(m, base, undriven_value=uv).outputs[sc.goal_cycle]["success"])

# (c) insensitivity to the unresettable flops' power-up values
idx = [i for i, ff in enumerate(m.ffs) if ff.cell == "dfxtp_2"]
bad = 0
for combo in itertools.product((0, 1), repeat=len(idx)):
    st = list(initial_state(m))
    for i, v in zip(idx, combo):
        st[i] = v
    bad += simulate(m, base, state=tuple(st)).outputs[sc.goal_cycle]["success"] != 1
print(f"  {2 ** len(idx)} power-up combinations, {bad} failed")

# (d) negative control: every single-bit flip must stop asserting success
fails = 0
for k in range(len(act)):
    seq = [dict(r) for r in base]
    seq[act[k]]["I"] ^= 1
    fails += simulate(m, seq).outputs[sc.goal_cycle]["success"] != 0
print(f"  {len(act)} flips tried, {fails} still asserted success")

# (e) the same, through Icarus, on three of them
for k in (0, len(act) // 2, len(act) - 1):
    seq = [dict(r) for r in base]
    seq[act[k]]["I"] ^= 1
    drive = {p: [seq[t][p] for t in range(sc.cycles)] for p in m.inputs if p != "clk"}
    r = verify_by_simulation(d, drive=drive, watch=["success"],
                             expect=[SequenceExpectation(cycle=sc.goal_cycle, signal="success", value=0)],
                             work_dir=Path(".sim-work/neg"))
    print(f"  flip bit {k}: Icarus says success=0 -> {r.ok}")
PY
```

### A latent `tools/vcd` bug this issue's multi-bit replay surfaced

`tools/vcd/reader.py::normalize_value` restores a VCD writer's truncated
vector dumps (writers conventionally drop leading zero bits from a `b...`
value to save space) back to the signal's full declared width. The prior
implementation padded by repeating whichever digit was *leftmost in the
truncated value* — correct when that digit is `0`, `x`, or `z`, but wrong
whenever a truncated value's leftmost remaining digit is `1` (e.g. Icarus
dumping `0x1B` as `b11011` was zero-extended to `11111011` instead of
`00011011`). This went unexercised until this issue's first multi-bit
*output* signal (`O[7:0]`, replayed from the puzzle's extracted netlist) —
every prior `tools/sim` output was a single bit (`S` in the warm-up), which
nothing can truncate. Fixed to zero-extend unless the leading digit is `x`
or `z`, per the VCD spec; covered by `tools/sim/selftest_portmap.py`'s
"correct wiring" check, which failed loudly against the bug before the fix.

## Producing the answer (stage 8)

Stage 7 proves an input sequence drives `success`. Stage 8 asks what the
design says once it has — mechanical, per `spec/puzzle.md`, once stages
4–7 are right, so this is additive to the stage 7 pipeline rather than a
new solving stack:

1. **`tools/sim/run_answer.py`** re-derives the stage-7 solved sequence by
   calling the same `windowed_scenario` / `enumerate_solutions` machinery
   `run_solve.py` uses — not by retyping the literal bit string recorded
   in `evidence/puzzle-solve.md`, so there is exactly one source of truth
   for the answer's input and every run is an independent reproduction,
   not a copy. It then extends the simulated window past the goal cycle
   (`--observe-cycles`, appended after `--solve-tail-cycles`) so the
   output generator has room to keep running, watches the output bit ports
   alongside the goal signal, and decodes what it sees.
2. **`tools/sim/answer.py`** is the decode mechanism: whether output port
   index 0 is a byte's LSB or MSB is not assumed. Both candidate orderings
   are computed from the same sampled bits, and the one producing the
   longer run of printable ASCII is selected and reported — visibly,
   alongside the non-selected alternative, in every run.

```sh
# known-answer self-test first — a synthetic sequential DUT with a known
# message, wired both ways plus a scrambled negative control; nothing
# embargoed:
python3 -m tools.sim.selftest_answer

# replay the stage-7 answer, extend the window, decode the message
python3 -m tools.sim.run_answer --netlist evidence/puzzle-extracted.v \
    --active-cycles 121 --observe-cycles 30
```

If the observation window is too short to have let the message finish,
`run_answer.py` says so explicitly (`WARNING: ... --observe-cycles may be
too short`) rather than silently returning a truncated read — the message
boundary is found by locating the longest run of printable bytes in the
decoded stream and checking that stream has gone quiet (repeats the same
byte) for the last few watched cycles, not by assuming a fixed length.

Exit status: 0 on a decoded message, 1 when the stage-7 re-solve comes back
UNSAT (a contradiction with `evidence/puzzle-solve.md` worth investigating,
not proceeding past), 2 on a usage, verification, or environment failure.

The full run, the self-test output, and the answer itself are recorded in
`evidence/puzzle-answer.md`.

## `klt lvs` on the third-party warm-up layout

`scripts/warmup-klt-lvs.sh` runs `klt extract --abstract-cells` then `klt lvs`
(`gate-level-verilog` reference) on the published warm-up layout. It is separate
from `tools/extract`/`tools/compare`, which test this repo's own extractor, not
`klt`. Result (`evidence/warmup-klt-lvs.md`, klt `0.7.1.dev1743`): against the
signal-only netlist it is a **match** with `power_connectivity: match`; against
the power-rail netlist it is a **mismatch** that traces to the extractor
dropping `VNB` from abstracted cells (klayout-tools#3749), and `klt lvs` could
not select the sky130 PDK without `PDK=sky130A` (klayout-tools#3748). So a
third-party layout compares cleanly through `klt lvs` once its std cells are
abstracted, but the PG-pin Verilog form is not yet usable.

Since 2026-11-20 (#158) the run is also *gated*, not just recorded:
`evidence/warmup-klt-lvs-expected.json` pins the verdicts (`01` `match`; `02`
the tool-side `mismatch` at 243/242, klayout-tools#5632, re-confirmed unchanged
on `klt 0.9.3.dev2572`), and after both references run, `tools/lvs-verdict`
compares the envelopes against the pin — no PDK needed, only JSON — and
`scripts/warmup-klt-lvs.sh` exits nonzero if anything moved, naming the value
and its direction. A pinned mismatch turning into a match is reported as a
stale pin to promote (the upstream fix landing), never as a pass.
`tools/test-lvs-verdict` self-tests the comparator on canned envelopes (the
four cases of #158: as pinned, `01` regressed, `02` count moved, `02` now
`match`) and runs as a named CI step.
