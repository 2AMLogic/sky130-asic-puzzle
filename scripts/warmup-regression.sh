#!/usr/bin/env bash
# The warm-up regression: the primary deliverable of this repo (CLAUDE.md §4,
# spec/puzzle.md stage 4). It is warm-up ONLY.
#
#   puzzle/warmup/04_final.gds --extract--> gate-level netlist
#                              --compare--> puzzle/warmup/01_netlist.v
#
# Ground truth is published, so pass/fail needs no judgement. This script
# deliberately never reads puzzle/puzzle.gds: the puzzle layout has its own
# regression, scripts/puzzle-regression.sh (issue #68), so the warm-up stays
# green independently of it (CLAUDE.md §4).
#
# (A fourth, optional half — the `klt extract` cross-check, step 5 — runs only
# when `klt` is on PATH; see issue #46. CI passes `--require-klt`, which turns
# a missing `klt` into a failure instead of a skip; see issue #63.)
#
# Three halves, all running:
#
#   1. The comparator's own correctness — tools/test-compare, which renames
#      01_netlist.v and checks that the comparator says "equivalent", then
#      damages it three ways and checks that the comparator says "not
#      equivalent" AND localises the damage.
#   2. The inventory/pins layer's own correctness — tools/test-inventory and
#      tools/test-pins (issue #10), covering GDS cell classification and
#      label-to-shape pin association. Both run with --layout warmup (issue
#      #238): their synthetic, warm-up and CLI failure checks run here, and
#      their full-layout (puzzle.gds) assertions run in
#      scripts/puzzle-regression.sh, so a damaged puzzle.gds cannot redden
#      the warm-up. With no argument (npm test) each self-test does both.
#      Inventory and pins run their synthetic and CLI checks here once. The
#      puzzle regression selects their real-layout checks with --smoke-only.
#   3. The end-to-end gate — tools/test-extract's warm-up smoke test (step 4,
#      issue #242). It extracts 04_final.gds with tools/extract once, checks
#      the exact cell histogram and port set, and feeds its output straight
#      into tools/compare against 01_netlist.v. A missing or broken extractor
#      is a hard failure, and so is a missing warm-up file or klayout: the
#      smoke test publishes the Verilog it staged to build/warmup-extracted.v
#      only once those checks pass, so a run that cannot produce it fails
#      instead of skipping, and a failed check leaves an existing file there
#      untouched. The puzzle regression runs the same self-test with its
#      warm-up half left out (--layout puzzle), so CI extracts and compares
#      the warm-up once, here. By default the self-test also runs the
#      extractor's five synthetic cases and two CLI GDS-open failure probes,
#      which depend on no real layout and which the puzzle regression's run
#      keeps. --extractor-smoke-only (issue #269) adds --smoke-only, so step
#      4 is the warm-up smoke test alone (4 checks, not 22) and a synthetic
#      or CLI failure reddens the puzzle regression instead; CI passes it,
#      and with no argument this step is unchanged.
#
# Extraction output is written to build/ (gitignored) and never committed: it is
# a derived representation of an upstream file that carries no license
# (CLAUDE.md §3), so it does not belong in git any more than the GDS does.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# shellcheck source=scripts/lib/extraction-mutation-check.sh
source "$ROOT/scripts/lib/extraction-mutation-check.sh"

FETCH=1
REQUIRE_KLT=0
EXTRACTOR_SMOKE_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --no-fetch) FETCH=0 ;;
    --require-klt) REQUIRE_KLT=1 ;;
    --extractor-smoke-only) EXTRACTOR_SMOKE_ONLY=1 ;;
    -h|--help)
      sed -n '2,/^[^#]/{ /^[^#]/d; p; }' "${BASH_SOURCE[0]}"
      exit 0
      ;;
    *) echo "warmup-regression: unknown argument $arg" >&2; exit 2 ;;
  esac
done

WARMUP_DIR="$ROOT/puzzle/warmup"
GOLDEN="$WARMUP_DIR/01_netlist.v"
LAYOUT="$WARMUP_DIR/04_final.gds"
BUILD="$ROOT/build"
EXTRACTED="$BUILD/warmup-extracted.v"

hr() { printf '%s\n' "------------------------------------------------------------"; }

hr
echo "Warm-up regression (warm-up files only; see puzzle-regression.sh for puzzle.gds)"
hr

if [ ! -f "$GOLDEN" ]; then
  if [ "$FETCH" -eq 1 ]; then
    echo "puzzle/warmup/ is missing — fetching upstream files"
    "$ROOT/scripts/fetch-puzzle.sh"
  else
    echo "MISSING $GOLDEN — run ./scripts/fetch-puzzle.sh first" >&2
    exit 1
  fi
fi

echo
echo "1. Comparator self-test and mutation suite"
hr
"$ROOT/tools/test-compare"

echo
echo "2. Inventory self-test (GDS cell classification; warm-up layout only)"
hr
"$ROOT/tools/test-inventory" --layout warmup

echo
echo "3. Pins self-test (label-to-shape association; warm-up layout only)"
hr
"$ROOT/tools/test-pins" --layout warmup

echo
echo "4. End-to-end: 04_final.gds -> extract -> compare against 01_netlist.v"
hr
mkdir -p "$BUILD"
# Issue #242. Before, this step ran tools/extract and tools/compare itself
# and the puzzle regression's extractor self-test repeated both. The smoke
# test prints the comparator's report, and --warmup-verilog publishes its
# staged Verilog to $EXTRACTED after all checks pass, the CLI checks
# included unless --extractor-smoke-only left them out (issue #269). The
# artifact request requires both warm-up files and klayout.
EXTRACT_ARGS=(--layout warmup --warmup-verilog "$EXTRACTED")
if [ "$EXTRACTOR_SMOKE_ONLY" -eq 1 ]; then
  EXTRACT_ARGS+=(--smoke-only)
fi
echo "running: tools/test-extract ${EXTRACT_ARGS[*]}"
"$ROOT/tools/test-extract" "${EXTRACT_ARGS[@]}"
if [[ ! -f "$EXTRACTED" || ! -s "$EXTRACTED" ]]; then
  echo "FAILED — expected a nonempty Verilog file at $EXTRACTED." >&2
  exit 1
fi

echo
echo "5. Second extractor: 04_final.gds -> klt extract --abstract-cells -> compare"
hr
# Issue #46. `klt` is optional here: absent, this step prints SKIPPED and is NOT
# counted as a pass; present, a non-equivalent result fails the regression.
# With --require-klt (CI), absent klt is a failure.
"$ROOT/tools/test-klt-extract"
KLT_NETLIST="$BUILD/warmup-klt.v"
KLT_RESULT="SKIPPED (klt not on PATH)"
if ! command -v klt >/dev/null 2>&1; then
  if [ "$REQUIRE_KLT" -eq 1 ]; then
    echo "FAILED — --require-klt was given but klt is not on PATH." >&2
    exit 1
  fi
  echo "SKIPPED — klt is not on PATH; the klt cross-check did not run (not a pass)."
else
  mkdir -p "$BUILD"
  echo "klt: $(klt --version)"
  "$ROOT/tools/klt-extract" "$LAYOUT" -o "$KLT_NETLIST"
  echo "running: tools/compare $KLT_NETLIST $GOLDEN"
  "$ROOT/tools/compare" "$KLT_NETLIST" "$GOLDEN"
  KLT_RESULT="PASSED (equivalent to 01_netlist.v)"
  # Mutation check: the step must be able to fail. Drop one signal instance from
  # the converted netlist and require the comparator to reject it (exit 1).
  check_extraction_mutation "$KLT_NETLIST" "$BUILD/warmup-klt-mutated.v" "$GOLDEN"
fi
echo "klt cross-check: $KLT_RESULT"

echo
hr
echo "Warm-up regression complete."
