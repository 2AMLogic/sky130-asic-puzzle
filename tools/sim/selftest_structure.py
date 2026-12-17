"""Self-test `_sccs` in `tools/sim/structure.py`: one sorted successor list per frame.

`_sccs` is the structural report's strongly-connected-component pass, an
iterative Tarjan over the flip-flop state graph that visits a node's
successors in sorted order.  It sorted a node's successor list again every
time control returned to that node's frame from a child, and carried a
numeric position and a descent flag in the frame to resume the same list
(issue #300).  Each frame now holds an iterator over the sorted successors:
made once when the frame is pushed, resumed after a child comes off the
stack, exhausted when the node finalizes.  A 1,500-node chain walked 2,999
successor lists before; it walks 1,500 now.

Reusing one sorted list must not move what the report *says*, so both
halves are pinned against the traversal as it was before #300, kept
verbatim below as `_reference_sccs`:

  1. [fixture] a cycle, a self-loop, two disconnected components of equal
     size and a hub feeding two cycles give their exact ordered component
     lists, and a chain longer than the recursion limit and a ring of the
     same length give the reference's; each also agrees with the reference
     from a reversed and a shuffled root order.
  2. [corpus] all 65,536 directed graphs on four named vertices,
     self-loops included, and 300 seeded graphs of up to 60 vertices in
     shuffled root order give the reference's ordered component lists, and
     the corpus is counted to reach a multi-node component, a self-loop, a
     graph that is one component and equal-size components listed out of
     alphabetical order.
  3. [report] `format_report` renders the same component section from
     either traversal, through `analyze` on inline netlists — two rings
     and a 1,200-flop chain — and `run_solve --structure` prints that
     section from the real `main()`, with its solver collaborators mocked.
  4. [scan] the chain sorts each successor list once and starts iterating
     it once — 1,500 walks, 1,500 starts — and so does every fixture and
     the ring.
  5. [control] the reference is counted at the 2,999 walks it took before
     and at no start, since it indexes by position, so check 4 is not
     passing for a counter that is blind to the re-sorting or that counts
     a sort as a start.

Needs no PDK, no iverilog, no python-sat and no fetched upstream file:
every graph is built in memory and every netlist is inline, and the one
combinational cell's truth table carries its real function.

Run it with:

    python3 -m tools.sim.selftest_structure
"""

from __future__ import annotations

import contextlib
import dataclasses
import io
import itertools
import random
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

from tools import verilog_netlist as vn
from tools.sim import run_solve, seqmodel, structure
from tools.sim.celltable import CellTable

FLOP = "sky130_fd_sc_hd__dfxtp_2"
AND2 = "sky130_fd_sc_hd__and2_1"

TABLES = {
    AND2: CellTable(cell=AND2, inputs=("A", "B"), outputs=("X",), rows=("0", "0", "0", "1")),
}

LONG = 1500
CHAIN_FLOPS = 1200
FOUR = ["n0", "n1", "n2", "n3"]
CORPUS_SEEDS = 300


def _reference_sccs(names: list[str], succs: dict[str, set[str]]) -> list[list[str]]:
    """`_sccs` as it was before #300.

    A position and a descent flag per frame, and the successor list sorted
    again on every return to the frame.
    """

    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: dict[str, bool] = {}
    stack: list[str] = []
    result: list[list[str]] = []
    counter = 0

    for root in names:
        if root in index:
            continue
        work: list[tuple[str, int]] = [(root, 0)]
        while work:
            v, pos = work[-1]
            if pos == 0:
                index[v] = low[v] = counter
                counter += 1
                stack.append(v)
                on_stack[v] = True
            recursed = False
            children = sorted(succs[v])
            while pos < len(children):
                w = children[pos]
                pos += 1
                if w not in index:
                    work[-1] = (v, pos)
                    work.append((w, 0))
                    recursed = True
                    break
                if on_stack.get(w):
                    low[v] = min(low[v], index[w])
            if recursed:
                continue
            work[-1] = (v, pos)
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on_stack[w] = False
                    comp.append(w)
                    if w == v:
                        break
                result.append(sorted(comp))
            work.pop()
            if work:
                u = work[-1][0]
                low[u] = min(low[u], low[v])
    return sorted(result, key=len, reverse=True)


def _graph(names: list[str], edges: list[tuple[str, str]]) -> tuple[list[str], dict[str, set[str]]]:
    """`names` in root order, and the successor sets the edges `a -> b` add up to."""

    succs = {n: set() for n in names}
    for a, b in edges:
        succs[a].add(b)
    return list(names), succs


def _ring(names: list[str]) -> list[tuple[str, str]]:
    """The edges that close `names`, in the order given, into one cycle."""

    return list(zip(names, names[1:] + names[:1]))


CHAIN_NAMES = [f"c{i:04d}" for i in range(LONG)]


def _two_rings() -> tuple[list[str], dict[str, set[str]]]:
    """Two 3-cycles, on a..c and on d..f, with the second one named first.

    The ring on d, e, f is reached first and so is listed first, ahead of
    the alphabetically earlier a, b, c: the order of two equal-size
    components is the traversal's, not the names'.
    """

    return _graph(["f", "e", "d", "c", "b", "a"], _ring(["a", "b", "c"]) + _ring(["d", "e", "f"]))


def _hub() -> tuple[list[str], dict[str, set[str]]]:
    """`hub` feeding a cycle under `za` and a cycle under `aa`.

    The hub's successors are visited sorted, so the cycle under aa is
    entered, and listed, before the one under za whatever the sets yield.
    """

    return _graph(
        ["hub", "za", "zb", "aa", "ab"],
        [("hub", "za"), ("hub", "aa")] + _ring(["za", "zb"]) + _ring(["aa", "ab"]),
    )


SMALL = {
    "cycle": _graph(["a", "b", "c", "d"], _ring(["a", "b", "c", "d"])),
    "self-loop": _graph(["s", "t"], [("s", "s")]),
    "two rings": _two_rings(),
    "hub": _hub(),
    "no nodes": _graph([], []),
    "isolated nodes": _graph(["x", "y", "z"], []),
}
EXPECTED = {
    "cycle": [["a", "b", "c", "d"]],
    "self-loop": [["s"], ["t"]],
    "two rings": [["d", "e", "f"], ["a", "b", "c"]],
    "hub": [["aa", "ab"], ["za", "zb"], ["hub"]],
    "no nodes": [],
    "isolated nodes": [["x"], ["y"], ["z"]],
}
def _chain(names: list[str]) -> tuple[list[str], dict[str, set[str]]]:
    """`names` in order, each node the only successor of the one before it.

    A chain has no cycle, and the deepest frame finalizes first, so its
    nodes are listed last to first.
    """

    return _graph(names, list(itertools.pairwise(names)))


CHAIN = _chain(CHAIN_NAMES)
RING = _graph(CHAIN_NAMES, _ring(CHAIN_NAMES))
FIXTURES = {**SMALL, "chain": CHAIN, "ring": RING}

FOUR_EDGES = [(a, b) for a in FOUR for b in FOUR]


def _four_vertex_graphs():
    """Every directed graph on FOUR, self-loops included: one per 16-bit mask of `FOUR_EDGES`."""

    for mask in range(1 << len(FOUR_EDGES)):
        yield _graph(FOUR, [edge for i, edge in enumerate(FOUR_EDGES) if mask >> i & 1])


def _seeded_graph(rng: random.Random) -> tuple[list[str], dict[str, set[str]]]:
    """One seeded graph of 2 to 60 vertices in shuffled root order.

    Each ordered pair is an edge with probability drawn from five
    densities, and half the graphs are also closed into one ring, so a
    component runs the whole length of the graph.
    """

    names = [f"v{i:02d}" for i in range(rng.randint(2, 60))]
    density = rng.choice([0.05, 0.15, 0.3, 0.6, 0.95])
    edges = [(a, b) for a in names for b in names if rng.random() < density]
    if rng.random() < 0.5:
        edges += _ring(names)
    rng.shuffle(names)
    return _graph(names, edges)


def _flop(k: int, d: str) -> vn.Instance:
    """Flip-flop `k`, its Q on `qk`, named as the extractor names instances: `<cell>_<y>_<x>`."""

    return vn.Instance(f"ff_{k:02d}_0", FLOP, {"D": d, "Q": f"q{k:02d}", "CLK": "clk"})


def _netlist(
    top: str, instances: list[vn.Instance], inputs: list[str], outputs: list[str]
) -> vn.Netlist:
    return vn.Netlist(
        top=top,
        ports=[
            vn.Port("clk", "input"),
            *(vn.Port(p, "input") for p in inputs),
            *(vn.Port(p, "output") for p in outputs),
        ],
        instances=instances,
    )


def _report_design() -> vn.Netlist:
    """Nine flip-flops: two rings, a two-flop chain fed by an input, and a sink.

    In instance order: a ring under ff_06_0, a ring under ff_00_0, the
    chain, and a sink whose D is the AND of one flop from each ring.  The
    ring listed first carries the later names, so the two equal-size
    feedback groups are rendered out of label order.
    """

    return _netlist(
        "report",
        [_flop(6, "q08"), _flop(7, "q06"), _flop(8, "q07"), _flop(0, "q02"), _flop(1, "q00"),
         _flop(2, "q01"), _flop(3, "d_in"), _flop(4, "q03"),
         vn.Instance("u_and", AND2, {"A": "q00", "B": "q06", "X": "both"}), _flop(5, "both")],
        ["d_in"],
        ["q05", "both"],
    )


REPORT_DESIGN = _report_design()
REPORT_COMPONENT_LINES = [
    "  weakly-connected components: 2 (sizes [7, 2])",
    "  strongly-connected components: 5 (size:count {1: 3, 3: 2})",
    "    feedback group of 3: F06 F07 F08",
    "    feedback group of 3: F00 F01 F02",
]

LONG_CHAIN_DESIGN = _netlist(
    "long_chain",
    [_flop(0, "d_in"), *(_flop(k, f"q{k - 1:02d}") for k in range(1, CHAIN_FLOPS))],
    ["d_in"],
    [f"q{CHAIN_FLOPS - 1:02d}"],
)


def _component_lines(report_text: str) -> list[str]:
    """The report's component section: both component counts and each feedback group."""

    return [
        line
        for line in report_text.splitlines()
        if line.lstrip().startswith(
            ("weakly-connected components:", "strongly-connected components:", "feedback group of")
        )
    ]


def _reference_report(model: seqmodel.SeqModel) -> structure.StructureReport:
    """What `analyze` reports for `model`, with the component pass run by the
    reference traversal."""

    report = structure.analyze(model)
    return dataclasses.replace(
        report, sccs=_reference_sccs([ff.name for ff in model.ffs], report.succs)
    )


_builtin_sorted = sorted


class _WalkCounting(set):
    """A successor set that counts its walks; `sorted()` walks one per call."""

    def __init__(self, items, tally: list[int]):
        super().__init__(items)
        self._tally = tally

    def __iter__(self):
        self._tally[0] += 1
        return super().__iter__()


class _StartCountingList(list):
    """A sorted successor list that counts how many times iterating it is started."""

    def __init__(self, items, tally: list[int]):
        super().__init__(items)
        self._tally = tally

    def __iter__(self):
        self._tally[0] += 1
        return super().__iter__()


def _run_counted(names: list[str], succs: dict[str, set[str]], sccs, module) -> tuple[int, int]:
    """`(walks, starts)`: what `sccs` does to the graph's successor lists.

    `sccs` runs on a copy of the graph whose successor sets count their
    walks, with `module`'s `sorted` — the name `sccs` resolves it under —
    replaced by one that hands each successor list back as a
    `_StartCountingList`.  A walk is one sort of a successor list; a start
    is one beginning of iteration over a sorted successor list, so a frame
    that resumes its iterator adds none and one that reads its list again
    from the first successor adds one per return.
    """

    walks = [0]
    starts = [0]
    counting = {n: _WalkCounting(succs[n], walks) for n in names}

    def sorting(items, **kwargs):
        ordered = _builtin_sorted(items, **kwargs)
        return _StartCountingList(ordered, starts) if isinstance(items, _WalkCounting) else ordered

    with mock.patch.object(module, "sorted", sorting, create=True):
        sccs(names, counting)
    return walks[0], starts[0]


class FixtureTest(unittest.TestCase):
    """Check 1: each shape gives its exact ordered component lists, and the
    reference's from every root order."""

    def test_directed_shapes(self):
        for label, (names, succs) in SMALL.items():
            with self.subTest(graph=label):
                self.assertEqual(structure._sccs(names, succs), EXPECTED[label])
                self.assertEqual(_reference_sccs(names, succs), EXPECTED[label])

    def test_chain_longer_than_the_recursion_limit(self):
        self.assertGreater(LONG, sys.getrecursionlimit())
        self.assertEqual(structure._sccs(*CHAIN), [[n] for n in reversed(CHAIN_NAMES)])

    def test_ring_longer_than_the_recursion_limit(self):
        self.assertEqual(structure._sccs(*RING), [sorted(CHAIN_NAMES)])

    def test_reversed_and_shuffled_root_orders_agree_with_the_reference(self):
        for label, (names, succs) in FIXTURES.items():
            for order in ("reversed", "shuffled"):
                with self.subTest(graph=label, order=order):
                    ordered = (
                        list(reversed(names))
                        if order == "reversed"
                        else random.Random(7).sample(names, len(names))
                    )
                    self.assertEqual(
                        structure._sccs(ordered, succs), _reference_sccs(ordered, succs)
                    )


class ExhaustiveGraphsTest(unittest.TestCase):
    """Check 2, four vertices: every directed graph gives the reference's ordered lists."""

    def test_all_65536_graphs_agree_with_the_reference(self):
        for mask, (names, succs) in enumerate(_four_vertex_graphs()):
            self.assertEqual(
                structure._sccs(names, succs), _reference_sccs(names, succs), f"mask {mask:#06x}"
            )

    def test_corpus_reaches_each_kind(self):
        kinds = _count_kinds(_four_vertex_graphs())
        for kind, least in (
            ("multi-node component", 50_000),
            ("self-loop", 60_000),
            ("one component", 25_000),
            ("equal size out of alphabetical order", 10_000),
        ):
            self.assertGreaterEqual(kinds[kind], least, kind)


class SeededGraphsTest(unittest.TestCase):
    """Check 2, seeded: shuffled root order on larger graphs gives the reference's ordered lists."""

    def test_every_graph_agrees_with_the_reference(self):
        for seed in range(CORPUS_SEEDS):
            names, succs = _seeded_graph(random.Random(seed))
            self.assertEqual(
                structure._sccs(names, succs), _reference_sccs(names, succs), f"seed {seed}"
            )

    def test_corpus_reaches_each_kind(self):
        kinds = _count_kinds(_seeded_graph(random.Random(seed)) for seed in range(CORPUS_SEEDS))
        for kind, least in (
            ("multi-node component", 250),
            ("self-loop", 250),
            ("one component", 200),
            ("equal size out of alphabetical order", 40),
        ):
            self.assertGreaterEqual(kinds[kind], least, kind)


def _count_kinds(graphs) -> dict[str, int]:
    """How many of the graphs reach each shape the corpus is there to cover."""

    kinds: dict[str, int] = dict.fromkeys(
        (
            "multi-node component",
            "self-loop",
            "one component",
            "equal size out of alphabetical order",
        ),
        0,
    )
    for names, succs in graphs:
        result = _reference_sccs(names, succs)
        kinds["multi-node component"] += int(any(len(comp) > 1 for comp in result))
        kinds["self-loop"] += int(any(n in succs[n] for n in names))
        kinds["one component"] += int(len(result) == 1)
        kinds["equal size out of alphabetical order"] += int(
            any(
                len(result[k]) == len(result[k + 1]) and result[k][0] > result[k + 1][0]
                for k in range(len(result) - 1)
            )
        )
    return kinds


class ReportTest(unittest.TestCase):
    """Check 3, the report: `analyze` + `format_report` render the same section either way."""

    def _analyze_as_the_reference(self, model: seqmodel.SeqModel) -> structure.StructureReport:
        """`analyze(model)`, after asserting its full report text is the reference's."""

        report = structure.analyze(model)
        expected = structure.format_report(_reference_report(model))
        self.assertEqual(structure.format_report(report), expected)
        return report

    def test_two_rings_render_the_component_section(self):
        model = seqmodel.build_model(REPORT_DESIGN, TABLES)
        report = self._analyze_as_the_reference(model)
        labeled = structure.format_report(report, short_names=run_solve._short_names(model))
        self.assertEqual(_component_lines(labeled), REPORT_COMPONENT_LINES)

    def test_long_chain_renders_through_analyze(self):
        model = seqmodel.build_model(LONG_CHAIN_DESIGN, TABLES)
        self.assertGreater(len(model.ffs), sys.getrecursionlimit())
        report = self._analyze_as_the_reference(model)
        self.assertEqual(report.sccs, [[ff.name] for ff in reversed(model.ffs)])


class RunSolveStructureTest(unittest.TestCase):
    """Check 3, the CLI: `run_solve --structure` prints the same section from the real `main()`."""

    def test_structure_section_matches_the_reference(self):
        model = seqmodel.build_model(REPORT_DESIGN, TABLES)
        design = SimpleNamespace(
            pdk=SimpleNamespace(describe=lambda: "fake PDK (selftest_structure)"),
            netlist=SimpleNamespace(top=REPORT_DESIGN.top),
            tables={},
            model=model,
        )
        scenario = SimpleNamespace(cycles=1, goal_cycle=0, free_cycles=lambda port: [0])
        solution = SimpleNamespace(
            bits=lambda port, cycles: [0] * len(cycles), inputs=[{"A": 0}],
        )
        solve_report = SimpleNamespace(
            stats={"vars": 0, "clauses_total": 0},
            solver="fake-solver",
            seconds_total=0.0,
            unsat=False,
            solutions=[solution],
            exhausted=True,
        )
        with contextlib.ExitStack() as stack:
            tmp = stack.enter_context(tempfile.TemporaryDirectory(prefix="structure-selftest-"))
            stack.enter_context(mock.patch.dict(sys.modules, {"pysat": ModuleType("pysat")}))
            for name, fake in (
                ("load_design_for_cli", mock.Mock(return_value=(design, ["A"]))),
                ("windowed_scenario", mock.Mock(return_value=scenario)),
                ("enumerate_solutions", mock.Mock(return_value=solve_report)),
            ):
                stack.enter_context(mock.patch.object(run_solve, name, fake))
            stdout = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            rc = run_solve.main(
                ["--netlist", str(Path(tmp) / "synthetic.v"), "--structure", "--work-dir", tmp]
            )
        self.assertEqual(rc, 0)
        self.assertIn("== structural analysis ==", stdout.getvalue())
        self.assertEqual(_component_lines(stdout.getvalue()), REPORT_COMPONENT_LINES)


class SuccessorWalkTest(unittest.TestCase):
    """Check 4: each successor list is sorted once and iterated from one iterator."""

    def test_chain_sorts_each_list_once_and_starts_it_once(self):
        self.assertEqual(_run_counted(*CHAIN, structure._sccs, structure), (LONG, LONG))

    def test_every_fixture_sorts_and_starts_each_list_once(self):
        for label, (names, succs) in FIXTURES.items():
            with self.subTest(graph=label):
                self.assertEqual(
                    _run_counted(names, succs, structure._sccs, structure), (len(names), len(names))
                )


class SuccessorWalkControlTest(unittest.TestCase):
    """Check 5: the counters see the reference's sort on every return to a
    frame — the pre-#300 shape."""

    def test_reference_sorts_each_list_twice_and_starts_none(self):
        for label, graph in (("chain", CHAIN), ("ring", RING)):
            with self.subTest(graph=label):
                self.assertEqual(
                    _run_counted(*graph, _reference_sccs, sys.modules[__name__]), (2 * LONG - 1, 0)
                )


def main() -> int:
    print("== tools/sim structure self-test: ordered components, one sort per successor list ==")
    suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    passed = result.wasSuccessful()
    print(f"\nSELF-TEST {'PASS' if passed else 'FAIL'} "
          f"({result.testsRun} tests, {len(result.failures) + len(result.errors)} not passed)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
