"""Self-test `diff_output_traces` in `tools/sim/replay.py`.

`diff_output_traces` compares a recorded and a simulated VCD at every
timestamp where either trace changes an output, under held-value ("last
change at or before t") semantics.  It used to re-read each output's
history from its document at every step: once per document to collect the
change times, then twice more per output per timestamp through
`VcdDocument.value_at`, which scans and sorts the whole change list again
on every call.  Two outputs over 2,000 timestamps built 8,004 histories
that way.  Each history is now built once per comparison and serves both
the change times and the lookups (issue #252): four.

Reusing a history must not move what a comparison *says*, so both halves
are pinned against the comparator as it was before #252, kept verbatim
below as `_reference_first_divergence` and still reading through
`VcdDocument.value_at`:

  1. [fixture] directed traces pin each rule the lookups must keep: the
     event written last at a repeated timestamp is the one held, the first
     output listed is the one reported when two diverge at one time, the
     earliest time wins over that order, the recording's last change of
     any signal is the cutoff, and an output with no value is skipped on
     the recorded side and reported on the simulated side.
  2. [corpus] 1,000 seeded pairs of generated documents — shuffled file
     order, same-time events, unwritten signals, multi-bit and scoped
     names — give the reference's first divergence, and the corpus is
     counted to reach each of those kinds.
  3. [scan] the two-output, 2,000-timestamp trace builds two histories per
     document, and no held-value lookup reads the document again.
  4. [control] the reference comparator on the same trace is counted at
     the 8,004 histories it built before, so check 3 is not passing for a
     counter that is blind to the rebuild.

Needs no PDK, no iverilog, no python-sat and no fetched upstream file:
every document is built in memory.

Run it with:

    python3 -m tools.sim.selftest_tracediff
"""

from __future__ import annotations

import random
import sys
import unittest
from collections import Counter

from tools.sim.replay import Divergence, diff_output_traces
from tools.vcd.model import ValueChange, VcdDocument, VcdVar

SCOPE = ("tb", "dut")
TIMESTAMPS = 2000
TWO_OUTPUTS = ["out0", "out1"]
CORPUS_SEEDS = 1000


def _document(
    declared: dict[str, int], changes: list[tuple[int, str, str]], scoped: tuple[str, ...] = ()
) -> VcdDocument:
    """Build a document from `name -> width` and `(time, name, value)` changes.

    The changes stay in the order given, which is the file order a stable
    sort keeps among equal times.  A name in `scoped` is declared under
    `SCOPE`, so a lookup must use its dotted path.  Values are already as
    wide as their signal, as `read_vcd` leaves them.
    """

    vars_ = [
        VcdVar(
            var_type="wire",
            width=width,
            identifier=f"id{i}",
            name=name,
            scope=SCOPE if name in scoped else (),
        )
        for i, (name, width) in enumerate(declared.items())
    ]
    identifier = {v.name: v.identifier for v in vars_}
    return VcdDocument(
        timescale="1ps",
        vars=vars_,
        changes=[ValueChange(time=t, identifier=identifier[name], value=value) for t, name, value in changes],
    )


OVERWRITE_LAST_ONE = _document({"O": 1, "I": 1}, [(0, "O", "0"), (5, "O", "0"), (7, "I", "1"), (5, "O", "1")])
OVERWRITE_LAST_ZERO = _document({"O": 1, "I": 1}, [(0, "O", "0"), (5, "O", "1"), (7, "I", "1"), (5, "O", "0")])
HELD_ONE = _document({"O": 1}, [(0, "O", "0"), (5, "O", "1")])
HELD_ZERO = _document({"O": 1}, [(0, "O", "0"), (5, "O", "0")])
HELD_ONE_RESTATED = _document({"O": 1}, [(0, "O", "0"), (3, "O", "0"), (5, "O", "1")])

TIED_RECORDED = _document({"A": 1, "Z": 1}, [(0, "A", "0"), (0, "Z", "0"), (5, "A", "1"), (5, "Z", "1")])
STAGGERED_RECORDED = _document({"A": 1, "Z": 1}, [(0, "A", "0"), (0, "Z", "0"), (3, "A", "1"), (5, "Z", "1")])
ALL_ZERO = _document({"A": 1, "Z": 1}, [(0, "A", "0"), (0, "Z", "0")])

CUTOFF_RECORDED = _document({"O": 1, "I": 1}, [(0, "O", "0"), (10, "O", "1"), (20, "I", "1")])
DROP_INSIDE = _document({"O": 1}, [(0, "O", "0"), (10, "O", "1"), (15, "O", "0")])
DROP_AT_END = _document({"O": 1}, [(0, "O", "0"), (10, "O", "1"), (20, "O", "0")])
DROP_AFTER_END = _document({"O": 1}, [(0, "O", "0"), (10, "O", "1"), (25, "O", "0")])

WRITTEN_ZERO = _document({"O": 1}, [(0, "O", "0")])
WRITTEN_ONE = _document({"O": 1}, [(0, "O", "1")])
WRITTEN_X = _document({"O": 1}, [(0, "O", "x")])


def _reference_first_divergence(
    recorded: VcdDocument, simulated: VcdDocument, output_names: list[str]
) -> Divergence | None:
    """`diff_output_traces` as it was before #252, reading each history per lookup."""

    end = recorded.end_time()
    change_times: set[int] = {0}
    for name in output_names:
        for t, _v in recorded.signal_history(name):
            if t <= end:
                change_times.add(t)
        for t, _v in simulated.signal_history(name):
            if t <= end:
                change_times.add(t)

    for t in sorted(change_times):
        for name in output_names:
            expected = recorded.value_at(name, t)
            actual = simulated.value_at(name, t)
            if expected is None:
                continue
            if actual is None or actual != expected:
                return Divergence(time=t, signal=name, expected=expected or "?", actual=actual or "<no value>")
    return None


class _CountingDocument(VcdDocument):
    """A document that counts its `signal_history` and `value_at` calls."""

    def __init__(self, doc: VcdDocument):
        super().__init__(doc.timescale, doc.vars, doc.changes)
        self.history_calls = 0
        self.value_calls = 0

    def signal_history(self, name: str) -> list[tuple[int, str]]:
        self.history_calls += 1
        return super().signal_history(name)

    def value_at(self, name: str, t: int) -> str | None:
        self.value_calls += 1
        return super().value_at(name, t)


def _counting_traces() -> tuple[_CountingDocument, _CountingDocument]:
    """Two outputs toggling at every timestamp 0..1999, identically in both documents.

    Matching traces walk every output at every timestamp, which is the most
    histories the reference ever builds for a trace.
    """

    changes = [(t, name, str((t + i) % 2)) for t in range(TIMESTAMPS) for i, name in enumerate(TWO_OUTPUTS)]
    declared = {name: 1 for name in TWO_OUTPUTS}
    return _CountingDocument(_document(declared, changes)), _CountingDocument(_document(declared, changes))


def _generated_pair(rng: random.Random) -> tuple[VcdDocument, VcdDocument, list[str]]:
    """One seeded pair of generated documents, and the output names to compare.

    Both documents declare the same one to three outputs (one to three
    bits wide) and up to two inputs, a quarter of the signals under
    `SCOPE`.  A signal has a 15% chance of never being written; otherwise
    it takes one to eight changes over one time range, repeats allowed,
    written in shuffled file order.  The output names are shuffled too.
    """

    outputs = [f"out{i}" for i in range(rng.randint(1, 3))]
    inputs = [f"in{i}" for i in range(rng.randint(0, 2))]
    width = {name: rng.randint(1, 3) for name in outputs}
    width.update({name: 1 for name in inputs})
    scoped = tuple(name for name in width if rng.random() < 0.25)
    times = range(rng.randint(4, 24))

    def document() -> VcdDocument:
        changes = []
        for name, w in width.items():
            if rng.random() < 0.15:
                continue
            for t in sorted(rng.choices(times, k=rng.randint(1, 8))):
                changes.append((t, name, "".join(rng.choice("01xz") for _ in range(w))))
        rng.shuffle(changes)
        return _document(width, changes, scoped)

    names = [".".join((*SCOPE, name)) if name in scoped else name for name in outputs]
    rng.shuffle(names)
    return document(), document(), names


class SameTimestampTest(unittest.TestCase):
    """Check 1, repeated timestamp: the event written last in the file is the one held.

    The recorded output is 0 from t=0 and written twice at t=5, with an
    input change between the two writes: they are not adjacent in the file.
    """

    def test_last_event_is_the_held_value(self):
        self.assertIsNone(diff_output_traces(OVERWRITE_LAST_ONE, HELD_ONE, ["O"]))
        self.assertEqual(diff_output_traces(OVERWRITE_LAST_ONE, HELD_ZERO, ["O"]), Divergence(5, "O", "1", "0"))

    def test_last_event_follows_the_file_order_not_the_value(self):
        self.assertIsNone(diff_output_traces(OVERWRITE_LAST_ZERO, HELD_ZERO, ["O"]))
        self.assertEqual(diff_output_traces(OVERWRITE_LAST_ZERO, HELD_ONE, ["O"]), Divergence(5, "O", "0", "1"))

    def test_value_restated_between_two_changes_is_compared(self):
        self.assertIsNone(diff_output_traces(HELD_ONE, HELD_ONE_RESTATED, ["O"]))


class TiedOutputsTest(unittest.TestCase):
    """Check 1, two outputs at one time: the first output listed is the one reported.

    A is declared and written before Z, and both leave 0 at t=5, so neither
    the declaration order nor the file order is the listed order.
    """

    def test_first_listed_output_is_reported(self):
        self.assertEqual(diff_output_traces(TIED_RECORDED, ALL_ZERO, ["Z", "A"]), Divergence(5, "Z", "1", "0"))
        self.assertEqual(diff_output_traces(TIED_RECORDED, ALL_ZERO, ["A", "Z"]), Divergence(5, "A", "1", "0"))

    def test_earliest_time_wins_over_the_listed_order(self):
        self.assertEqual(diff_output_traces(STAGGERED_RECORDED, ALL_ZERO, ["Z", "A"]), Divergence(3, "A", "1", "0"))


class RecordingCutoffTest(unittest.TestCase):
    """Check 1, the cutoff: the recording's last change of any signal ends the comparison.

    The recorded output last changes at t=10 and the recorded input at t=20.
    """

    def test_simulated_change_after_the_recording_ends_is_not_compared(self):
        self.assertIsNone(diff_output_traces(CUTOFF_RECORDED, DROP_AFTER_END, ["O"]))

    def test_change_at_the_recording_end_is_compared(self):
        self.assertEqual(diff_output_traces(CUTOFF_RECORDED, DROP_AT_END, ["O"]), Divergence(20, "O", "1", "0"))

    def test_change_inside_the_recording_is_compared(self):
        self.assertEqual(diff_output_traces(CUTOFF_RECORDED, DROP_INSIDE, ["O"]), Divergence(15, "O", "1", "0"))


class UnwrittenOutputTest(unittest.TestCase):
    """Check 1, an output with no value: skipped on the recorded side, reported on the other."""

    def test_output_never_written_in_the_recording_is_skipped(self):
        self.assertIsNone(diff_output_traces(_document({"O": 1}, []), WRITTEN_ONE, ["O"]))

    def test_output_never_written_in_the_simulation_is_reported(self):
        self.assertEqual(
            diff_output_traces(WRITTEN_ZERO, _document({"O": 1}, []), ["O"]),
            Divergence(0, "O", "0", "<no value>"),
        )

    def test_value_written_at_time_zero_is_compared_at_time_zero(self):
        self.assertEqual(diff_output_traces(WRITTEN_ONE, WRITTEN_ZERO, ["O"]), Divergence(0, "O", "1", "0"))

    def test_unknown_value_is_compared_as_a_value(self):
        self.assertIsNone(diff_output_traces(WRITTEN_X, WRITTEN_X, ["O"]))
        self.assertEqual(diff_output_traces(WRITTEN_X, WRITTEN_ZERO, ["O"]), Divergence(0, "O", "x", "0"))


class GeneratedTracesTest(unittest.TestCase):
    """Check 2: the seeded corpus gives the reference's first divergence, and reaches each kind."""

    def test_every_pair_agrees_with_the_reference(self):
        for seed in range(CORPUS_SEEDS):
            recorded, simulated, names = _generated_pair(random.Random(seed))
            self.assertEqual(
                diff_output_traces(recorded, simulated, names),
                _reference_first_divergence(recorded, simulated, names),
                f"seed {seed}",
            )

    def test_corpus_reaches_each_kind_of_verdict(self):
        kinds: Counter[str] = Counter()
        for seed in range(CORPUS_SEEDS):
            recorded, simulated, names = _generated_pair(random.Random(seed))
            d = _reference_first_divergence(recorded, simulated, names)
            if d is None:
                kinds["matching traces"] += 1
                continue
            written = [t for doc in (recorded, simulated) for t, _v in doc.signal_history(d.signal)]
            for kind, reached in (
                ("unwritten simulated output", d.actual == "<no value>"),
                ("multi-bit value", len(d.expected) > 1 or len(d.actual) > 1),
                ("scoped output", "." in d.signal),
                ("repeated timestamp", written.count(d.time) > 1),
            ):
                kinds[kind] += int(reached)
        for kind, least in (
            ("matching traces", 50),
            ("unwritten simulated output", 50),
            ("multi-bit value", 100),
            ("scoped output", 25),
            ("repeated timestamp", 25),
        ):
            self.assertGreaterEqual(kinds[kind], least, kind)


class HistoryCountTest(unittest.TestCase):
    """Check 3: one history per output per document, however many the timestamps."""

    def test_two_histories_per_document_over_2000_timestamps(self):
        recorded, simulated = _counting_traces()
        self.assertIsNone(diff_output_traces(recorded, simulated, TWO_OUTPUTS))
        self.assertEqual(
            (recorded.history_calls, simulated.history_calls, recorded.value_calls, simulated.value_calls),
            (2, 2, 0, 0),
        )


class HistoryCountControlTest(unittest.TestCase):
    """Check 4: the counter sees the reference's per-lookup rebuild — the pre-#252 shape."""

    def test_reference_builds_two_histories_per_output_per_timestamp(self):
        recorded, simulated = _counting_traces()
        self.assertIsNone(_reference_first_divergence(recorded, simulated, TWO_OUTPUTS))
        self.assertEqual(recorded.history_calls + simulated.history_calls, 2 * len(TWO_OUTPUTS) * (1 + TIMESTAMPS))


def main() -> int:
    print("== tools/sim trace-diff self-test: held-value rules + one history per output ==")
    suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    passed = result.wasSuccessful()
    print(f"\nSELF-TEST {'PASS' if passed else 'FAIL'} "
          f"({result.testsRun} tests, {len(result.failures) + len(result.errors)} not passed)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
