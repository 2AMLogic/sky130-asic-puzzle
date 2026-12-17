"""Cell-level connectivity extraction: a placed-and-routed sky130 GDS stream
-> a gate-level netlist (`verilog_netlist.Netlist`).

Backs `tools/extract` (issue #2). Builds on issue #1's cell inventory
(`gds_layers.classify`) and pin abstracts (`gds_pins.resolve_cell_pin_shapes`)
to do the one thing neither of those does: trace physical connectivity
through the routing stack and turn it into a netlist.

Algorithm (see `tools/README.md` "Conductor stack and via handling" for the
narrative version):

1. **Instances.** Top-cell instances split into standard cells
   (`sky130_fd_sc_hd__*`, further split into logic/sequential/fill by
   `gds_layers.classify`), routing cells (`VIA_*`), and an `other` bucket
   (`INTERNAL_*` bookkeeping cells in `puzzle.gds` -- confirmed empirically to
   carry no shapes on any layer this module reads, so excluding them from the
   netlist loses no connectivity; see `tools/README.md`).
2. **Terminals.** Each standard-cell instance's pin shapes
   (`gds_pins.resolve_cell_pin_shapes`, cell-local) are transformed into
   top-level coordinates by the instance's placement (`db.Instance.trans` --
   sky130 rows place with plain rotation/mirror, never magnification;
   confirmed directly, see `tools/README.md` "Pin-transform correctness").
   A pin's shapes are the `li1` islands its markers sit on plus any pad that
   cell-internal poly contacts to them (`_add_contacted_pads`).
3. **Conductors.** Top-level shapes on `li1`/`met1`-`met5` (67-72, datatype
   20), collected from both what the top cell draws directly and what every
   `VIA_*` instance's cell definition draws (also transformed) -- a `VIA_*`
   cell's shapes include the routing-layer pads on both sides of the via, not
   only the via cut itself (see `tools/README.md`).
4. **Vertical connections.** `mcon`/`via`/`via2`/`via3`/`via4` (67-71,
   datatype 44) drawn shapes, gathered the same way (top cell + `VIA_*`
   instances), bridge conductor layer N to N+1.
5. **Nets.** Union-find over same-layer touching/overlapping conductors (via
   `db.Region.merged()`) plus via-bridged islands across layers.
6. **Naming.** Top-level GDS text labels (`gds_layers.TOP_PORT_LABEL_SOURCES`)
   name nets; everything else gets a generated name, assigned once every
   union is made. `VPWR`/`VGND`/`VPB`/`VNB` pins are never resolved
   geometrically -- see `SUPPLY_PIN_NET` below.

Callers must have already made `klayout.db` importable (`klayout_env.py`)
before importing this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import gds_pins
import verilog_netlist as vn
from gds_layers import TOP_PORT_LABEL_SOURCES, InstanceClass, cell_family, classify
from klayout import db

# The conductor stack this reads, in bottom-to-top order. `datatype 20` is
# KLayout's convention for "drawn" shapes on each of these GDS layer numbers.
CONDUCTOR_LAYERS: tuple[int, ...] = (67, 68, 69, 70, 71, 72)
CONDUCTOR_NAME = {67: "li1", 68: "met1", 69: "met2", 70: "met3", 71: "met4", 72: "met5"}

# Via cut layers (`datatype 44`). Via layer N electrically bridges conductor
# layer N and conductor layer N+1 -- see `tools/README.md` for how this was
# confirmed empirically (every `VIA_*` cell definition draws shapes on
# exactly the layer pair its own via-cut layer number predicts).
VIA_LAYERS: tuple[int, ...] = (67, 68, 69, 70, 71)
VIA_NAME = {67: "mcon", 68: "via", 69: "via2", 70: "via3", 71: "via4"}

# Pin names that collapse directly to one of the two global supply nets by
# NAME, never by geometry. Two independent reasons converge on the same rule:
#   - VPB/VNB (n-well / substrate bias) resolve to shapes on layers 64/122
#     (nwell.pin / pwell.pin) -- outside the li1-met5 stack this module
#     traces entirely. There is no top-level routing model for a well tie to
#     resolve against.
#   - VPWR/VGND *do* have top-level routing (met1 rails, met4/met5 mesh), but
#     ground-truth gate-level netlists (`warmup/01_netlist.v`) never wire
#     power pins at all, and this repo's own simulation harness
#     (`tools/sim/icarus.py`) compiles behavioural models *without*
#     `USE_POWER_PINS`, i.e. expects instances not to name these pins.
# Emitted instances therefore never carry these connections at all (see the
# `pin_name in SUPPLY_PIN_NET` branches in `extract()` below). The geometric
# supply network is still traced -- the same union-find that resolves signal
# nets, run across the same full conductor stack -- purely to catch a real
# short between a signal net and a supply rail (the `root_labels` pass in
# `extract()`), which is exactly the kind of bug a name-only collapse alone
# would hide.
SUPPLY_PIN_NET = {"VPWR": "VPWR", "VPB": "VPWR", "VGND": "VGND", "VNB": "VGND"}
SUPPLY_NET_NAMES = frozenset(SUPPLY_PIN_NET.values())

# The driven (output) pin names are `verilog_netlist.DRIVEN_PINS` -- one shared
# definition (issue #93), because `tools/floating-nets` needs exactly the same
# set and `verilog_netlist` is the module both can import (this one pulls in
# `gds_pins`, which needs `klayout.db` at import time). Used at the port
# direction guess in `extract()` below.

class ExtractionError(RuntimeError):
    """A pin could not be resolved to exactly one net, or the geometric
    connectivity trace found a real defect (a signal net shorted to a supply
    rail, or the two supply rails shorted to each other). Always names the
    instance + pin, or the two conflicting net labels -- never a silent skip.
    """


# ---------------------------------------------------------------------------
# union-find over (layer, island-index) nodes
# ---------------------------------------------------------------------------


class _UnionFind:
    __slots__ = ("parent",)

    def __init__(self) -> None:
        self.parent: dict[tuple[int, int], tuple[int, int]] = {}

    def find(self, x: tuple[int, int]) -> tuple[int, int]:
        self.parent.setdefault(x, x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a: tuple[int, int], b: tuple[int, int]) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if rb < ra:
            ra, rb = rb, ra
        self.parent[rb] = ra


# ---------------------------------------------------------------------------
# per-layer merged islands + spatial lookup
# ---------------------------------------------------------------------------


@dataclass
class _LayerIslands:
    layer: int
    region: db.Region  # merged, disjoint polygons
    polygons: list  # db.Polygon, index = island id
    index_by_polygon: dict[db.Polygon, int] = field(default_factory=dict)

    @classmethod
    def build(cls, layer: int, raw: db.Region) -> _LayerIslands:
        merged = raw.merged()
        polys = list(merged.each())
        return cls(
            layer=layer,
            region=merged,
            polygons=polys,
            index_by_polygon={p: i for i, p in enumerate(polys)},
        )

    def query(self, poly) -> list[int]:
        """Island ids whose merged shape touches/overlaps `poly`."""
        q = db.Region()
        q.insert(poly)
        hits = self.region.interacting(q)
        return [self.index_by_polygon[p] for p in hits.each()]


def _box_contains(outer, inner) -> bool:
    """Whether `inner` (a `Box`/`DBox`) lies entirely within `outer`."""
    return (
        outer.left <= inner.left
        and outer.bottom <= inner.bottom
        and outer.right >= inner.right
        and outer.top >= inner.top
    )


def _tiny_box(pt, half: int = 1):
    """A `half`-dbu square around an integer-dbu point, for containment
    queries against a text label's position (a point has zero area, and
    `Region.interacting` needs a shape)."""
    return db.Polygon(db.Box(pt.x - half, pt.y - half, pt.x + half, pt.y + half))


# ---------------------------------------------------------------------------
# geometry gathering
# ---------------------------------------------------------------------------


def _cell_drawn(layout, cell, layer_num: int, datatype: int) -> db.Region:
    """A cell definition's own drawn (non-text) shapes on `(layer_num,
    datatype)`, unmerged and in cell-local coordinates."""
    raw = db.Region()
    li = layout.layer(layer_num, datatype)
    for shape in cell.each_shape(li):
        if shape.is_text():
            continue
        poly = shape.polygon
        if poly is not None:
            raw.insert(poly)
    return raw


def _expand_pin_shapes(layout, cell, raw_pins: dict[str, list[tuple[int, object]]]):
    """Expand each non-power pin's narrow `.pin`-marker shape(s) to the full
    cell-local conductor island they sit on.

    A `.pin`-purpose shape marks a *legal via landing spot* for a pin, not
    necessarily the pin's entire physical extent inside the cell. A
    high-drive-strength cell (multiple parallel transistor legs, e.g.
    `clkbuf_16`) exposes several separate `.pin` tabs for the same pin, all
    tied together by one much larger underlying `li1` "draw"-purpose shape
    -- and a P&R via-insertion pass is free to land its via anywhere on that
    larger shape, not only inside the narrow marker rectangle (confirmed
    empirically on `warmup/04_final.gds`: an `sky130_fd_sc_hd__clkbuf_16`
    instance's real output via touches none of its six `.pin` markers, but
    does touch the single wide `li1` shape all six markers themselves sit
    on). Using only the marker would misreport a real, connected pin as
    unconnected.

    The expansion then continues through cell-internal poly to the pads that
    contacts tie to those islands (`_add_contacted_pads`).

    Supply pins (`SUPPLY_PIN_NET`) are passed through unchanged -- they are
    never resolved geometrically at all (see that constant's docstring).
    """
    expanded: dict[str, list[tuple[int, object]]] = {}
    local_islands: dict[int, _LayerIslands] = {}

    def _local_islands_for(layer: int) -> _LayerIslands:
        cached = local_islands.get(layer)
        if cached is not None:
            return cached
        cached = _LayerIslands.build(layer, _cell_drawn(layout, cell, layer, 20))
        local_islands[layer] = cached
        return cached

    for pin_name, shapes in raw_pins.items():
        if pin_name in SUPPLY_PIN_NET:
            expanded[pin_name] = shapes
            continue
        out: list[tuple[int, object]] = []
        # A bare marker can share an outline with a routed island on another
        # layer. Keep both landing sites when querying top-level connectivity.
        seen_islands: set[db.Polygon] = set()
        seen_markers: set[db.Polygon] = set()
        for target_layer, poly in shapes:
            islands = _local_islands_for(target_layer)
            hits = islands.query(poly)
            if hits:
                candidates = [islands.polygons[i] for i in hits]
                seen = seen_islands
            else:
                candidates = [poly]
                seen = seen_markers
            for cand in candidates:
                if cand not in seen:
                    seen.add(cand)
                    out.append((target_layer, cand))
        expanded[pin_name] = out
    _add_contacted_pads(layout, cell, expanded, _local_islands_for)
    return expanded


def _add_contacted_pads(
    layout,
    cell,
    expanded: dict[str, list[tuple[int, object]]],
    islands_for,
) -> None:
    """Extend each signal pin in `expanded`, in place, with the `li1` pads that
    cell-internal poly contacts to it.

    A `.pin` marker announces where a router may land a via, but a cell can
    offer one more landing site that neither a marker nor a label announces:
    an `li1` rectangle reached from the labelled pad through a `licon` (66/44)
    onto a `poly` (66/20) conductor and back through another `licon`. Confirmed
    on `puzzle.gds` at `sky130_fd_sc_hd__a31oi_2` (`evidence/klt-extract.md`,
    Run 5): the route from one cell's output to another cell's input lands on
    that pad, so a pin model that stops at the labelled pad reports the pin's
    two loads as a separate, undriven net.

    The extension follows poly from the pin's own `li1` islands, pad to pad,
    but never enters an `li1` island that any pin anchors: one a pin's marker
    sits on, or one reached from a pin's marker through the cell's own via
    cuts. `sky130_fd_sc_hd__conb_1` is why the second half matters. It ties
    `HI` to the `VPWR` rail and `LO` to `VGND` through a poly strap: one
    conductor at the device level and two pins at the cell level, so poly in
    the global conductor pool would report the `HI` and `LO` nets of all six
    `conb_1` instances of `puzzle.gds` as supply rails.

    A pad that poly leads to from two different pins is a short the cell does
    not declare: it is reported as an `ExtractionError`, never assigned.
    """
    li, poly = islands_for(67), islands_for(66)
    through_poly: dict[int, set[int]] = {}
    for cut in _cell_drawn(layout, cell, 66, 44).merged().each():
        pads = set(li.query(cut))
        for p in poly.query(cut):
            through_poly.setdefault(p, set()).update(pads)
    if all(len(pads) < 2 for pads in through_poly.values()):
        return
    linked: dict[int, set[int]] = {}
    for pads in through_poly.values():
        for i in pads:
            linked.setdefault(i, set()).update(pads)

    via_linked: dict[tuple[int, int], set[tuple[int, int]]] = {}
    for via_layer in VIA_LAYERS:
        cuts = _cell_drawn(layout, cell, via_layer, 44).merged()
        if cuts.is_empty():
            continue
        below, above = islands_for(via_layer), islands_for(via_layer + 1)
        for cut in cuts.each():
            lo, hi = below.query(cut), above.query(cut)
            for i in lo:
                via_linked.setdefault((via_layer, i), set()).update((via_layer + 1, j) for j in hi)
            for j in hi:
                via_linked.setdefault((via_layer + 1, j), set()).update((via_layer, i) for i in lo)

    pin_li_islands: dict[str, set[int]] = {}
    for pin_name, shapes in expanded.items():
        reached = {
            (layer, i)
            for layer, shape in shapes
            if layer in CONDUCTOR_LAYERS
            for i in islands_for(layer).query(shape)
        }
        stack = list(reached)
        while stack:
            for neighbour in via_linked.get(stack.pop(), ()):
                if neighbour not in reached:
                    reached.add(neighbour)
                    stack.append(neighbour)
        pin_li_islands[pin_name] = {i for layer, i in reached if layer == 67}

    anchored = {i for pads in pin_li_islands.values() for i in pads}
    claimed: dict[int, str] = {}
    for pin_name, shapes in expanded.items():
        if pin_name in SUPPLY_PIN_NET:
            continue
        frontier = list(pin_li_islands[pin_name])
        seen = set(frontier)
        while frontier:
            for pad in linked.get(frontier.pop(), set()) - seen - anchored:
                other = claimed.setdefault(pad, pin_name)
                if other != pin_name:
                    raise ExtractionError(
                        f"{cell.name}: poly contacts one pad to pins {other!r} and {pin_name!r} "
                        "-- the cell declares them apart"
                    )
                seen.add(pad)
                shapes.append((67, li.polygons[pad]))
                frontier.append(pad)


def _gather_regions(
    layout, top
) -> tuple[dict[int, db.Region], dict[int, db.Region], dict[str, list]]:
    """Raw (unmerged) conductor + via regions in top-level coordinates, plus
    the top cell's placements bucketed by `InstanceClass`.

    Sources: the top cell's own drawn shapes, plus **every** placed
    instance's own drawn shapes (`VIA_*` routing cells and standard cells
    alike), transformed by its placement.

    Standard cells are treated as black boxes for *naming* (only their
    declared pins, `gds_pins`/`_expand_pin_shapes`, ever become net
    connections) but their `li1` geometry still has to participate in the
    top-level conductor pool, not just `VIA_*` cells' -- confirmed
    empirically on `warmup/04_final.gds`: `sky130_fd_sc_hd__dfrtp_2`'s
    `RESET_B` pin (fanning out to all 16 flops, matching
    `warmup/01_netlist.v`'s `.RESET_B(rst_n)` on every instance) has no
    `VIA_*` cell landing anywhere near its own pin shape at all -- the
    reset signal is distributed via **direct `li1` abutment between
    adjacent standard-cell instances**, only reaching an actual via well
    away from any single flop's own footprint. Restricting `li1` (or any
    other conductor layer) to `VIA_*`-instance-contributed shapes would
    silently misreport that pin (and 20 others in the same design) as
    unconnected. See `tools/README.md` "Conductor stack and via handling".

    The same walk buckets every placement by `classify`, once each and in
    `each_inst()` order, for `extract`'s statistics and pin resolution --
    the traversal and the classification live here together. An `OTHER`
    placement is bucketed but contributes no shapes.
    """
    conductor_raw = {L: db.Region() for L in CONDUCTOR_LAYERS}
    via_raw = {L: db.Region() for L in VIA_LAYERS}
    by_class: dict[str, list] = {c: [] for c in InstanceClass.ALL}

    layer_targets = [(layout.layer(L, 20), conductor_raw[L]) for L in CONDUCTOR_LAYERS]
    layer_targets += [(layout.layer(L, 44), via_raw[L]) for L in VIA_LAYERS]

    def _insert_all(cell, trans) -> None:
        for li, dest in layer_targets:
            for shape in cell.each_shape(li):
                if shape.is_text():
                    continue
                poly = shape.polygon
                if poly is None:
                    continue
                dest.insert(poly if trans is None else poly.transformed(trans))

    _insert_all(top, None)

    for inst in top.each_inst():
        cls = classify(inst.cell.name)
        by_class[cls].append(inst)
        if cls == InstanceClass.OTHER:
            # Confirmed empirically to carry no shapes on any layer this
            # module reads (`tools/README.md`) -- nothing to contribute.
            continue
        _insert_all(inst.cell, inst.trans)

    return conductor_raw, via_raw, by_class


# ---------------------------------------------------------------------------
# extraction result
# ---------------------------------------------------------------------------


@dataclass
class ExtractionStats:
    source: str
    top_cell: str
    instances_total: int = 0
    instances_by_class: dict[str, int] = field(default_factory=dict)
    instances_excluded_other: tuple[str, ...] = ()
    emitted_instances: int = 0
    fill_instances: int = 0
    flip_flops: int = 0
    flip_flops_by_family: dict[str, int] = field(default_factory=dict)
    nets_total: int = 0
    named_ports: int = 0
    via_bridge_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    supply_pin_connections: dict[str, int] = field(default_factory=dict)
    supply_islands: dict[str, int] = field(default_factory=dict)

    def render(self) -> str:
        lines = [
            f"extraction: {self.source}  (top cell {self.top_cell!r})",
            f"  instances (top cell, all classes): {self.instances_total}",
        ]
        for cls in ("logic", "sequential", "fill", "via", "other"):
            if cls in self.instances_by_class:
                lines.append(f"    {cls}: {self.instances_by_class[cls]}")
        if self.instances_excluded_other:
            lines.append(
                f"    excluded 'other' cell names: {', '.join(self.instances_excluded_other)}"
            )
        lines.append(f"  emitted signal instances: {self.emitted_instances}")
        lines.append(f"  emitted fill instances: {self.fill_instances}")
        lines.append(f"  flip-flops: {self.flip_flops} {dict(sorted(self.flip_flops_by_family.items()))}")
        lines.append(f"  nets: {self.nets_total}  named ports: {self.named_ports}")
        lines.append("  via bridging (drawn + VIA_* cell shapes, merged per via layer):")
        for name, counts in self.via_bridge_counts.items():
            lines.append(f"    {name}: bridged={counts['bridged']} unmatched={counts['unmatched']}")
        lines.append(
            "  supply pin connections (name-collapsed, not geometrically resolved): "
            + ", ".join(f"{k}={v}" for k, v in sorted(self.supply_pin_connections.items()))
        )
        lines.append(
            "  supply rail islands found by the geometric trace (sanity check only): "
            + ", ".join(f"{k}={v}" for k, v in sorted(self.supply_islands.items()))
        )
        return "\n".join(lines) + "\n"


@dataclass
class ExtractionResult:
    netlist: vn.Netlist
    stats: ExtractionStats


# ---------------------------------------------------------------------------
# main entry point
# ---------------------------------------------------------------------------


def extract(layout, source: str, top_name: str | None = None) -> ExtractionResult:
    """Extract a gate-level netlist from an already-`.read()` `db.Layout`.

    Raises `ExtractionError` (naming the instance/pin, or the conflicting net
    labels) on the first unresolved pin or spurious short found -- never
    emits a partial/best-effort netlist.
    """
    top = layout.cell(layout.cell_by_name(top_name)) if top_name else layout.top_cell()

    # -- 1/3/4. classify instances and gather conductor + via geometry ---------
    conductor_raw, via_raw, by_class = _gather_regions(layout, top)

    stats = ExtractionStats(
        source=source,
        top_cell=top.name,
        instances_total=sum(len(v) for v in by_class.values()),
        instances_by_class={c: len(v) for c, v in by_class.items() if v},
        instances_excluded_other=tuple(sorted({i.cell.name for i in by_class[InstanceClass.OTHER]})),
    )

    # -- 3/4. build islands, bridge via layers ---------------------------------
    islands = {L: _LayerIslands.build(L, conductor_raw[L]) for L in CONDUCTOR_LAYERS}

    uf = _UnionFind()

    for L in VIA_LAYERS:
        below, above = islands[L], islands[L + 1]
        merged_via = via_raw[L].merged()
        bridged = 0
        unmatched = 0
        for via_poly in merged_via.each():
            below_hits = below.query(via_poly)
            above_hits = above.query(via_poly)
            if not below_hits or not above_hits:
                unmatched += 1
                continue
            keys = [(L, i) for i in below_hits] + [(L + 1, j) for j in above_hits]
            first = keys[0]
            for k in keys[1:]:
                uf.union(first, k)
            bridged += 1
        stats.via_bridge_counts[VIA_NAME[L]] = {"bridged": bridged, "unmatched": unmatched}

    # -- collect top-level GDS text labels ----------------------------------
    # The (layer, datatype) pairs that carry a top-level net's name as GDS text
    # (`gds_layers.TOP_PORT_LABEL_SOURCES`): met3 for signal port names, met4 and
    # met5 for supply rail names -- both of the latter carry *both* "VPWR" and
    # "VGND" text (the rail mesh is routed on both layers), so which of the two
    # a label counts as is decided by the string itself, not by which of these
    # layers it sits on.
    label_sites: list[tuple[tuple[int, int], str]] = []
    port_order: list[str] = []
    seen_ports: set[str] = set()
    for layer_num, datatype in TOP_PORT_LABEL_SOURCES:
        li = layout.layer(layer_num, datatype)
        layer_islands = islands[layer_num]
        for shape in top.each_shape(li):
            if not shape.is_text():
                continue
            name = shape.text.string
            if layer_num == 70 and name not in seen_ports:
                # only the signal label layer (met3, 70/5) defines module ports
                seen_ports.add(name)
                port_order.append(name)
            hits = layer_islands.query(_tiny_box(shape.text_pos))
            if not hits:
                raise ExtractionError(
                    f"top-level label {name!r} on layer {layer_num}/{datatype} lands on no "
                    f"conductor shape at all -- cannot name a net for it"
                )
            roots = {uf.find((layer_num, i)) for i in hits}
            # A label always names one physical net; if the point somehow
            # straddled two disjoint islands, they are electrically the same
            # thing at that point, so union them rather than erroring.
            root_list = sorted(roots)
            for other in root_list[1:]:
                uf.union(root_list[0], other)
            label_sites.append((root_list[0], name))

    # -- resolve every standard-cell instance's pins ------------------------
    pin_shape_cache: dict[str, dict[str, list[tuple[int, object]]]] = {}

    def _pins_for(cell_name: str) -> dict[str, list[tuple[int, object]]]:
        cached = pin_shape_cache.get(cell_name)
        if cached is None:
            cell = layout.cell(layout.cell_by_name(cell_name))
            raw_pins = gds_pins.resolve_cell_pin_shapes(layout, cell)
            cached = _expand_pin_shapes(layout, cell, raw_pins)
            pin_shape_cache[cell_name] = cached
        return cached

    instances: list[vn.Instance] = []
    signal_roots: list[tuple[vn.Instance, dict[str, tuple[int, int]]]] = []
    supply_pin_connections: dict[str, int] = {"VPWR": 0, "VGND": 0}
    driven_ports: set[str] = set()
    ff_by_family: dict[str, int] = {}

    def _instance_name(cell_name: str, inst) -> str:
        base = vn.base_cell(cell_name)
        # The instance's own transformed bounding box, not `trans.disp`
        # (the raw placement pivot): a rotated (e.g. `r180`) and an
        # unrotated (`r0`) instance can legitimately share the same pivot
        # point while occupying disjoint footprints in adjacent standard-
        # cell rows -- confirmed on `warmup/04_final.gds`, two distinct
        # `sky130_fd_sc_hd__and2_2` instances at `disp` (69920, 38080).
        # The transformed bbox's lower-left corner is unique per instance
        # (no two placed instances may legally overlap) and deterministic.
        b = inst.bbox()
        return f"{base}_{b.left}_{b.bottom}"

    for cls in (InstanceClass.LOGIC, InstanceClass.SEQUENTIAL):
        for inst in by_class[cls]:
            cell_name = inst.cell.name
            t = inst.trans
            pins = _pins_for(cell_name)
            bbox = inst.cell.dbbox().transformed(inst.dcplx_trans)
            padded_bbox = bbox.enlarged(0.01, 0.01)
            name = _instance_name(cell_name, inst)
            roots_by_pin: dict[str, tuple[int, int]] = {}
            for pin_name, shapes in pins.items():
                if pin_name in SUPPLY_PIN_NET:
                    net = SUPPLY_PIN_NET[pin_name]
                    supply_pin_connections[net] += 1
                    continue  # never emitted -- see SUPPLY_PIN_NET's docstring
                pin_roots: set[tuple[int, int]] = set()
                for target_layer, poly in shapes:
                    top_poly = poly.transformed(t)
                    # Pin-transform correctness assertion (issue #2's
                    # highest-risk step): a correctly transformed pin must
                    # lie inside its own instance's bounding box.
                    pin_bbox = top_poly.bbox().to_dtype(layout.dbu)
                    if not _box_contains(padded_bbox, pin_bbox):
                        raise ExtractionError(
                            f"{name}.{pin_name}: transformed pin polygon "
                            f"{pin_bbox} falls outside instance bounding box "
                            f"{bbox} -- likely a placement transform bug"
                        )
                    hits = islands[target_layer].query(top_poly)
                    for i in hits:
                        pin_roots.add(uf.find((target_layer, i)))
                if not pin_roots:
                    raise ExtractionError(
                        f"unconnected pin: instance {name!r} ({cell_name}) pin "
                        f"{pin_name!r} touches no conductor shape on layer "
                        f"{CONDUCTOR_NAME.get(shapes[0][0], shapes[0][0])}"
                    )
                root_list = sorted(pin_roots)
                for other in root_list[1:]:
                    uf.union(root_list[0], other)
                roots_by_pin[pin_name] = root_list[0]
            instance = vn.Instance(name=name, cell=cell_name, connections={})
            instances.append(instance)
            signal_roots.append((instance, roots_by_pin))
            if cls == InstanceClass.SEQUENTIAL:
                fam = cell_family(cell_name)
                ff_by_family[fam] = ff_by_family.get(fam, 0) + 1

    for inst in by_class[InstanceClass.FILL]:
        cell_name = inst.cell.name
        pins = _pins_for(cell_name)
        name = _instance_name(cell_name, inst)
        for pin_name in pins:
            if pin_name in SUPPLY_PIN_NET:
                supply_pin_connections[SUPPLY_PIN_NET[pin_name]] += 1
            # Fill cells carry no signal pins at all (issue #2's algorithm,
            # step 1); anything else would be a real, reportable surprise,
            # but none of sky130_fd_sc_hd's fill families expose one.
        instances.append(vn.Instance(name=name, cell=cell_name, connections={}))

    # -- name the signal nets ------------------------------------------------
    # A pad or a label can join formerly separate islands. Group every label
    # by its final representative before detecting shorts or choosing names.
    root_labels: dict[tuple[int, int], set[str]] = {}
    for site, name in label_sites:
        root_labels.setdefault(uf.find(site), set()).add(name)

    root_name: dict[tuple[int, int], str] = {}
    supply_island_counts = {"VPWR": 0, "VGND": 0}
    for root, names in root_labels.items():
        supply_names = names & SUPPLY_NET_NAMES
        signal_names = names - SUPPLY_NET_NAMES
        if len(supply_names) > 1:
            raise ExtractionError(
                f"spurious supply short: net carries both {sorted(supply_names)} labels "
                f"on the same physically connected island -- VPWR and VGND are shorted "
                f"together somewhere in this layout"
            )
        if supply_names and signal_names:
            raise ExtractionError(
                "spurious supply short: signal port(s) "
                f"{sorted(signal_names)} and supply rail {sorted(supply_names)} resolve to "
                "the same physically connected net"
            )
        if len(signal_names) > 1:
            raise ExtractionError(
                f"top-level ports {sorted(signal_names)} resolve to the same physically "
                "connected net -- two distinct ports appear to be shorted together"
            )
        if supply_names:
            (name,) = supply_names
            root_name[root] = name
            supply_island_counts[name] += 1
        else:
            (name,) = signal_names
            root_name[root] = name
    stats.supply_islands = supply_island_counts

    # After the last union, not as each pin resolves: a pin whose pads land on
    # two nets (`_add_contacted_pads`) joins them, and a name given to either
    # before that would leave one net under two names. A root a top-level
    # label already named keeps that name; the rest are numbered in the order
    # the pins first reached them.
    unlabeled = 0
    for instance, roots_by_pin in signal_roots:
        for pin_name, root in roots_by_pin.items():
            root = uf.find(root)
            net = root_name.get(root)
            if net is None:
                unlabeled += 1
                net = f"net_{unlabeled:05d}"
                root_name[root] = net
            instance.connections[pin_name] = net
            if net in seen_ports and pin_name in vn.DRIVEN_PINS:
                driven_ports.add(net)

    stats.emitted_instances = len(by_class[InstanceClass.LOGIC]) + len(by_class[InstanceClass.SEQUENTIAL])
    stats.fill_instances = len(by_class[InstanceClass.FILL])
    stats.flip_flops = sum(ff_by_family.values())
    stats.flip_flops_by_family = ff_by_family
    stats.supply_pin_connections = supply_pin_connections

    # -- ports + direction ---------------------------------------------------

    # Guess each port's direction from the pin names on its net: driven by a
    # cell output -> `output`, otherwise `input`. `tools/compare` does not use
    # direction at all (net *names* are what it matches), so a wrong guess
    # here cannot cause a false equivalence failure.
    ports: list[vn.Port] = []
    for nm in port_order:
        direction = "output" if nm in driven_ports else "input"
        ports.append(vn.Port(name=nm, direction=direction))
    stats.named_ports = len(ports)

    net_set: set[str] = set(seen_ports)
    for inst in instances:
        net_set.update(inst.connections.values())
    stats.nets_total = len(net_set)

    netlist = vn.Netlist(top=top.name, ports=ports, nets=sorted(net_set), instances=instances, source=source)
    return ExtractionResult(netlist=netlist, stats=stats)
