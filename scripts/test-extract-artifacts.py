"""Exercise tools/test-extract publication without extracting either CI layout again."""

import contextlib
import io
import runpy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"


class ExtractArtifactsTest(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.main = runpy.run_path(str(ROOT / "tools/test-extract"))["main"]
        # CI runs the real layout-independent checks in the puzzle regression.
        # Stub them here so the default-mode tests can exercise publication in
        # isolation and the smoke-only test can assert they were never called.
        self.layout_independent_checks = {
            name: Mock(name=name)
            for name in (
                "test_well_formed_rotation_and_naming",
                "test_conb_hi_lo_ports_are_outputs",
                "test_unconnected_pin_is_hard_error",
                "test_spurious_supply_short_is_hard_error",
                "test_gather_regions_resolves_layer_indices_once",
                "test_island_index_keyed_by_polygon",
                "test_placements_classified_once",
                "test_contacted_internal_pads",
                "test_joined_pad_labels",
                "test_met1_pin_to_poly",
                "test_cli_open_failures",
            )
        }
        # Replay the two extractor outputs at the subprocess boundary. The smoke
        # assertions, result tracker and file publication run as in the CLI.
        self.enterContext(patch.dict(self.main.__globals__, {
            "WARMUP_GDS": str(EVIDENCE / "warmup-netlist.json"),
            "PUZZLE_GDS": str(EVIDENCE / "puzzle-netlist.json"),
            "WARMUP_NETLIST": str(EVIDENCE / "warmup-extracted.v"),
            "_run": self.replay,
            **self.layout_independent_checks,
            # The Run 5 pad-join checks read puzzle.gds and extract again in
            # process, past the boundary replayed here, so they need the layout
            # this stand-in is not.
            "test_pad_join_on_layout": lambda doc: None,
        }))

    def replay(self, cmd):
        if Path(cmd[1]).name == "compare":
            return 0, "EQUIVALENT", ""
        self.assertEqual(Path(cmd[1]).name, "extract")
        fixture = Path(cmd[2])
        shutil.copyfile(fixture, cmd[cmd.index("--json") + 1])
        layout = fixture.name.split("-")[0]
        shutil.copyfile(EVIDENCE / f"{layout}-extracted.v", cmd[cmd.index("-o") + 1])
        return 0, "", ""

    def invoke(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = self.main(list(map(str, args)))
        return status, output.getvalue()

    def check_late_failure_preserves_file(self, layout):
        dest = self.scratch / f"{layout}.v"
        original = b"previous output\x00\xff"
        dest.write_bytes(original)
        check = self.main.__globals__["check"]

        def fail_cli_check():
            check("late CLI check", False)

        self.layout_independent_checks["test_cli_open_failures"].side_effect = fail_cli_check
        status, log = self.invoke(f"--{layout}-verilog", dest)
        self.assertEqual(status, 1, log)
        self.assertIn("FAIL   late CLI check", log)
        self.assertIn("1 failed, 0 skipped", log)
        self.assertEqual(dest.read_bytes(), original)

    def test_late_failure_preserves_warmup_file(self):
        self.check_late_failure_preserves_file("warmup")

    def test_late_failure_preserves_puzzle_file(self):
        self.check_late_failure_preserves_file("puzzle")

    def check_success_publishes_file(self, layout):
        dest = self.scratch / f"{layout}.v"
        status, log = self.invoke(f"--{layout}-verilog", dest)
        self.assertEqual(status, 0, log)
        self.assertEqual(dest.read_bytes(), (EVIDENCE / f"{layout}-extracted.v").read_bytes())

    def test_success_publishes_warmup_file(self):
        self.check_success_publishes_file("warmup")

    def test_success_publishes_puzzle_file(self):
        self.check_success_publishes_file("puzzle")

    def test_combined_artifact_flags_preserve_existing_files(self):
        warmup, puzzle = self.scratch / "warmup.v", self.scratch / "puzzle.v"
        for puzzle_arg in (warmup, puzzle, "", self.scratch / ("a" * 256)):
            with self.subTest(puzzle_arg=puzzle_arg):
                warmup.write_bytes(b"old warmup\x00")
                puzzle.write_bytes(b"old puzzle\xff")
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as exc:
                    self.invoke("--warmup-verilog", warmup, "--puzzle-verilog", puzzle_arg)
                self.assertEqual(exc.exception.code, 2)
                self.assertIn(
                    "--puzzle-verilog: not allowed with argument --warmup-verilog",
                    stderr.getvalue(),
                )
                self.assertEqual(warmup.read_bytes(), b"old warmup\x00")
                self.assertEqual(puzzle.read_bytes(), b"old puzzle\xff")

    def test_directory_is_rejected_at_the_requested_path(self):
        dest = self.scratch / "warmup.v"
        dest.mkdir()
        status, log = self.invoke("--layout", "warmup", "--warmup-verilog", dest)
        self.assertEqual(status, 1, log)
        self.assertIn(str(dest), log)
        self.assertEqual(list(dest.iterdir()), [])

    def test_smoke_only_publishes_warmup_file_without_layout_independent_checks(self):
        dest = self.scratch / "warmup.v"
        status, log = self.invoke("--layout", "warmup", "--smoke-only", "--warmup-verilog", dest)
        self.assertEqual(status, 0, log)
        self.assertIn("4 passed, 0 failed, 0 skipped", log)
        self.assertEqual(dest.read_bytes(), (EVIDENCE / "warmup-extracted.v").read_bytes())
        for check in self.layout_independent_checks.values():
            check.assert_not_called()

    def test_smoke_only_failed_equivalence_preserves_warmup_file(self):
        dest = self.scratch / "warmup.v"
        original = b"previous output\x00\xff"
        dest.write_bytes(original)

        def reject(cmd):
            if Path(cmd[1]).name == "compare":
                return 1, "NOT EQUIVALENT", ""
            return self.replay(cmd)

        with patch.dict(self.main.__globals__, _run=reject):
            status, log = self.invoke("--layout", "warmup", "--smoke-only", "--warmup-verilog", dest)
        self.assertEqual(status, 1, log)
        self.assertIn("FAIL   warmup: tools/compare reports EQUIVALENT", log)
        self.assertEqual(dest.read_bytes(), original)


if __name__ == "__main__":
    # Resolve KLayout before runpy temporarily makes tools/test-extract argv[0].
    sys.path.insert(0, str(ROOT / "tools"))
    from klayout_env import KlayoutResolutionError, ensure_klayout

    try:
        ensure_klayout()
    except KlayoutResolutionError as exc:
        sys.exit(f"{Path(__file__).name}: {exc}")
    unittest.main()
