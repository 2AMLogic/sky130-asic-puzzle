"""VCD replay: drive a recorded VCD's inputs into a netlist, diff the outputs.

This is the engine stage 6 of `spec/puzzle.md` needs: replay
`puzzle/example_inputs.vcd` against the extracted puzzle netlist
(`evidence/puzzle-extracted.v`). It is deliberately netlist-agnostic: nothing
here encodes the warm-up's shift-register/comparator shape, only "some named
input signals drive some named output signals of some top module."

For puzzle-specific history — the recorded run and its result — see
`evidence/puzzle-replay.md`.

It is self-tested against the warm-up in `tools/sim/selftest_replay.py`,
which needs no recorded VCD of its own — it records one from a directed
warm-up simulation and replays it back, so the reader/testbench/diff path is
exercised end-to-end.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

from tools.sim.icarus import SimResult, compile_and_run
from tools.sim.pdk import ResolvedModels, resolve_sky130_models
from tools.sim.testbench import build_vcd_replay_testbench
from tools.vcd.model import VcdDocument
from tools.vcd.reader import read_vcd


@dataclass(frozen=True)
class Divergence:
    time: int
    signal: str
    expected: str
    actual: str


@dataclass(frozen=True)
class _SignalHistory:
    """One signal's time-ordered changes, split for a binary search.

    `times` is non-decreasing, and equal times keep document order, so the
    entry a right-biased search lands on is the last event at a repeated
    timestamp — the value `VcdDocument.value_at` walks forward to.
    """

    times: list[int]
    values: list[str]

    @classmethod
    def of(cls, doc: VcdDocument, name: str) -> _SignalHistory:
        """Read `name`'s history from `doc` once."""
        history = doc.signal_history(name)
        return cls(times=[t for t, _v in history], values=[v for _t, v in history])

    def value_at(self, t: int) -> str | None:
        """Held value at `t`: the last change at or before it, or None."""
        i = bisect_right(self.times, t) - 1
        return None if i < 0 else self.values[i]


@dataclass(frozen=True)
class ReplayResult:
    ok: bool
    compared_through: int
    first_divergence: Divergence | None
    models: ResolvedModels
    sources: list[Path]
    sim: SimResult
    simulated_vcd_path: Path | None
    recorded: VcdDocument | None = None
    simulated: VcdDocument | None = None


def diff_output_traces(
    recorded: VcdDocument,
    simulated: VcdDocument,
    output_names: list[str],
) -> Divergence | None:
    """Return the first (time, signal, expected, actual) divergence, or None.

    Compares at every timestamp where either trace changes any output
    signal, using held-value ("last change at or before t") semantics —
    the same semantics a waveform viewer uses — rather than requiring
    identical change timestamps.

    Each output's history is read from its document once per call; the
    change times and the held values both come from that one copy.
    """
    end = recorded.end_time()
    outputs = [
        (name, _SignalHistory.of(recorded, name), _SignalHistory.of(simulated, name))
        for name in output_names
    ]

    change_times: set[int] = {0}
    for _name, expected, actual in outputs:
        change_times.update(t for t in expected.times if t <= end)
        change_times.update(t for t in actual.times if t <= end)

    for t in sorted(change_times):
        for name, expected, actual in outputs:
            expected_value = expected.value_at(t)
            actual_value = actual.value_at(t)
            if expected_value is None:
                continue
            if actual_value is None or actual_value != expected_value:
                return Divergence(
                    time=t,
                    signal=name,
                    expected=expected_value or "?",
                    actual=actual_value or "<no value>",
                )
    return None


def run_vcd_replay(
    netlist_files: list[Path],
    recorded_vcd_path: Path,
    *,
    top: str,
    port_map: dict[str, str | list[str]],
    input_names: list[str],
    output_names: list[str],
    work_dir: Path | None = None,
    margin: int = 1000,
) -> ReplayResult:
    models = resolve_sky130_models()
    recorded = read_vcd(recorded_vcd_path)

    if work_dir is None:
        work_dir = Path.cwd() / ".sim-work" / "replay"
    work_dir.mkdir(parents=True, exist_ok=True)
    # Absolute: `$dumpfile()` is written into the generated testbench, and
    # icarus.compile_and_run runs vvp with cwd=work_dir — a relative
    # dump_path here would be re-interpreted relative to work_dir *again*
    # (the same class of bug icarus.py's compiled_path fix addresses).
    work_dir = work_dir.resolve()

    dump_path = work_dir / "sim_out.vcd"
    tb_source = build_vcd_replay_testbench(
        top=top,
        port_map=port_map,
        input_names=input_names,
        output_names=output_names,
        recorded=recorded,
        dump_path=str(dump_path),
        margin=margin,
    )
    tb_path = work_dir / "tb_replay.v"
    tb_path.write_text(tb_source)

    sources = [tb_path, *netlist_files, *models.model_files()]
    sim = compile_and_run(sources, work_dir=work_dir)

    if not sim.compiled or not sim.ran or not dump_path.exists():
        return ReplayResult(
            ok=False,
            compared_through=0,
            first_divergence=None,
            models=models,
            sources=sources,
            sim=sim,
            simulated_vcd_path=dump_path if dump_path.exists() else None,
            recorded=recorded,
        )

    simulated = read_vcd(dump_path)
    divergence = diff_output_traces(recorded, simulated, output_names)

    return ReplayResult(
        ok=divergence is None,
        compared_through=recorded.end_time(),
        first_divergence=divergence,
        models=models,
        sources=sources,
        sim=sim,
        simulated_vcd_path=dump_path,
        recorded=recorded,
        simulated=simulated,
    )
