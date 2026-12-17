"""Self-test `analyze()` in `tools/sim/structure.py`.

The structural report walked the combinational fan-in cone of every
flip-flop's D pin and every output, and each `_cone()` call rebuilt the
same two lookups before it walked: a net -> gate index over every gate
output, and the primary-input set.  The model does not change during an
analysis, so all of those were identical (issue #299).

One index now serves every cone.  It is built in the depth walk, which
already visits each gate output in model order, and the traversal takes it
and the input set as parameters.  Sharing them must not move what a report
*is*, so both halves are pinned against `analyze()` as it was before #299,
kept verbatim below as `_reference_report()`:

  1. [fixture] three in-memory models — two shift registers with hold
     stages, a cluster with feedback, and a counter broadcast to a shift
     chain — build to the expected `StructureReport`, field for field,
     and so does the reference on each of them.
  2. [corpus] 1,000 seeded models have gates in topological order and
     give the reference's report. The corpus is counted to reach each
     kind of cone and state graph the report distinguishes.
  3. [scan] the fixtures and models with two to twenty-four fan-in roots —
     a flip-flop D pin or an output each — pass over the gate list once,
     whatever the number of roots, and a model with no root or no gate
     still makes its one depth pass.
  4. [control] the reference on the same models is counted at one pass per
     fan-in root plus the depth pass, so check 3 is not passing for a
     counter that is blind to the per-cone rebuild.

`analyze()` reads connectivity only, so every gate carries a truth table
of the right pin count and arbitrary rows.  Needs no PDK, no iverilog, no
python-sat and no fetched upstream file: every model is built in memory.

Run it with:

    python3 -m tools.sim.selftest_structure
"""

from __future__ import annotations

import dataclasses
import random
import sys
import unittest
from collections import Counter

from tools.sim import structure
from tools.sim.celltable import CellTable
from tools.sim.seqmodel import FlipFlop, Gate, SeqModel
from tools.sim.structure import StructureReport

CORPUS_SEEDS = 1000
CONSTANTS = ("1'b0", "1'b1")
CELL_KINDS = (
    ("inv", 1, 1),
    ("buf", 1, 1),
    ("and2", 2, 1),
    ("or2", 2, 1),
    ("xor2", 2, 1),
    ("nand2", 2, 1),
    ("nand3", 3, 1),
    ("or3", 3, 1),
    ("mux2", 3, 1),
    ("nor4", 4, 1),
    ("split", 2, 2),
)
FLOP_CELLS = ("dfrtp_2", "dfstp_2", "dfxtp_2")


def _table(cell: str, n_inputs: int, n_outputs: int) -> CellTable:
    return CellTable(
        cell=cell,
        inputs=tuple(f"A{k}" for k in range(n_inputs)),
        outputs=tuple(f"Y{k}" for k in range(n_outputs)),
        rows=tuple("0" * n_outputs for _ in range(2**n_inputs)),
    )


TABLES = {cell: _table(cell, n_inputs, n_outputs) for cell, n_inputs, n_outputs in CELL_KINDS}


def _model(
    top: str,
    inputs: list[str],
    outputs: list[str],
    ffs: list[FlipFlop],
    gates: list[Gate],
    undriven: tuple[str, ...] = (),
) -> SeqModel:
    return SeqModel(
        top=top,
        inputs=inputs,
        outputs=outputs,
        ffs=ffs,
        gates=gates,
        clock_net="clk",
        const_nets={"1'b0": 0, "1'b1": 1},
        undriven_nets=list(undriven),
    )


def _g(inst: str, cell: str, in_nets: tuple[str, ...], out_nets: tuple[str | None, ...]) -> Gate:
    return Gate(inst, TABLES[cell], in_nets, out_nets)


def _q(flop: str) -> str:
    return f"{flop}_q"


def _flop(name: str, d_net: str, cell: str = "dfrtp_2") -> FlipFlop:
    """A flop on `clk`; `dfrtp_2` resets through `rst_n`, `dfstp_2` sets through `set_n`."""
    async_pin = {"dfrtp_2": "RESET_B", "dfstp_2": "SET_B"}.get(cell)
    return FlipFlop(
        name=name,
        cell=cell,
        d_net=d_net,
        q_net=_q(name),
        clk_net="clk",
        async_pin=async_pin,
        async_net={"RESET_B": "rst_n", "SET_B": "set_n"}.get(async_pin),
        async_value=1 if async_pin == "SET_B" else 0,
    )


def _shift_register(tag: str, load: str) -> tuple[list[FlipFlop], list[Gate]]:
    """Three stages `s{tag}0 -> s{tag}1 -> s{tag}2`; the head loads `load` through a hold mux."""
    flops = [_flop(f"s{tag}{k}", f"s{tag}{k}_d") for k in range(3)]
    gates = [
        _g(f"u_xor_{tag}", "xor2", (_q(flops[0].name), load), (f"n_{tag}",)),
        _g(f"u_mux_{tag}0", "mux2", (_q(flops[0].name), f"n_{tag}", "en"), (flops[0].d_net,)),
        _g(f"u_mux_{tag}1", "mux2", (_q(flops[1].name), _q(flops[0].name), "en"), (flops[1].d_net,)),
        _g(f"u_mux_{tag}2", "mux2", (_q(flops[2].name), _q(flops[1].name), "en"), (flops[2].d_net,)),
    ]
    return flops, gates


_A_FLOPS, _A_GATES = _shift_register("a", "A")
_B_FLOPS, _B_GATES = _shift_register("b", "B")

TWO_SHIFT_REGISTERS = _model(
    "two_shift_registers",
    ["clk", "A", "B", "en"],
    ["S"],
    [*_A_FLOPS, _flop("ca", "ca_d"), *_B_FLOPS, _flop("cb", "cb_d")],
    [
        *_A_GATES,
        _g("u_ca", "nand3", (_q("sa0"), _q("sa1"), _q("sa2")), ("ca_d",)),
        *_B_GATES,
        _g("u_cb", "nand3", (_q("sb0"), _q("sb1"), _q("sb2")), ("cb_d",)),
        _g("u_out", "or2", (_q("ca"), _q("cb")), ("S",)),
    ],
)

EXPECTED_TWO_SHIFT_REGISTERS = StructureReport(
    ff_cells=Counter({"dfrtp_2": 8}),
    n_ffs=8,
    n_gates=11,
    clock_net="clk",
    async_nets={"RESET_B": ["rst_n"]},
    undriven_nets=[],
    max_comb_depth=2,
    preds={
        "sa0": {"sa0"},
        "sa1": {"sa1", "sa0"},
        "sa2": {"sa2", "sa1"},
        "ca": {"sa0", "sa1", "sa2"},
        "sb0": {"sb0"},
        "sb1": {"sb1", "sb0"},
        "sb2": {"sb2", "sb1"},
        "cb": {"sb0", "sb1", "sb2"},
    },
    succs={
        "sa0": {"sa0", "sa1", "ca"},
        "sa1": {"sa1", "sa2", "ca"},
        "sa2": {"sa2", "ca"},
        "ca": set(),
        "sb0": {"sb0", "sb1", "cb"},
        "sb1": {"sb1", "sb2", "cb"},
        "sb2": {"sb2", "cb"},
        "cb": set(),
    },
    input_driven={
        "sa0": {"A", "en"},
        "sa1": {"en"},
        "sa2": {"en"},
        "ca": set(),
        "sb0": {"B", "en"},
        "sb1": {"en"},
        "sb2": {"en"},
        "cb": set(),
    },
    weak_components=[["sa0", "sa1", "sa2", "ca"], ["sb0", "sb1", "sb2", "cb"]],
    sccs=[["ca"], ["sa2"], ["sa1"], ["sa0"], ["cb"], ["sb2"], ["sb1"], ["sb0"]],
    chains=[["sa0", "sa1", "sa2"], ["sb0", "sb1", "sb2"]],
    sinks=[
        ("ca", 3),
        ("cb", 3),
        ("sa1", 2),
        ("sa2", 2),
        ("sb1", 2),
        ("sb2", 2),
        ("sa0", 1),
        ("sb0", 1),
    ],
    broadcast=[],
    output_cones={"S": {"ca", "cb"}},
)

FEEDBACK_CLUSTER = _model(
    "feedback_cluster",
    ["clk", "rst_n", "A", "B", "C"],
    ["r", _q("fa"), "z"],
    [
        _flop("fa", "fa_d"),
        _flop("fb", "fb_d"),
        _flop("fc", "fc_d"),
        _flop("fd", "fd_d"),
        _flop("fe", "n_a"),
        _flop("fg", _q("fa")),
    ],
    [
        _g("u_a", "buf", ("A",), ("n_a",)),
        _g("u_p", "and2", ("n_a", "B"), ("p",)),
        _g("u_q", "or2", ("n_a", "C"), ("q",)),
        _g("u_r", "xor2", ("p", "q"), ("r",)),
        _g("u_float", "buf", ("net_floating",), ("n_float",)),
        _g("u_s", "nand2", (_q("fc"), "n_float"), ("s",)),
        _g("u_fa", "and2", ("r", "s"), ("fa_d",)),
        _g("u_fb", "and2", (_q("fa"), _q("fb")), ("fb_d",)),
        _g("u_fc", "or2", (_q("fb"), "1'b1"), ("fc_d",)),
        _g("u_fd", "or3", (_q("fb"), _q("fc"), _q("fe")), ("fd_d",)),
        _g("u_z", "and2", (_q("fb"), _q("fc")), ("z",)),
    ],
    ("net_floating",),
)

EXPECTED_FEEDBACK_CLUSTER = StructureReport(
    ff_cells=Counter({"dfrtp_2": 6}),
    n_ffs=6,
    n_gates=11,
    clock_net="clk",
    async_nets={"RESET_B": ["rst_n"]},
    undriven_nets=["net_floating"],
    max_comb_depth=4,
    preds={
        "fa": {"fc"},
        "fb": {"fa", "fb"},
        "fc": {"fb"},
        "fd": {"fb", "fc", "fe"},
        "fe": set(),
        "fg": {"fa"},
    },
    succs={
        "fa": {"fb", "fg"},
        "fb": {"fb", "fc", "fd"},
        "fc": {"fa", "fd"},
        "fd": set(),
        "fe": {"fd"},
        "fg": set(),
    },
    input_driven={
        "fa": {"A", "B", "C"},
        "fb": set(),
        "fc": set(),
        "fd": set(),
        "fe": {"A"},
        "fg": set(),
    },
    weak_components=[["fa", "fb", "fc", "fd", "fe", "fg"]],
    sccs=[["fa", "fb", "fc"], ["fd"], ["fg"], ["fe"]],
    chains=[],
    sinks=[("fd", 3), ("fb", 2), ("fa", 1), ("fc", 1), ("fg", 1), ("fe", 0)],
    broadcast=[],
    output_cones={"r": set(), "fa_q": {"fa"}, "z": {"fb", "fc"}},
)

BROADCAST_COUNTER = _model(
    "broadcast_counter",
    ["clk", "en"],
    ["done"],
    [
        _flop("c0", "c0_d", "dfxtp_2"),
        _flop("c1", "c1_d", "dfxtp_2"),
        _flop("d0", "d0_d", "dfstp_2"),
        _flop("d1", "d1_d", "dfstp_2"),
        _flop("d2", "d2_d", "dfstp_2"),
    ],
    [
        _g("u_c0", "inv", (_q("c0"),), ("c0_d",)),
        _g("u_c1", "xor2", (_q("c0"), _q("c1")), ("c1_d",)),
        _g("u_m0", "mux2", (_q("d0"), "1'b1", "en"), ("m0",)),
        _g("u_d0", "and2", ("m0", _q("c0")), ("d0_d",)),
        _g("u_m1", "mux2", (_q("d1"), _q("d0"), "en"), ("m1",)),
        _g("u_d1", "and2", ("m1", _q("c0")), ("d1_d",)),
        _g("u_m2", "mux2", (_q("d2"), _q("d1"), "en"), ("m2",)),
        _g("u_d2", "and2", ("m2", _q("c0")), ("d2_d",)),
        _g("u_done", "and2", (_q("d0"), _q("d2")), ("done",)),
    ],
)

EXPECTED_BROADCAST_COUNTER = StructureReport(
    ff_cells=Counter({"dfstp_2": 3, "dfxtp_2": 2}),
    n_ffs=5,
    n_gates=9,
    clock_net="clk",
    async_nets={"SET_B": ["set_n"]},
    undriven_nets=[],
    max_comb_depth=2,
    preds={
        "c0": {"c0"},
        "c1": {"c0", "c1"},
        "d0": {"c0", "d0"},
        "d1": {"c0", "d0", "d1"},
        "d2": {"c0", "d1", "d2"},
    },
    succs={
        "c0": {"c0", "c1", "d0", "d1", "d2"},
        "c1": {"c1"},
        "d0": {"d0", "d1"},
        "d1": {"d1", "d2"},
        "d2": {"d2"},
    },
    input_driven={"c0": set(), "c1": set(), "d0": {"en"}, "d1": {"en"}, "d2": {"en"}},
    weak_components=[["c0", "c1", "d0", "d1", "d2"]],
    sccs=[["c1"], ["d2"], ["d1"], ["d0"], ["c0"]],
    chains=[["d0", "d1", "d2"]],
    sinks=[("d1", 3), ("d2", 3), ("c1", 2), ("d0", 2), ("c0", 1)],
    broadcast=["c0"],
    output_cones={"done": {"d0", "d2"}},
)

FIXTURES = (
    ("two shift registers feed one output", TWO_SHIFT_REGISTERS, EXPECTED_TWO_SHIFT_REGISTERS),
    ("a feedback cluster with a constant and an undriven net", FEEDBACK_CLUSTER, EXPECTED_FEEDBACK_CLUSTER),
    ("a counter broadcast to a shift chain", BROADCAST_COUNTER, EXPECTED_BROADCAST_COUNTER),
)


def _fan_in_roots(n: int) -> SeqModel:
    """`n` flip-flops and `n` outputs, each on its own gate off one shared buffer."""
    gates = [_g("u_common", "buf", ("A",), ("n_common",))]
    for k in range(n):
        gates.append(_g(f"u_d{k}", "and2", ("n_common", f"I{k}"), (f"d{k}",)))
        gates.append(_g(f"u_o{k}", "or2", (_q(f"f{k}"), "n_common"), (f"O{k}",)))
    return _model(
        "fan_in_roots",
        ["clk", "A", *[f"I{k}" for k in range(n)]],
        [f"O{k}" for k in range(n)],
        [_flop(f"f{k}", f"d{k}") for k in range(n)],
        gates,
    )


ROOTED = tuple((f"{n} flip-flops and {n} outputs", _fan_in_roots(n)) for n in (1, 2, 5, 12))
ROOTLESS = (
    ("gates but no flip-flop or output", _model("no_root", ["clk", "A"], [], [], [
        _g("u_y", "inv", ("A",), ("y",)),
    ])),
    ("no gate at all", _model("no_gate", ["clk", "A"], [], [], [])),
)


def _seeded_model(seed: int) -> SeqModel:
    """A random model with the shape `build_model()` gives.

    Gates come in topological order and every net has one driver.  A gate
    input is any primary input, flop output, constant, undriven net or
    earlier gate output — half the time one of the three most recent, so
    cones grow deep; a D pin or an output is any of those nets; a `split`
    gate's second output is left unconnected half of the time.
    """
    rng = random.Random(seed)
    inputs = ["clk", *[f"i{k}" for k in range(rng.randrange(1, 6))]]
    undriven = tuple(f"u{k}" for k in range(rng.randrange(3)))
    n_ffs = rng.randrange(9)
    nets: list[str] = [*inputs[1:], *(_q(f"f{k}") for k in range(n_ffs)), *CONSTANTS, *undriven]
    gates: list[Gate] = []
    for k in range(rng.randrange(26)):
        cell, n_inputs, n_outputs = rng.choice(CELL_KINDS)
        out_nets: list[str | None] = []
        for j in range(n_outputs):
            if j == 1 and rng.random() < 0.5:
                out_nets.append(None)
            else:
                out_nets.append(f"n{k}_{j}")
        in_nets = tuple(
            rng.choice(nets[-3:] if rng.random() < 0.5 else nets) for _ in range(n_inputs)
        )
        gates.append(Gate(f"g{k}", TABLES[cell], in_nets, tuple(out_nets)))
        nets.extend(net for net in out_nets if net is not None)
    ffs = [_flop(f"f{k}", rng.choice(nets), rng.choice(FLOP_CELLS)) for k in range(n_ffs)]
    outputs = [rng.choice(nets) for _ in range(rng.randrange(1, 6))]
    return _model(f"seed_{seed}", inputs, outputs, ffs, gates, undriven)


def _kinds(model: SeqModel, report: StructureReport) -> set[str]:
    """Name each kind of cone and state graph a model and its report contain."""
    gate_inputs = {net for gate in model.gates for net in gate.in_nets}
    cones = [
        *(report.preds[n] | report.input_driven[n] for n in report.preds),
        *report.output_cones.values(),
    ]
    kinds: set[str] = set()
    if not model.ffs:
        kinds.add("no flip-flop")
    if not model.gates:
        kinds.add("no gate")
    if gate_inputs.intersection(CONSTANTS):
        kinds.add("constant read")
    if gate_inputs.intersection(model.undriven_nets):
        kinds.add("undriven net read")
    if any(out is None for gate in model.gates for out in gate.out_nets):
        kinds.add("unconnected output pin")
    if len(report.async_nets) == 2:
        kinds.add("reset and set")
    if any(len(scc) >= 2 for scc in report.sccs):
        kinds.add("feedback group")
    if report.broadcast:
        kinds.add("broadcast flop")
    if report.chains:
        kinds.add("shift chain")
    if report.decomposes:
        kinds.add("independent clusters")
    if any(a < b for earlier, a in enumerate(cones) for b in cones[earlier + 1:]):
        kinds.add("cone inside a later cone")
    if report.max_comb_depth >= 8:
        kinds.add("deep logic")
    return kinds


class CountingGates(list):
    """A gate list that counts every full iteration over itself."""

    def __init__(self, items):
        super().__init__(items)
        self.iterations = 0

    def __iter__(self):
        self.iterations += 1
        return super().__iter__()


def _analyze_counting(model: SeqModel) -> int:
    """`analyze()` on `model`; returns how many times it iterated over the gate list."""
    counting = CountingGates(model.gates)
    structure.analyze(dataclasses.replace(model, gates=counting))
    return counting.iterations


def _reference_counting(model: SeqModel) -> int:
    """The same count for the reference, the pre-#299 shape."""
    counting = CountingGates(model.gates)
    _reference_report(dataclasses.replace(model, gates=counting))
    return counting.iterations


def _reference_cone(model: SeqModel, net: str, q_owner: dict[str, str]) -> tuple[set[str], set[str]]:
    """The pre-#299 `_cone()`, verbatim: rebuild both lookups, then walk."""
    producer: dict[str, tuple] = {}
    for gate in model.gates:
        for out in gate.out_nets:
            if out is not None:
                producer[out] = gate
    inputs = set(model.inputs)
    ff_srcs: set[str] = set()
    pi_srcs: set[str] = set()
    seen: set[str] = set()
    stack = [net]
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        if n in q_owner:
            ff_srcs.add(q_owner[n])
            continue
        if n in inputs:
            pi_srcs.add(n)
            continue
        gate = producer.get(n)
        if gate is None:
            continue  # constant or undriven
        stack.extend(gate.in_nets)
    return ff_srcs, pi_srcs


def _reference_report(model: SeqModel) -> StructureReport:
    """The report as `analyze()` wrote it before #299 — kept verbatim.

    The depth walk and the per-cone rebuilds are the old code; the graph
    helpers it calls are the module's own, which #299 did not touch.
    """
    q_owner = model.q_nets()
    async_nets: dict[str, list[str]] = {}
    for ff in model.ffs:
        if ff.async_pin:
            async_nets.setdefault(ff.async_pin, [])
            if ff.async_net not in async_nets[ff.async_pin]:
                async_nets[ff.async_pin].append(ff.async_net)

    depth: dict[str, int] = {n: 0 for n in model.inputs}
    for ff in model.ffs:
        depth[ff.q_net] = 0
    for n in ["1'b0", "1'b1", *model.undriven_nets]:
        depth[n] = 0
    max_depth = 0
    for gate in model.gates:
        d = 1 + max([depth.get(n, 0) for n in gate.in_nets], default=0)
        for out in gate.out_nets:
            if out is not None:
                depth[out] = d
        max_depth = max(max_depth, d)

    report = StructureReport(
        ff_cells=Counter(ff.cell for ff in model.ffs),
        n_ffs=len(model.ffs),
        n_gates=len(model.gates),
        clock_net=model.clock_net,
        async_nets=async_nets,
        undriven_nets=list(model.undriven_nets),
        max_comb_depth=max_depth,
    )

    names = [ff.name for ff in model.ffs]
    report.preds = {n: set() for n in names}
    report.succs = {n: set() for n in names}
    for ff in model.ffs:
        srcs, pis = _reference_cone(model, ff.d_net, q_owner)
        report.preds[ff.name] = srcs
        report.input_driven[ff.name] = pis
        for s in srcs:
            report.succs[s].add(ff.name)

    report.output_cones = {
        name: _reference_cone(model, name, q_owner)[0] for name in model.outputs
    }

    report.weak_components = structure._weak_components(names, report.preds, report.succs)
    report.sccs = structure._sccs(names, report.succs)
    threshold = max(4, len(names) // 4)
    report.broadcast = sorted(n for n in names if len(report.succs[n]) >= threshold)
    report.chains = structure._shift_chains(names, report.preds, set(report.broadcast))
    report.sinks = sorted(
        ((n, len(report.preds[n])) for n in names), key=lambda p: -p[1]
    )
    return report


class ReportFixtureTest(unittest.TestCase):
    """Check 1: each fixture builds to the expected report, field for field."""

    def test_every_fixture_builds_the_expected_report(self):
        for label, model, expected in FIXTURES:
            with self.subTest(fixture=label):
                self.assertEqual(structure.analyze(model), expected)
                self.assertEqual(_reference_report(model), expected)


class SeededReportTest(unittest.TestCase):
    """Check 2: the seeded corpus gives the reference's report, and reaches each kind."""

    def test_every_model_has_gates_in_topological_order(self):
        for seed in range(CORPUS_SEEDS):
            model = _seeded_model(seed)
            available = set(model.inputs)
            available.update(model.q_nets(), model.const_nets, model.undriven_nets)
            for gate in model.gates:
                unavailable = set(gate.in_nets) - available
                self.assertFalse(
                    unavailable,
                    f"seed {seed}, {gate.inst}: reads unavailable nets {sorted(unavailable)}",
                )
                available.update(net for net in gate.out_nets if net is not None)

    def test_every_model_agrees_with_the_reference(self):
        for seed in range(CORPUS_SEEDS):
            model = _seeded_model(seed)
            self.assertEqual(structure.analyze(model), _reference_report(model), f"seed {seed}")

    def test_corpus_reaches_each_kind(self):
        kinds: Counter[str] = Counter()
        for seed in range(CORPUS_SEEDS):
            model = _seeded_model(seed)
            kinds.update(_kinds(model, structure.analyze(model)))
        for kind, least in (
            ("no flip-flop", 50),
            ("no gate", 25),
            ("constant read", 500),
            ("undriven net read", 500),
            ("unconnected output pin", 250),
            ("reset and set", 250),
            ("feedback group", 100),
            ("broadcast flop", 50),
            ("shift chain", 100),
            ("independent clusters", 500),
            ("cone inside a later cone", 500),
            ("deep logic", 100),
        ):
            self.assertGreaterEqual(kinds[kind], least, kind)


class GateListIterationTest(unittest.TestCase):
    """Check 3: one depth-and-index pass over the gate list, whatever the fan-in roots."""

    def test_one_pass_for_the_fixtures(self):
        for label, model, _expected in FIXTURES:
            with self.subTest(fixture=label):
                self.assertEqual(_analyze_counting(model), 1)

    def test_one_pass_however_many_fan_in_roots(self):
        for label, model in ROOTED:
            with self.subTest(roots=label):
                self.assertEqual(_analyze_counting(model), 1)

    def test_one_pass_with_no_root_or_no_gate(self):
        for label, model in ROOTLESS:
            with self.subTest(model=label):
                self.assertEqual(_analyze_counting(model), 1)

    def test_one_pass_for_every_seeded_model(self):
        for seed in range(CORPUS_SEEDS):
            self.assertEqual(_analyze_counting(_seeded_model(seed)), 1, f"seed {seed}")


class GateListIterationControlTest(unittest.TestCase):
    """Check 4: the counter sees the reference's per-cone pass — the pre-#299 shape."""

    def test_reference_passes_once_per_fan_in_root_plus_the_depth_pass(self):
        for label, model, _expected in FIXTURES:
            with self.subTest(fixture=label):
                roots = len(model.ffs) + len(model.outputs)
                self.assertEqual(_reference_counting(model), 1 + roots)
        for label, model in ROOTED:
            with self.subTest(roots=label):
                self.assertEqual(_reference_counting(model), 1 + 2 * len(model.ffs))


def main() -> int:
    print("== tools/sim structure self-test: structural report + one pass over the gate list ==")
    suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    passed = result.wasSuccessful()
    print(f"\nSELF-TEST {'PASS' if passed else 'FAIL'} "
          f"({result.testsRun} tests, {len(result.failures) + len(result.errors)} not passed)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
