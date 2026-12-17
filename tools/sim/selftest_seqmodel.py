"""Self-test `tools/sim/seqmodel.py`'s clock-path checks, their instance index
and its unconnected-input check.

`build_model()` checks its single-clock assumption per flip-flop: each `CLK`
is walked back to the clock port, and a cycle, an undriven net or a
non-buffer cell raises `ModelError` naming the flip-flop.  The walk looks
each driver up by instance name, and the instance list does not change
during model construction — so one name -> instance index serves every
flip-flop (issue #245).  It is built once, and only when there is a
flip-flop to check; before, every flip-flop's walk rebuilt it from a full
scan of the instance list (17 scans for the warm-up's 16 flip-flops, 93
for the puzzle's 92; 2 now).

Sharing the index must not move what a model *is*, so both halves are
pinned:

  1. [fixture] six small netlists — a direct clock, a buffered clock, an
     undriven clock net, an inverter on the clock, a clock cycle and a
     design with no flip-flop — build to the expected model, field for
     field, or raise the `ModelError` the pre-#245 builder raised, word for
     word.
  2. [scan] the same netlists count how many times `build_model()` scans
     the input instance list: twice however many flip-flops there are (the
     pass that collects gates and drivers, then the index), and once when
     there are none.
  3. [control] a checker that rebuilds the index per flip-flop — the
     pre-#245 shape, patched back in — is counted as the two scans of
     check 2 plus one per flip-flop, so check 2 is not passing for a
     counter that is blind to the rebuild.

`build_model()` also rejects a combinational gate with an unconnected input
pin, naming the instance, the cell and the pins.  It read every input
connection before making that check, so a missing pin raised a raw
`KeyError` first and nothing was named (issue #254).  Pins are now validated
before their connections are read:

  4. [fixture] one two-input gate with input `B` left unconnected raises
     `ModelError` naming `u_gate`, its cell and the missing pin `B`.

Needs no PDK, no iverilog, no python-sat and no fetched upstream file:
every netlist is built in memory, and the three combinational cells' truth
tables carry their real functions, so the pinned models are the ones a
measured table gives.

Run it with:

    python3 -m tools.sim.selftest_seqmodel
"""

from __future__ import annotations

import dataclasses
import sys
import unittest
from unittest import mock

from tools import verilog_netlist as vn
from tools.sim import seqmodel
from tools.sim.celltable import CellTable
from tools.sim.seqmodel import FlipFlop, Gate, SeqModel

FLOP = "sky130_fd_sc_hd__dfxtp_2"
CLKBUF = "sky130_fd_sc_hd__clkbuf_4"
INV = "sky130_fd_sc_hd__inv_1"
AND2 = "sky130_fd_sc_hd__and2_1"

TABLES = {
    CLKBUF: CellTable(cell=CLKBUF, inputs=("A",), outputs=("X",), rows=("0", "1")),
    INV: CellTable(cell=INV, inputs=("A",), outputs=("Y",), rows=("1", "0")),
    AND2: CellTable(cell=AND2, inputs=("A", "B"), outputs=("X",), rows=("0", "0", "0", "1")),
}

UNDRIVEN_CLOCK = "u_ff: clock net clk_orphan has no driver"
INVERTED_CLOCK = (
    "u_ff: clock reaches it through inv_1 (u_inv), not a buffer — "
    "this model assumes one clock domain with no gating or inversion"
)
CYCLIC_CLOCK = "u_ff: cycle on the clock path at clk_a"


def _flop(name: str, clk: str, *, d: str = "D", q: str = "Q") -> vn.Instance:
    return vn.Instance(name, FLOP, {"D": d, "Q": q, "CLK": clk})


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


def _buffer(name: str, inp: str, out: str) -> vn.Instance:
    return vn.Instance(name, CLKBUF, {"A": inp, "X": out})


DIRECT = _netlist("direct", [_flop("u_ff", "clk")], ["D"], ["Q"])
BUFFERED = _netlist(
    "buffered",
    [_buffer("u_clkbuf", "clk", "clk_g"), _flop("u_ff", "clk_g")],
    ["D"],
    ["Q"],
)
UNDRIVEN = _netlist("undriven", [_flop("u_ff", "clk_orphan")], ["D"], ["Q"])
INVERTED = _netlist(
    "inverted",
    [vn.Instance("u_inv", INV, {"A": "clk", "Y": "clk_n"}), _flop("u_ff", "clk_n")],
    ["D"],
    ["Q"],
)
CYCLIC = _netlist(
    "cyclic",
    [_buffer("u_b0", "clk_b", "clk_a"), _buffer("u_b1", "clk_a", "clk_b"), _flop("u_ff", "clk_a")],
    ["D"],
    ["Q"],
)
NO_FLOPS = _netlist("noflops", [vn.Instance("u_inv", INV, {"A": "D", "Y": "Q"})], ["D"], ["Q"])
OPEN_INPUT = _netlist(
    "open_input",
    [vn.Instance("u_gate", AND2, {"A": "A", "X": "X"})],
    ["A"],
    ["X"],
)


def _fan_out(flops: int) -> vn.Netlist:
    """`flops` flip-flops, each on its own buffer off the clock port."""
    return _netlist(
        "fan_out",
        [
            *(_buffer(f"u_clkbuf{i}", "clk", f"clk_{i}") for i in range(flops)),
            *(_flop(f"u_ff{i}", f"clk_{i}", d=f"D{i}", q=f"Q{i}") for i in range(flops)),
        ],
        [f"D{i}" for i in range(flops)],
        [f"Q{i}" for i in range(flops)],
    )


def _expected(top: str, ffs: list[FlipFlop], gates: list[Gate]) -> SeqModel:
    return SeqModel(
        top=top,
        inputs=["clk", "D"],
        outputs=["Q"],
        ffs=ffs,
        gates=gates,
        clock_net="clk",
        const_nets={"1'b0": 0, "1'b1": 1},
        undriven_nets=[],
    )


def _u_ff(clk: str) -> FlipFlop:
    return FlipFlop(
        name="u_ff",
        cell="dfxtp_2",
        d_net="D",
        q_net="Q",
        clk_net=clk,
        async_pin=None,
        async_net=None,
        async_value=0,
    )


class ScanCounting(list):
    """An instance list that counts every full scan of itself."""

    def __init__(self, items):
        super().__init__(items)
        self.scans = 0

    def __iter__(self):
        self.scans += 1
        return super().__iter__()


def _build_counting_scans(nl: vn.Netlist) -> ScanCounting:
    """`build_model()` on `nl` with its instance list counted; returns the counter."""
    counting = ScanCounting(nl.instances)
    seqmodel.build_model(dataclasses.replace(nl, instances=counting), TABLES)
    return counting


class ClockPathModelTest(unittest.TestCase):
    """Check 1, valid paths: a direct or buffered clock builds the expected model."""

    def test_direct_clock(self):
        self.assertEqual(seqmodel.build_model(DIRECT, TABLES), _expected("direct", [_u_ff("clk")], []))

    def test_buffered_clock(self):
        self.assertEqual(
            seqmodel.build_model(BUFFERED, TABLES),
            _expected(
                "buffered",
                [_u_ff("clk_g")],
                [Gate("u_clkbuf", TABLES[CLKBUF], ("clk",), ("clk_g",))],
            ),
        )


class ClockPathErrorTest(unittest.TestCase):
    """Check 1, invalid paths: each failure names the flip-flop and its cause."""

    def _error(self, nl: vn.Netlist) -> str:
        with self.assertRaises(seqmodel.ModelError) as raised:
            seqmodel.build_model(nl, TABLES)
        return str(raised.exception)

    def test_undriven_clock_net(self):
        self.assertEqual(self._error(UNDRIVEN), UNDRIVEN_CLOCK)

    def test_inverter_on_the_clock(self):
        self.assertEqual(self._error(INVERTED), INVERTED_CLOCK)

    def test_clock_cycle(self):
        self.assertEqual(self._error(CYCLIC), CYCLIC_CLOCK)


class NoFlipFlopModelTest(unittest.TestCase):
    """Check 1, no flip-flop: a gates-only design builds with no clock walk at all."""

    def test_gates_only_design(self):
        self.assertEqual(
            seqmodel.build_model(NO_FLOPS, TABLES),
            _expected("noflops", [], [Gate("u_inv", TABLES[INV], ("D",), ("Q",))]),
        )


class InstanceIndexScanTest(unittest.TestCase):
    """Check 2: one collecting pass, then one index — whatever the flip-flop count."""

    def test_two_scans_however_many_flip_flops(self):
        for label, nl in (
            ("one flip-flop, direct clock", DIRECT),
            ("one flip-flop, buffered clock", BUFFERED),
            ("five flip-flops, each on its own buffer", _fan_out(5)),
        ):
            with self.subTest(design=label):
                self.assertEqual(_build_counting_scans(nl).scans, 2)

    def test_no_index_built_without_flip_flops(self):
        self.assertEqual(_build_counting_scans(NO_FLOPS).scans, 1)


class InstanceIndexScanControlTest(unittest.TestCase):
    """Check 3: the counter sees a per-flip-flop rebuild — the pre-#245 shape."""

    def test_a_checker_that_rebuilds_the_index_per_flip_flop_is_counted(self):
        flops = 5
        nl = _fan_out(flops)
        counting = ScanCounting(nl.instances)
        shared_checker = seqmodel._check_clock_path

        def rebuilding_checker(ff, driver, clock_port, shared_index):
            shared_checker(ff, driver, clock_port, {i.name: i for i in counting})

        with mock.patch.object(seqmodel, "_check_clock_path", rebuilding_checker):
            seqmodel.build_model(dataclasses.replace(nl, instances=counting), TABLES)
        self.assertEqual(counting.scans, 2 + flops)


class UnconnectedInputTest(unittest.TestCase):
    """Check 4: an unconnected gate input is a `ModelError` that names the pin."""

    def test_missing_input_pin_is_reported_not_raised_as_a_key_error(self):
        with self.assertRaises(seqmodel.ModelError) as raised:
            seqmodel.build_model(OPEN_INPUT, TABLES)
        message = str(raised.exception)
        for named in ("u_gate", AND2, "B"):
            with self.subTest(named=named):
                self.assertIn(named, message)


def main() -> int:
    print("== tools/sim seqmodel self-test: clock-path checks + instance index "
          "+ unconnected input ==")
    suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    passed = result.wasSuccessful()
    print(f"\nSELF-TEST {'PASS' if passed else 'FAIL'} "
          f"({result.testsRun} tests, {len(result.failures) + len(result.errors)} not passed)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
