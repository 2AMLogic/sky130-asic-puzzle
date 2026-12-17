#!/usr/bin/env bash
# The puzzle extraction regression (issue #68). Guards the larger third-party
# layout against a klt pin bump or a tools/extract change.
#
#   puzzle/puzzle.gds --tools/extract--------> build/puzzle-extract.v --compare--> evidence/puzzle-extracted.v
#                     --tools/klt-extract----> build/puzzle-klt.v     --compare--> evidence/puzzle-extracted.v
#
# Runs tools/test-extract first (the self-test for tools/gds_extract.py, issue
# #79) with the puzzle layout. The warm-up regression runs the warm-up
# layout separately.
#
# The tools/extract arrow above is that self-test's own puzzle smoke test
# (issue #235): --puzzle-verilog keeps the Verilog it would otherwise discard,
# so the reference extractor reads puzzle.gds once per run and step 2 compares
# that output. The self-test publishes the staged file after all its checks
# pass. A failed check ends this script before step 2.
#
# --layout puzzle (issue #242) keeps the self-test's synthetic and CLI failure
# checks here and leaves out its warm-up smoke test, which repeated the
# warm-up regression's own extraction and comparison of 04_final.gds. That
# smoke test runs once per CI run, as scripts/warmup-regression.sh step 4,
# which CI runs with --extractor-smoke-only (issue #269): this is the job's
# only run of the extractor's layout-independent checks, so a synthetic or
# CLI failure fails here.
#
# Steps 3 and 4 run tools/test-inventory and tools/test-pins with --layout
# puzzle --smoke-only (issues #238, #243): only the full layout's instance
# counts and the 69-cell zero-unresolved-pins check (issue #10's coverage).
# Their warm-up checks, and the synthetic and CLI failure checks that depend
# on no real layout, run in scripts/warmup-regression.sh instead — once per
# CI job, not once per regression — so a damaged puzzle.gds fails here and
# leaves the warm-up regression green (CLAUDE.md §4). A missing or damaged
# puzzle.gds still fails these steps: the layout --layout names is required.
#
# Also asserts the floating-net invariant with tools/floating-nets -- the
# expected count, FLOATING_NETS below, is passed to both extractor outputs
# explicitly, never left to the tool's standalone default of one. It is zero
# since the reference extractor accounts for contacted internal pads
# (evidence/klt-extract.md, Runs 5 and 6): the net that Runs 1-4 recorded as
# one undriven two-load net is driven after all, through the pad that
# cell-internal poly ties to a31oi_2.A1.
#
# Runs one mutation check (a dropped instance must be rejected). All outputs
# go to build/ (gitignored); nothing derived from puzzle.gds is committed
# (CLAUDE.md §3).
#
# Flags: --no-fetch (do not clone upstream; fail if puzzle/ is missing),
#        --require-klt (a missing klt is a failure, not a skip).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# shellcheck source=scripts/lib/extraction-mutation-check.sh
source "$ROOT/scripts/lib/extraction-mutation-check.sh"

FETCH=1
REQUIRE_KLT=0
for arg in "$@"; do
  case "$arg" in
    --no-fetch) FETCH=0 ;;
    --require-klt) REQUIRE_KLT=1 ;;
    -h|--help) sed -n '2,/^[^#]/{ /^[^#]/d; p; }' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "puzzle-regression: unknown argument $arg" >&2; exit 2 ;;
  esac
done

LAYOUT="$ROOT/puzzle/puzzle.gds"
GOLDEN="$ROOT/evidence/puzzle-extracted.v"
BUILD="$ROOT/build"
# Non-port nets with loads and no driver that each extractor's netlist of
# puzzle.gds must hold. Change it only with the evidence that moved it.
FLOATING_NETS=0
hr() { printf '%s\n' "------------------------------------------------------------"; }

hr; echo "Puzzle extraction regression"; hr

if [ ! -s "$LAYOUT" ]; then
  if [ "$FETCH" -eq 1 ]; then
    "$ROOT/scripts/fetch-puzzle.sh"
  else
    echo "MISSING $LAYOUT — run ./scripts/fetch-puzzle.sh first" >&2
    exit 1
  fi
fi
mkdir -p "$BUILD"

if ! command -v klt >/dev/null 2>&1; then
  if [ "$REQUIRE_KLT" -eq 1 ]; then
    echo "FAILED — --require-klt was given but klt is not on PATH." >&2
    exit 1
  fi
  echo "NOTE — klt is not on PATH; the klt half will be skipped (not a pass)."
fi

echo; echo "1. Extractor self-test (tools/gds_extract.py) -> build/puzzle-extract.v"; hr
# Keep the full-layout assertions and the synthetic extractor error cases in
# this gate. The warm-up regression reads only its own layout.
"$ROOT/tools/test-extract" --layout puzzle --puzzle-verilog "$BUILD/puzzle-extract.v"

echo; echo "2. compare step 1's build/puzzle-extract.v against evidence/puzzle-extracted.v"; hr
"$ROOT/tools/compare" "$BUILD/puzzle-extract.v" "$GOLDEN"
"$ROOT/tools/floating-nets" "$BUILD/puzzle-extract.v" --expect "$FLOATING_NETS"

echo; echo "3. Inventory self-test, full layout only (GDS cell classification)"; hr
"$ROOT/tools/test-inventory" --layout puzzle --smoke-only

echo; echo "4. Pins self-test, full layout only (label-to-shape association)"; hr
"$ROOT/tools/test-pins" --layout puzzle --smoke-only

KLT_RESULT="SKIPPED (klt not on PATH)"
if command -v klt >/dev/null 2>&1; then
  echo; echo "5. klt extract --abstract-cells -> compare against evidence/puzzle-extracted.v"; hr
  echo "klt: $(klt --version)"
  "$ROOT/tools/klt-extract" "$LAYOUT" -o "$BUILD/puzzle-klt.v"
  "$ROOT/tools/compare" "$BUILD/puzzle-klt.v" "$GOLDEN"
  "$ROOT/tools/floating-nets" "$BUILD/puzzle-klt.v" --expect "$FLOATING_NETS"
  KLT_RESULT="PASSED (equivalent to puzzle-extracted.v)"

  echo; echo "6. Mutation check: a dropped instance must be rejected"; hr
  check_extraction_mutation "$BUILD/puzzle-klt.v" "$BUILD/puzzle-klt-mutated.v" "$GOLDEN"
fi

echo; hr
echo "klt cross-check: $KLT_RESULT"
echo "Puzzle regression complete."
