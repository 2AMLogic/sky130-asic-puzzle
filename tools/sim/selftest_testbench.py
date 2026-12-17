"""Self-test `build_vcd_replay_testbench` in `tools/sim/testbench.py`.

The replay generator read every input's history through
`VcdDocument.signal_history`, which scans and sorts the whole change list
once per call, and then merged the histories with a second sort by time
and signal name.  Five replay inputs meant five full scans of a recording
to collect a fifth of its events, output and unrelated signals included.
The input identifiers are now resolved with the generator's existing
variable lookup and every input's changes are collected in one pass, in
document order; the combined sort is unchanged (issue #266).

Collecting in one pass must not move what the testbench *drives*, so both
halves are pinned against the generator as it was before #266, kept
verbatim below as `_reference_testbench`:

  1. [fixture] directed documents pin each rule the stimulus must keep:
     signals that share a VCD identifier each take every change of it;
     output and unrelated changes are not driven; same-time events on one
     signal keep their document order; the signals at one timestamp are
     alphabetical whatever the listed order; an input written out of time
     order is driven in time order; a scoped signal is found by its name;
     a vector is driven as one assignment; and an input with no change is
     only declared.  Each fixture's whole testbench is the reference's,
     byte for byte.
  2. [corpus] 1,000 seeded generated documents — aliases, scoped names,
     dotted paths, vectors, unwritten inputs, unrelated changes, repeated
     and out-of-order timestamps — give the reference's Verilog byte for
     byte, and the corpus is counted to reach each of those kinds.
  3. [scan] a recording with one, three or five inputs is passed over
     once, with no `signal_history` call, however many events it holds.
     An output-only replay has no stimulus to collect and is not passed
     over at all, yet still gives the reference's Verilog (issue #278).
  4. [control] the reference generator on the same recordings is counted
     at one scan per input, so check 3 is not passing for a counter that
     is blind to the per-input scans.

Needs no PDK, no iverilog, no python-sat and no fetched upstream file:
every document is built in memory.

Run it with:

    python3 -m tools.sim.selftest_testbench
"""

from __future__ import annotations

import random
import sys
import unittest
from collections import Counter
from itertools import pairwise

from tools.sim.testbench import _verilog_literal, build_vcd_replay_testbench
from tools.vcd.model import ValueChange, VcdDocument, VcdVar

SCOPE = ("tb", "dut")
OUTPUTS = ["out0", "out1"]
CORPUS_SEEDS = 1000


def _document(
    declared: list[tuple[str, int, str, tuple[str, ...]]], changes: list[tuple[int, str, str]]
) -> VcdDocument:
    """Build a document from `(name, width, identifier, scope)` declarations.

    Changes are `(time, identifier, value)` in file order, the order a
    stable sort keeps among equal times.  Two declarations may share an
    identifier, which is how a VCD aliases one signal under two names.
    Values are already as wide as their signal, as `read_vcd` leaves them.
    """

    vars_ = [
        VcdVar(var_type="wire", width=width, identifier=ident, name=name, scope=scope)
        for name, width, ident, scope in declared
    ]
    return VcdDocument(
        timescale="1ps",
        vars=vars_,
        changes=[ValueChange(time=t, identifier=i, value=v) for t, i, v in changes],
    )


def _generate(recorded: VcdDocument, input_names: list[str], output_names: list[str]) -> str:
    """`build_vcd_replay_testbench` on `recorded` with an identity port map."""
    names = input_names + output_names
    return build_vcd_replay_testbench(
        top="top",
        port_map={name: name for name in names},
        input_names=input_names,
        output_names=output_names,
        recorded=recorded,
        dump_path="sim_out.vcd",
    )


def _reference(recorded: VcdDocument, input_names: list[str], output_names: list[str]) -> str:
    """The pre-#266 generator on `recorded`, with the same identity port map."""
    names = input_names + output_names
    return _reference_testbench(
        top="top",
        port_map={name: name for name in names},
        input_names=input_names,
        output_names=output_names,
        recorded=recorded,
        dump_path="sim_out.vcd",
    )


def _stimulus(verilog: str) -> list[str]:
    """The driven lines of a generated testbench: `$dumpvars` to the closing margin."""
    lines = verilog.splitlines()
    first = next(i for i, line in enumerate(lines) if line.lstrip().startswith("$dumpvars(")) + 1
    finish = next(i for i, line in enumerate(lines) if line.strip() == "$finish;")
    return [line.strip() for line in lines[first : finish - 1]]


def _reference_testbench(
    *,
    top: str,
    port_map: dict[str, str | list[str]],
    input_names: list[str],
    output_names: list[str],
    recorded: VcdDocument,
    dump_path: str,
    margin: int = 1000,
) -> str:
    """`build_vcd_replay_testbench` as it was before #266: one history per input."""

    missing_ports = [n for n in input_names + output_names if n not in port_map]
    if missing_ports:
        raise ValueError(f"port_map missing entries for: {missing_ports}")

    widths: dict[str, int] = {}
    for name in input_names + output_names:
        widths[name] = recorded.var_by_name(name).width

    for name in input_names + output_names:
        mapped = port_map[name]
        if isinstance(mapped, list) and len(mapped) != widths[name]:
            raise ValueError(
                f"port_map[{name!r}] has {len(mapped)} entries but the recorded "
                f"signal is {widths[name]} bits wide — provide one DUT port name per bit"
            )

    events: list[tuple[int, str, str]] = []
    for name in input_names:
        for time, value in recorded.signal_history(name):
            events.append((time, name, value))
    events.sort(key=lambda e: (e[0], e[1]))

    lines: list[str] = []
    lines.append(f"`timescale {recorded.timescale}/{recorded.timescale}")
    lines.append("module tb;")
    for name in input_names:
        w = widths[name]
        decl = f"[{w - 1}:0] " if w > 1 else ""
        lines.append(f"  reg {decl}{name} = 'bx;")
    for name in output_names:
        w = widths[name]
        decl = f"[{w - 1}:0] " if w > 1 else ""
        lines.append(f"  wire {decl}{name};")
    lines.append("")

    def _connections(name: str) -> list[str]:
        mapped = port_map[name]
        if isinstance(mapped, list):
            return [f".{mapped[i]} ({name}[{i}])" for i in range(widths[name])]
        return [f".{mapped} ({name})"]

    port_conns = ", ".join(conn for n in input_names + output_names for conn in _connections(n))
    lines.append(f"  {top} dut ({port_conns});")
    lines.append("")
    lines.append("  initial begin")
    lines.append(f'    $dumpfile("{dump_path}");')
    dump_sig_list = ", ".join(input_names + output_names)
    lines.append(f"    $dumpvars(0, {dump_sig_list});")

    last_time = 0
    for time, name, value in events:
        delay = time - last_time
        if delay > 0:
            lines.append(f"    #{delay};")
            last_time = time
        lines.append(f"    {name} = {_verilog_literal(value, widths[name])};")

    lines.append(f"    #{margin};")
    lines.append("    $finish;")
    lines.append("  end")
    lines.append("endmodule")
    return "\n".join(lines) + "\n"


ALIASED = _document(
    [("en", 1, "e", ()), ("enable", 1, "e", ("tb",)), ("O", 1, "o", ())],
    [(0, "e", "0"), (5, "o", "1"), (5, "e", "1"), (7, "e", "0")],
)

REPEATED = _document(
    [("a", 1, "a", ()), ("O", 1, "o", ()), ("nobody", 1, "n", ())],
    [
        (0, "a", "0"),
        (5, "a", "1"),
        (5, "o", "1"),
        (5, "n", "1"),
        (5, "a", "0"),
        (9, "n", "0"),
        (9, "o", "0"),
    ],
)
REPEATED_SWAPPED = _document(
    [("a", 1, "a", ()), ("O", 1, "o", ()), ("nobody", 1, "n", ())],
    [
        (0, "a", "0"),
        (5, "a", "0"),
        (5, "o", "1"),
        (5, "n", "1"),
        (5, "a", "1"),
        (9, "n", "0"),
        (9, "o", "0"),
    ],
)

TIED = _document(
    [("Z", 1, "z", ()), ("A", 1, "a", ()), ("M", 1, "m", ())],
    [(0, "z", "0"), (0, "a", "0"), (0, "m", "0"), (5, "m", "1"), (5, "a", "1"), (5, "z", "1")],
)

OUT_OF_ORDER = _document(
    [("a", 1, "a", ()), ("b", 1, "b", ())],
    [(0, "a", "0"), (10, "a", "1"), (5, "b", "1"), (10, "b", "0"), (5, "a", "0")],
)

SCOPED_VECTOR = _document(
    [("I", 8, "i", SCOPE), ("clk", 1, "c", ("tb",))],
    [
        (0, "i", "00000000"),
        (0, "c", "0"),
        (5, "c", "1"),
        (5, "i", "10100101"),
        (10, "i", "00011011"),
    ],
)

UNWRITTEN = _document(
    [("a", 1, "a", ()), ("never", 1, "n", ()), ("O", 1, "o", ())],
    [(0, "a", "0"), (5, "a", "1"), (3, "o", "1")],
)

FIXTURES = [
    ("shared identifier", ALIASED, ["enable", "en"], ["O"]),
    ("repeated timestamp", REPEATED, ["a"], ["O"]),
    ("repeated timestamp, the other file order", REPEATED_SWAPPED, ["a"], ["O"]),
    ("one timestamp, three signals", TIED, ["Z", "M", "A"], []),
    ("out-of-order timestamps", OUT_OF_ORDER, ["a", "b"], []),
    ("scoped vector", SCOPED_VECTOR, ["I", "clk"], []),
    ("input with no change", UNWRITTEN, ["never", "a"], ["O"]),
]


def _generated_document(rng: random.Random) -> tuple[VcdDocument, list[str], list[str]]:
    """One seeded document, and the input and output names to generate for.

    The document declares one to five inputs, one to eight bits wide, one
    or two outputs and up to two signals that are neither; a quarter of
    the declarations sit under `SCOPE`.  An input has one chance in four
    of being aliased: declared a second time, under another name, with the
    same identifier, and replayed alongside itself one time in two.  A
    scoped input is replayed by its dotted path one time in four.  A
    signal has a 15% chance of never being written; otherwise it takes
    one to eight changes over one time range, repeats allowed, written in
    shuffled file order.  The input and output names are shuffled.
    """

    inputs = [f"in{i}" for i in range(rng.randint(1, 5))]
    outputs = [f"out{i}" for i in range(rng.randint(1, 2))]
    others = [f"mid{i}" for i in range(rng.randint(0, 2))]
    widths = {name: rng.randint(1, 8) for name in inputs}
    widths.update({name: rng.randint(1, 3) for name in outputs})
    widths.update({name: 1 for name in others})

    declared: list[tuple[str, int, str, tuple[str, ...]]] = []
    identifier: dict[str, str] = {}
    scope_of: dict[str, tuple[str, ...]] = {}
    aliases: list[str] = []
    for name in inputs + outputs + others:
        ident = f"id{len(declared)}"
        scope = SCOPE if rng.random() < 0.25 else ()
        declared.append((name, widths[name], ident, scope))
        identifier[name] = ident
        scope_of[name] = scope
        if name in inputs and rng.random() < 0.25:
            alias = name + "_alias"
            alias_scope = SCOPE if rng.random() < 0.5 else ()
            declared.append((alias, widths[name], ident, alias_scope))
            identifier[alias] = ident
            scope_of[alias] = alias_scope
            aliases.append(alias)

    times = range(rng.randint(4, 24))
    changes: list[tuple[int, str, str]] = []
    for name in inputs + outputs + others:
        if rng.random() < 0.15:
            continue
        for t in sorted(rng.choices(times, k=rng.randint(1, 8))):
            value = "".join(rng.choice("01xz") for _ in range(widths[name]))
            changes.append((t, identifier[name], value))
    rng.shuffle(changes)

    def replay_name(name: str) -> str:
        if scope_of[name] and rng.random() < 0.25:
            return ".".join((*scope_of[name], name))
        return name

    input_names = [replay_name(name) for name in inputs]
    input_names += [replay_name(alias) for alias in aliases if rng.random() < 0.5]
    rng.shuffle(input_names)
    output_names = outputs[:]
    rng.shuffle(output_names)
    return _document(declared, changes), input_names, output_names


def _kinds(recorded: VcdDocument, input_names: list[str]) -> set[str]:
    """Name each kind of situation a document and its replay inputs contain."""

    identifiers = {recorded.var_by_name(name).identifier for name in input_names}
    kinds: set[str] = set()
    if len(identifiers) < len(input_names):
        kinds.add("alias")
    if any(recorded.var_by_name(name).scope for name in input_names):
        kinds.add("scoped input")
    if any("." in name for name in input_names):
        kinds.add("dotted path")
    if any(recorded.var_by_name(name).width > 1 for name in input_names):
        kinds.add("vector input")

    times_of: dict[str, list[int]] = {}
    for change in recorded.changes:
        times_of.setdefault(change.identifier, []).append(change.time)
    if any(ident not in times_of for ident in identifiers):
        kinds.add("unwritten input")
    if any(ident not in identifiers for ident in times_of):
        kinds.add("unrelated change")
    for ident in identifiers:
        times = times_of.get(ident, [])
        if len(times) != len(set(times)):
            kinds.add("repeated timestamp")
    all_times = [change.time for change in recorded.changes]
    if any(earlier > later for earlier, later in pairwise(all_times)):
        kinds.add("out-of-order timestamps")
    return kinds


def _recording(n_inputs: int, n_events: int) -> VcdDocument:
    """`n_events` changes, spread round-robin over the inputs, the outputs and two other signals."""

    names = [f"in{i}" for i in range(n_inputs)] + OUTPUTS + ["mid0", "mid1"]
    declared = [(name, 1, f"id{i}", ()) for i, name in enumerate(names)]
    changes = [(10 * t, f"id{t % len(names)}", str(t % 2)) for t in range(n_events)]
    return _document(declared, changes)


class ScanCounting(list):
    """A change list that counts every full pass over itself."""

    def __init__(self, items):
        super().__init__(items)
        self.scans = 0

    def __iter__(self):
        self.scans += 1
        return super().__iter__()


class CountingDocument(VcdDocument):
    """A document that counts passes over its change list and calls of `signal_history`."""

    def __init__(self, doc: VcdDocument):
        super().__init__(doc.timescale, doc.vars, ScanCounting(doc.changes))
        self.history_calls = 0

    def signal_history(self, name: str) -> list[tuple[int, str]]:
        self.history_calls += 1
        return super().signal_history(name)

    def counts(self) -> tuple[int, int]:
        """`(passes over the change list, signal_history calls)` so far."""
        return (self.changes.scans, self.history_calls)


class SharedIdentifierTest(unittest.TestCase):
    """Check 1, aliases: `en` and `tb.enable` are one recorded signal, declared twice."""

    def test_each_name_takes_every_change_of_the_shared_identifier(self):
        self.assertEqual(
            _stimulus(_generate(ALIASED, ["enable", "en"], ["O"])),
            [
                "en = 1'b0;",
                "enable = 1'b0;",
                "#5;",
                "en = 1'b1;",
                "enable = 1'b1;",
                "#2;",
                "en = 1'b0;",
                "enable = 1'b0;",
            ],
        )


class RepeatedTimestampTest(unittest.TestCase):
    """Check 1, repeated timestamp: same-time events on one signal keep their file order.

    `a` is written twice at t=5 with the output and an unrelated signal
    between the two writes; neither of those is driven.
    """

    def test_same_time_events_keep_the_file_order(self):
        self.assertEqual(
            _stimulus(_generate(REPEATED, ["a"], ["O"])),
            ["a = 1'b0;", "#5;", "a = 1'b1;", "a = 1'b0;"],
        )

    def test_the_order_follows_the_file_not_the_value(self):
        self.assertEqual(
            _stimulus(_generate(REPEATED_SWAPPED, ["a"], ["O"])),
            ["a = 1'b0;", "#5;", "a = 1'b0;", "a = 1'b1;"],
        )


class TiedSignalsTest(unittest.TestCase):
    """Check 1, one timestamp: the signals are alphabetical, whatever the listed or file order."""

    def test_signals_at_one_timestamp_are_alphabetical(self):
        self.assertEqual(
            _stimulus(_generate(TIED, ["Z", "M", "A"], [])),
            ["A = 1'b0;", "M = 1'b0;", "Z = 1'b0;", "#5;", "A = 1'b1;", "M = 1'b1;", "Z = 1'b1;"],
        )

    def test_declarations_keep_the_listed_order(self):
        text = _generate(TIED, ["Z", "M", "A"], [])
        self.assertEqual(
            [line for line in text.splitlines() if line.lstrip().startswith("reg ")],
            ["  reg Z = 'bx;", "  reg M = 'bx;", "  reg A = 'bx;"],
        )


class OutOfOrderTimestampTest(unittest.TestCase):
    """Check 1, out-of-order timestamps: the t=5 changes are written after the t=10 ones."""

    def test_inputs_are_driven_in_time_order(self):
        self.assertEqual(
            _stimulus(_generate(OUT_OF_ORDER, ["a", "b"], [])),
            [
                "a = 1'b0;",
                "#5;",
                "a = 1'b0;",
                "b = 1'b1;",
                "#5;",
                "a = 1'b1;",
                "b = 1'b0;",
            ],
        )


class ScopedVectorTest(unittest.TestCase):
    """Check 1, a scoped vector: found by its name, driven as one assignment per change."""

    def test_vector_is_driven_whole(self):
        self.assertEqual(
            _stimulus(_generate(SCOPED_VECTOR, ["I", "clk"], [])),
            [
                "I = 8'b00000000;",
                "clk = 1'b0;",
                "#5;",
                "I = 8'b10100101;",
                "clk = 1'b1;",
                "#5;",
                "I = 8'b00011011;",
            ],
        )

    def test_vector_is_declared_with_its_width(self):
        self.assertIn(
            "  reg [7:0] I = 'bx;", _generate(SCOPED_VECTOR, ["I", "clk"], []).splitlines()
        )


class UnwrittenInputTest(unittest.TestCase):
    """Check 1, an input with no change: declared, never driven."""

    def test_unwritten_input_is_only_declared(self):
        text = _generate(UNWRITTEN, ["never", "a"], ["O"])
        self.assertIn("  reg never = 'bx;", text.splitlines())
        self.assertEqual(_stimulus(text), ["a = 1'b0;", "#5;", "a = 1'b1;"])


class GeneratedVerilogTest(unittest.TestCase):
    """Check 1, the whole testbench: every fixture's Verilog is the reference's, byte for byte."""

    def test_every_fixture_matches_the_reference(self):
        for label, recorded, input_names, output_names in FIXTURES:
            with self.subTest(fixture=label):
                self.assertEqual(
                    _generate(recorded, input_names, output_names),
                    _reference(recorded, input_names, output_names),
                )


class GeneratedDocumentsTest(unittest.TestCase):
    """Check 2: the seeded corpus gives the reference's Verilog, and reaches each kind."""

    def test_every_document_agrees_with_the_reference(self):
        for seed in range(CORPUS_SEEDS):
            recorded, input_names, output_names = _generated_document(random.Random(seed))
            self.assertEqual(
                _generate(recorded, input_names, output_names),
                _reference(recorded, input_names, output_names),
                f"seed {seed}",
            )

    def test_corpus_reaches_each_kind(self):
        kinds: Counter[str] = Counter()
        for seed in range(CORPUS_SEEDS):
            recorded, input_names, _outputs = _generated_document(random.Random(seed))
            kinds.update(_kinds(recorded, input_names))
        for kind, least in (
            ("alias", 100),
            ("scoped input", 100),
            ("dotted path", 25),
            ("vector input", 100),
            ("unwritten input", 100),
            ("unrelated change", 100),
            ("repeated timestamp", 100),
            ("out-of-order timestamps", 100),
        ):
            self.assertGreaterEqual(kinds[kind], least, kind)


class ChangeListPassTest(unittest.TestCase):
    """Check 3: one pass over the change list and no history, whatever the inputs or events.

    An output-only replay has no stimulus to collect, so it makes no pass at
    all and still gives the reference's Verilog.
    """

    def test_one_pass_for_one_three_and_five_inputs(self):
        for inputs in (1, 3, 5):
            for events in (12, 2000):
                with self.subTest(inputs=inputs, events=events):
                    doc = CountingDocument(_recording(inputs, events))
                    _generate(doc, [f"in{i}" for i in range(inputs)], OUTPUTS)
                    self.assertEqual(doc.counts(), (1, 0))

    def test_no_pass_for_an_output_only_replay(self):
        for events in (12, 200_000):
            with self.subTest(events=events):
                recorded = _recording(0, events)
                doc = CountingDocument(recorded)
                self.assertEqual(_generate(doc, [], OUTPUTS), _reference(recorded, [], OUTPUTS))
                self.assertEqual(doc.counts(), (0, 0))


class ChangeListPassControlTest(unittest.TestCase):
    """Check 4: the counter sees the reference's per-input scan — the pre-#266 shape."""

    def test_reference_scans_once_per_input(self):
        for inputs in (1, 3, 5):
            with self.subTest(inputs=inputs):
                doc = CountingDocument(_recording(inputs, 12))
                _reference(doc, [f"in{i}" for i in range(inputs)], OUTPUTS)
                self.assertEqual(doc.counts(), (inputs, inputs))


def main() -> int:
    print("== tools/sim testbench self-test: replay stimulus + one pass over the change list ==")
    suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    passed = result.wasSuccessful()
    print(f"\nSELF-TEST {'PASS' if passed else 'FAIL'} "
          f"({result.testsRun} tests, {len(result.failures) + len(result.errors)} not passed)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
