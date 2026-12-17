"""Self-test `_shift_chains` in `tools/sim/structure.py`: two passes over the flop list.

`_shift_chains` is the structural report's shift-register pass.  It lists
the maximal runs of flip-flops that load exactly one predecessor each —
a hold mux and a broadcast flop do not count as a second one — longest
first, and a run needs three stages.  It decided the feeder of each stage
and found the chain heads with two passes over the flop list, then
filtered the whole list again for every step of every chain, including
the last step of each, the one that finds no next stage (issue #312).  A
1,500-flop chain visited 2,251,500 entries that way.

The stages are now indexed by feeder while the feeder of each is decided,
in model order, so a step reads that feeder's stages alone.  Two passes
remain: one to decide the feeder of each stage, one to find the heads.  A
1,500-flop chain visits 3,000 entries now.

Sharing one index must not move what the report *says*, so both halves are
pinned against the pass as it was before #312, kept verbatim below as
`_reference_shift_chains`.  `tools/sim/selftest_structure.py` checks
reports against a reference that calls the module's own `_shift_chains`,
so it cannot see a change inside this pass; this module can:

  1. [fixture] a chain, a fork, two branches from one root, an isolated
     cycle, equal and unequal independent chains, and a counter that is
     broadcast to a chain — and a model with no flop or no edge — give
     their exact ordered chains: a fork ends its chain at the stage that
     feeds both branches, a two-stage branch is not reported, a cycle has
     no head and so no chain, equal lengths keep head order rather than
     alphabetical order, and the chain the counter gates appears only
     while the counter is held out.  Each also agrees with the reference
     from a reversed and a shuffled model order.
  2. [corpus] all 65,536 directed graphs on four named vertices,
     self-loops included, bare and under `analyze`'s own broadcast rule,
     and 5,000 seeded graphs of 6 to 40 vertices in shuffled model order
     with random broadcast sets give the reference's ordered chains.  The
     corpora are counted to reach a fork a chain stops at, two branches
     from one root, an isolated cycle, a chain with a held stage,
     equal-length chains listed out of alphabetical order, and a
     broadcast set that changes the chains.
  3. [report] `format_report` renders the same chain section from either
     pass, through `analyze` on an inline netlist of two equal chains and
     a fork, and `run_solve --structure` prints that section from the real
     `main()`, with its solver collaborators mocked.
  4. [scan] the pass visits each entry of the flop list twice, whatever
     the chains: 3,000 entries on the 1,500-flop chain, and twice its
     length on every fixture.
  5. [control] the reference is counted at one full pass per chain step
     beyond those two — 2,251,500 entries on the chain — so check 4 is not
     passing for a counter that is blind to the per-step walk.

Needs no PDK, no iverilog, no python-sat and no fetched upstream file:
every graph is built in memory, and the one netlist is inline, its
flip-flops wired Q to D with no combinational cell at all.

Run it with:

    python3 -m tools.sim.selftest_shift_chains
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

FLOP = "sky130_fd_sc_hd__dfxtp_2"

LONG = 1500
FOUR = ["n0", "n1", "n2", "n3"]
CORPUS_SEEDS = 5000


def _reference_shift_chains(
    names: list[str], preds: dict[str, set[str]], broadcast: set[str]
) -> list[list[str]]:
    """`_shift_chains` as it was before #312, kept verbatim.

    Two passes over the flop list decide the feeder of each stage and the
    heads; every step of every chain then filters the whole list again,
    including the step that finds no next stage.
    """

    feeder: dict[str, str] = {}
    for n in names:
        others = preds[n] - {n} - broadcast
        if len(others) == 1:
            feeder[n] = next(iter(others))
    chains: list[list[str]] = []
    consumed: set[str] = set()
    heads = [n for n in names if n in feeder and feeder[n] not in feeder]
    for head in heads:
        chain = [feeder[head], head]
        consumed.update(chain)
        cur = head
        while True:
            nxt = [n for n in names if feeder.get(n) == cur and n not in consumed]
            if len(nxt) != 1:
                break
            cur = nxt[0]
            chain.append(cur)
            consumed.add(cur)
        if len(chain) >= 3:
            chains.append(chain)
    return sorted(chains, key=len, reverse=True)


def _graph(
    names: list[str], edges: list[tuple[str, str]], broadcast: tuple[str, ...] = ()
) -> tuple[list[str], dict[str, set[str]], set[str]]:
    """`names` in model order, the predecessor sets the state edges `a -> b` add
    up to, and the broadcast flops — what `analyze` hands `_shift_chains`."""

    preds = {n: set() for n in names}
    for a, b in edges:
        preds[b].add(a)
    return list(names), preds, set(broadcast)


def _ring(names: list[str]) -> list[tuple[str, str]]:
    """The edges that close `names`, in the order given, into one cycle."""

    return list(zip(names, names[1:] + names[:1]))


def _holds(names: list[str]) -> list[tuple[str, str]]:
    """The state edge a hold mux adds: a stage that also reads its own output."""

    return [(n, n) for n in names]


COUNTER_NAMES = ["k", "x", "a", "b", "c", "e1", "e2"]
COUNTER_EDGES = [
    ("k", "a"), ("k", "b"), ("k", "c"), ("x", "a"), ("a", "b"), ("b", "c"),
    ("k", "e1"), ("e1", "e2"),
    *_holds(["a", "b", "c", "e1", "e2"]),
]

FIXTURES = {
    "chain": _graph(
        ["d", "c", "b", "a", "x", "q", "p"],
        [("p", "x"), ("q", "x"), ("x", "a"), ("a", "b"), ("b", "c"), ("c", "d")],
    ),
    "fork": _graph(
        ["x", "a", "b", "c", "d"], [("x", "a"), ("a", "b"), ("b", "c"), ("b", "d")]
    ),
    "two branches": _graph(["x", "a", "b", "c"], [("x", "a"), ("x", "b"), ("a", "c")]),
    "isolated cycle": _graph(["a", "b", "c"], _ring(["a", "b", "c"]) + _holds(["a", "b", "c"])),
    "equal chains": _graph(
        ["y", "c", "x", "d", "a", "b"], [("y", "c"), ("c", "d"), ("x", "a"), ("a", "b")]
    ),
    "unequal chains": _graph(
        ["x", "a", "b", "y", "c", "d", "e"],
        [("x", "a"), ("a", "b"), ("y", "c"), ("c", "d"), ("d", "e")],
    ),
    "counter broadcast to a chain": _graph(COUNTER_NAMES, COUNTER_EDGES, ("k",)),
    "the same counter, not broadcast": _graph(COUNTER_NAMES, COUNTER_EDGES),
    "no flop": _graph([], []),
    "no edge": _graph(["x", "a", "b"], []),
}
EXPECTED = {
    "chain": [["x", "a", "b", "c", "d"]],
    "fork": [["x", "a", "b"]],
    "two branches": [["x", "a", "c"]],
    "isolated cycle": [],
    "equal chains": [["y", "c", "d"], ["x", "a", "b"]],
    "unequal chains": [["y", "c", "d", "e"], ["x", "a", "b"]],
    "counter broadcast to a chain": [["x", "a", "b", "c"]],
    "the same counter, not broadcast": [["k", "e1", "e2"]],
    "no flop": [],
    "no edge": [],
}
REFERENCE_PASSES = {
    "chain": 6,
    "fork": 4,
    "two branches": 5,
    "isolated cycle": 2,
    "equal chains": 6,
    "unequal chains": 7,
    "counter broadcast to a chain": 6,
    "the same counter, not broadcast": 4,
    "no flop": 2,
    "no edge": 2,
}

CHAIN_NAMES = [f"c{i:04d}" for i in range(LONG)]
LONG_CHAIN = _graph(CHAIN_NAMES, list(itertools.pairwise(CHAIN_NAMES)))

FOUR_EDGES = [(a, b) for a in FOUR for b in FOUR]


def _analyze_broadcast(names: list[str], preds: dict[str, set[str]]) -> set[str]:
    """The flops `analyze` holds out of the count: those feeding a quarter of
    the design, four at least."""

    fanout = {n: 0 for n in names}
    for n in names:
        for p in preds[n]:
            fanout[p] += 1
    threshold = max(4, len(names) // 4)
    return {n for n in names if fanout[n] >= threshold}


def _four_vertex_graphs():
    """Every directed graph on FOUR, self-loops included: one per 16-bit mask
    of `FOUR_EDGES`, each bare and, where it has one, with the vertex that
    feeds all four held out as `analyze` would hold it."""

    for mask in range(1 << len(FOUR_EDGES)):
        edges = [edge for i, edge in enumerate(FOUR_EDGES) if mask >> i & 1]
        names, preds, _ = _graph(FOUR, edges)
        yield names, preds, set()
        held_out = _analyze_broadcast(names, preds)
        if held_out:
            yield names, preds, held_out


def _seeded_graph(rng: random.Random) -> tuple[list[str], dict[str, set[str]], set[str]]:
    """One seeded graph: 6 to 40 vertices in shuffled model order, and a broadcast set.

    In name order the vertices fall into runs of three to eight, the last
    one shorter if need be.  A run is a chain whose stages load the one
    before them, half of them through a hold mux — or, a quarter of the
    time, a ring, where the first loads the last as well.  Random edges
    then land on a twentieth of the ordered pairs, so a stage gains a
    second feeder, a chain forks, crosses another or feeds back.  Three
    vertices in ten are broadcast, and the model order is a shuffle of the
    name order.
    """

    ordered = [f"v{i:02d}" for i in range(rng.randint(6, 40))]
    preds = {n: set() for n in ordered}
    start = 0
    while start < len(ordered):
        size = min(rng.randint(3, 8), len(ordered) - start)
        run = ordered[start:start + size]
        start += size
        links = _ring(run) if rng.random() < 0.25 else list(itertools.pairwise(run))
        for a, b in links:
            preds[b].add(a)
            if rng.random() < 0.5:
                preds[b].add(b)
    for a in ordered:
        for b in ordered:
            if rng.random() < 0.05:
                preds[b].add(a)
    broadcast = {n for n in ordered if rng.random() < 0.3}
    names = list(ordered)
    rng.shuffle(names)
    return names, preds, broadcast


def _feeders(names: list[str], preds: dict[str, set[str]], broadcast: set[str]) -> dict[str, str]:
    """The feeder of each stage: the one predecessor left once the stage's
    own output and the broadcast flops are dropped."""

    feeder: dict[str, str] = {}
    for n in names:
        others = preds[n] - {n} - broadcast
        if len(others) == 1:
            feeder[n] = next(iter(others))
    return feeder


def _on_a_ring(feeder: dict[str, str], start: str) -> bool:
    """Whether following feeders from `start` returns to it: a cycle whose
    every stage is fed, so no head leads into it."""

    node = start
    for _ in range(len(feeder)):
        if node not in feeder:
            return False
        node = feeder[node]
        if node == start:
            return True
    return False


KINDS = (
    "chain",
    "fork",
    "two branches",
    "isolated cycle",
    "held stage",
    "equal-length chains",
    "equal length out of alphabetical order",
    "broadcast exclusion changes the chains",
)


def _count_kinds(cases) -> dict[str, int]:
    """How many of the graphs reach each shape the corpus is there to cover,
    counted as the reference reports them."""

    kinds: dict[str, int] = dict.fromkeys(KINDS, 0)
    for names, preds, broadcast in cases:
        result = _reference_shift_chains(names, preds, broadcast)
        feeder = _feeders(names, preds, broadcast)
        kinds["chain"] += int(bool(result))
        kinds["fork"] += int(any(
            sum(1 for m in feeder if feeder[m] == chain[-1]) >= 2 for chain in result
        ))
        kinds["two branches"] += int(any(
            sum(1 for m in feeder if feeder[m] == chain[0]) >= 2 for chain in result
        ))
        kinds["isolated cycle"] += int(any(_on_a_ring(feeder, n) for n in feeder))
        kinds["held stage"] += int(any(n in preds[n] for chain in result for n in chain))
        kinds["equal-length chains"] += int(any(
            len(a) == len(b) for a, b in itertools.combinations(result, 2)
        ))
        kinds["equal length out of alphabetical order"] += int(any(
            len(result[k]) == len(result[k + 1]) and result[k][0] > result[k + 1][0]
            for k in range(len(result) - 1)
        ))
        kinds["broadcast exclusion changes the chains"] += int(
            bool(broadcast) and result != _reference_shift_chains(names, preds, set())
        )
    return kinds


def _flop(k: int, d: str) -> vn.Instance:
    """Flip-flop `k`, its Q on `qk`, named `<cell>_<y>_<x>` as the extractor
    names instances, with `k` in the `y` place — so `run_solve` labels it
    `F` followed by `k`.
    """

    return vn.Instance(f"ff_{k:02d}_0", FLOP, {"D": d, "Q": f"q{k:02d}", "CLK": "clk"})


def _report_design() -> vn.Netlist:
    """Twelve flip-flops wired Q to D: a four-stage chain ending in a fork,
    then two three-stage chains, each fed by `d_in`.

    The three-stage chain with the later labels comes first in the
    instance list, so the two equal chains render out of label order.  The
    fork's two branches are each fed by its chain's last stage, and appear
    in no chain.
    """

    return vn.Netlist(
        top="report",
        ports=[
            vn.Port("clk", "input"),
            vn.Port("d_in", "input"),
            *(vn.Port(f"q{k:02d}", "output") for k in (11, 5, 2)),
        ],
        instances=[
            _flop(6, "d_in"), _flop(7, "q06"), _flop(8, "q07"), _flop(9, "q08"),
            _flop(10, "q09"), _flop(11, "q09"),
            _flop(3, "d_in"), _flop(4, "q03"), _flop(5, "q04"),
            _flop(0, "d_in"), _flop(1, "q00"), _flop(2, "q01"),
        ],
    )


REPORT_DESIGN = _report_design()
REPORT_CHAIN_LINES = [
    "Shift-register chains (each stage loads exactly one predecessor, or holds):",
    "  length 4: F06 -> F07 -> F08 -> F09",
    "  length 3: F03 -> F04 -> F05",
    "  length 3: F00 -> F01 -> F02",
]


def _chain_lines(report_text: str) -> list[str]:
    """The report's shift-register section: its heading and each chain."""

    return [
        line
        for line in report_text.splitlines()
        if line.startswith(("Shift-register chains", "  length "))
    ]


def _reference_report(model: seqmodel.SeqModel) -> structure.StructureReport:
    """What `analyze` reports for `model`, with the chain pass run by the reference."""

    report = structure.analyze(model)
    return dataclasses.replace(
        report,
        chains=_reference_shift_chains(
            [ff.name for ff in model.ffs], report.preds, set(report.broadcast)
        ),
    )


class _EntryCounting(list):
    """A flop list that counts every entry visited while it is iterated."""

    def __init__(self, items, visited: list[int]):
        super().__init__(items)
        self._visited = visited

    def __iter__(self):
        for name in super().__iter__():
            self._visited[0] += 1
            yield name


def _run_counted(
    graph: tuple[list[str], dict[str, set[str]], set[str]], shift_chains
) -> tuple[int, list[list[str]]]:
    """`(visited, chains)`: how many entries of the flop list `shift_chains`
    reads, and what it lists."""

    names, preds, broadcast = graph
    visited = [0]
    chains = shift_chains(_EntryCounting(names, visited), preds, broadcast)
    return visited[0], chains


class FixtureTest(unittest.TestCase):
    """Check 1: each shape gives its exact ordered chains, and the
    reference's from every model order."""

    def test_directed_shapes(self):
        for label, graph in FIXTURES.items():
            with self.subTest(graph=label):
                self.assertEqual(structure._shift_chains(*graph), EXPECTED[label])
                self.assertEqual(_reference_shift_chains(*graph), EXPECTED[label])

    def test_chain_of_1500_flops(self):
        self.assertEqual(structure._shift_chains(*LONG_CHAIN), [CHAIN_NAMES])

    def test_reversed_and_shuffled_model_orders_agree_with_the_reference(self):
        for label, (names, preds, broadcast) in FIXTURES.items():
            for order in ("reversed", "shuffled"):
                with self.subTest(graph=label, order=order):
                    ordered = (
                        list(reversed(names))
                        if order == "reversed"
                        else random.Random(7).sample(names, len(names))
                    )
                    self.assertEqual(
                        structure._shift_chains(ordered, preds, broadcast),
                        _reference_shift_chains(ordered, preds, broadcast),
                    )


class ExhaustiveGraphsTest(unittest.TestCase):
    """Check 2, four vertices: every directed graph gives the reference's ordered chains."""

    def test_all_65536_graphs_agree_with_the_reference(self):
        for case, graph in enumerate(_four_vertex_graphs()):
            self.assertEqual(
                structure._shift_chains(*graph),
                _reference_shift_chains(*graph),
                f"case {case}",
            )

    def test_corpus_reaches_each_kind(self):
        kinds = _count_kinds(_four_vertex_graphs())
        for kind, least in (
            ("chain", 15_000),
            ("two branches", 2_000),
            ("isolated cycle", 8_000),
            ("held stage", 12_000),
            ("broadcast exclusion changes the chains", 4_000),
        ):
            self.assertGreaterEqual(kinds[kind], least, kind)


class SeededGraphsTest(unittest.TestCase):
    """Check 2, seeded: shuffled model order and broadcast sets on larger graphs
    give the reference's ordered chains."""

    def test_every_graph_agrees_with_the_reference(self):
        for seed in range(CORPUS_SEEDS):
            graph = _seeded_graph(random.Random(seed))
            self.assertEqual(
                structure._shift_chains(*graph), _reference_shift_chains(*graph), f"seed {seed}"
            )

    def test_corpus_reaches_each_kind(self):
        kinds = _count_kinds(_seeded_graph(random.Random(seed)) for seed in range(CORPUS_SEEDS))
        for kind, least in (
            ("chain", 3_500),
            ("fork", 400),
            ("two branches", 1_200),
            ("isolated cycle", 400),
            ("held stage", 3_000),
            ("equal-length chains", 1_200),
            ("equal length out of alphabetical order", 700),
            ("broadcast exclusion changes the chains", 3_500),
        ):
            self.assertGreaterEqual(kinds[kind], least, kind)


class ReportTest(unittest.TestCase):
    """Check 3, the report: `analyze` + `format_report` render the same section either way."""

    def _analyze_as_the_reference(self, model: seqmodel.SeqModel) -> structure.StructureReport:
        """`analyze(model)`, after asserting its full report text is the reference's."""

        report = structure.analyze(model)
        expected = structure.format_report(_reference_report(model))
        self.assertEqual(structure.format_report(report), expected)
        return report

    def test_two_equal_chains_and_a_fork_render_the_chain_section(self):
        model = seqmodel.build_model(REPORT_DESIGN, {})
        report = self._analyze_as_the_reference(model)
        labeled = structure.format_report(report, short_names=run_solve._short_names(model))
        self.assertEqual(_chain_lines(labeled), REPORT_CHAIN_LINES)


class RunSolveStructureTest(unittest.TestCase):
    """Check 3, the CLI: `run_solve --structure` prints the same section from the real `main()`."""

    def test_structure_section_matches_the_reference(self):
        model = seqmodel.build_model(REPORT_DESIGN, {})
        design = SimpleNamespace(
            pdk=SimpleNamespace(describe=lambda: "fake PDK (selftest_shift_chains)"),
            netlist=SimpleNamespace(top=REPORT_DESIGN.top),
            tables={},
            model=model,
        )
        scenario = SimpleNamespace(cycles=1, goal_cycle=0, free_cycles=lambda port: [0])
        solution = SimpleNamespace(
            bits=lambda port, cycles: [0] * len(cycles), inputs=[{"d_in": 0}],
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
                ("load_design_for_cli", mock.Mock(return_value=(design, ["d_in"]))),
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
        self.assertEqual(_chain_lines(stdout.getvalue()), REPORT_CHAIN_LINES)


class FlopListVisitTest(unittest.TestCase):
    """Check 4: the pass reads each entry of the flop list twice — the feeder
    of each stage, then the heads — whatever the chains."""

    def test_chain_visits_each_flop_twice(self):
        self.assertEqual(
            _run_counted(LONG_CHAIN, structure._shift_chains), (2 * LONG, [CHAIN_NAMES])
        )

    def test_every_fixture_visits_each_flop_twice(self):
        for label, graph in FIXTURES.items():
            with self.subTest(graph=label):
                self.assertEqual(
                    _run_counted(graph, structure._shift_chains),
                    (2 * len(graph[0]), EXPECTED[label]),
                )


class FlopListVisitControlTest(unittest.TestCase):
    """Check 5: the counter sees the reference's full pass on every chain
    step — the pre-#312 shape.

    `REFERENCE_PASSES` counts those passes per fixture: the two the new
    pass keeps, then one for every step of every head — each extension of
    its chain and the step that ends it, at a fork, at a stage nothing
    loads, or at a chain too short to report.  A 1,500-flop chain takes
    1,501: two, its 1,498 extensions and the step that finds nothing.
    """

    def test_reference_takes_a_pass_per_step_on_the_chain(self):
        self.assertEqual(
            _run_counted(LONG_CHAIN, _reference_shift_chains), ((LONG + 1) * LONG, [CHAIN_NAMES])
        )

    def test_reference_passes_on_each_fixture(self):
        for label, graph in FIXTURES.items():
            with self.subTest(graph=label):
                self.assertEqual(
                    _run_counted(graph, _reference_shift_chains),
                    (REFERENCE_PASSES[label] * len(graph[0]), EXPECTED[label]),
                )


def main() -> int:
    print("== tools/sim structure self-test: shift-register chains, two flop-list passes ==")
    suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    passed = result.wasSuccessful()
    print(f"\nSELF-TEST {'PASS' if passed else 'FAIL'} "
          f"({result.testsRun} tests, {len(result.failures) + len(result.errors)} not passed)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
