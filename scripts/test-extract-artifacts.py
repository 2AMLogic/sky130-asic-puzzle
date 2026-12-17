"""Exercise tools/test-extract publication without extracting either CI layout again."""

import contextlib
import io
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"


class ExtractArtifactsTest(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.main = runpy.run_path(str(ROOT / "tools/test-extract"))["main"]
        # Replay the two extractor outputs at the subprocess boundary. The smoke
        # assertions, result tracker and file publication run as in the CLI.
        self.enterContext(patch.dict(self.main.__globals__, {
            "WARMUP_GDS": str(EVIDENCE / "warmup-netlist.json"),
            "PUZZLE_GDS": str(EVIDENCE / "puzzle-netlist.json"),
            "WARMUP_NETLIST": str(EVIDENCE / "warmup-extracted.v"),
            "_run": self.replay,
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

    def test_late_failure_preserves_both_files(self):
        warmup, puzzle = self.scratch / "warmup.v", self.scratch / "puzzle.v"
        warmup.write_bytes(b"old warmup\x00")
        puzzle.write_bytes(b"old puzzle\xff")
        check = self.main.__globals__["check"]

        def fail_cli_check():
            check("late CLI check", False)

        with patch.dict(self.main.__globals__, test_cli_open_failures=fail_cli_check):
            status, log = self.invoke("--warmup-verilog", warmup, "--puzzle-verilog", puzzle)
        self.assertEqual(status, 1, log)
        self.assertIn("FAIL   late CLI check", log)
        self.assertIn("1 failed, 0 skipped", log)
        self.assertEqual(warmup.read_bytes(), b"old warmup\x00")
        self.assertEqual(puzzle.read_bytes(), b"old puzzle\xff")

    def test_success_publishes_both_files(self):
        warmup, puzzle = self.scratch / "warmup.v", self.scratch / "puzzle.v"
        status, log = self.invoke("--warmup-verilog", warmup, "--puzzle-verilog", puzzle)
        self.assertEqual(status, 0, log)
        self.assertEqual(warmup.read_bytes(), (EVIDENCE / "warmup-extracted.v").read_bytes())
        self.assertEqual(puzzle.read_bytes(), (EVIDENCE / "puzzle-extracted.v").read_bytes())

    def test_directory_is_rejected_at_the_requested_path(self):
        dest = self.scratch / "warmup.v"
        dest.mkdir()
        status, log = self.invoke("--layout", "warmup", "--warmup-verilog", dest)
        self.assertEqual(status, 1, log)
        self.assertIn(str(dest), log)
        self.assertEqual(list(dest.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
