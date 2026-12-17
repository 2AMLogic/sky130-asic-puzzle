#!/usr/bin/env bash
# Run `klt lvs` on the warm-up layout against its published gate-level netlists
# (issue #47). Third-party layout + published ground truth: the case no other
# canary can test, because their layouts come out of klt itself.
#
#   puzzle/warmup/04_final.gds --klt extract (--abstract-cells)--> build/warmup-klt-lvs.spice
#   build/warmup-klt-lvs.spice --klt lvs--> puzzle/warmup/01_netlist.v                 (signal-only)
#   build/warmup-klt-lvs.spice --klt lvs--> puzzle/warmup/02_netlist_with_power_rails.v (PG pins)
#
# With no arguments, rewrites evidence/warmup-klt-lvs-{01,02}.json with the
# klt lvs envelopes (reference-side net/instance names elided). Each report is
# staged privately under build/ by scripts/lib/klt-lvs-report.sh and atomically
# installed after summarisation and elision, so a request that produces no
# report leaves the committed envelope untouched (issue #253). The
# pinned verdicts live separately in evidence/warmup-klt-lvs-expected.json.
# `--check-only` re-extracts and runs the cheap `klt lvs --check` on the
# COMMITTED envelopes without rewriting them (CI, #159).
# Re-recording needs a klt carrying the klayout-tools#5631 fix (post-0.9.2):
# puzzle/ is a git clone, and klt 0.9.2 records the reference path relative to it
# (`warmup/01_netlist.v`), which --check then cannot resolve from this repo's
# root -- see evidence/warmup-klt-lvs.md, Run 3. The extracted netlist stays in build/
# (gitignored): it is derived from a file that carries no license (CLAUDE.md §3).
# Never reads puzzle/puzzle.gds.
#
# Needs a sky130 PDK. Set PDK_ROOT to one, or have it under ~/.ciel. klt lvs has
# no --pdk CLI flag, but its request carries `reference.pdk`/`reference.pdk_root`
# (documented since before Run 1, and what klayout-tools#3748's fix points at in
# its error text), so the variant is named in the request rather than exported.
# $PDK here is only this script's own default, passed explicitly to the two
# commands that take it. A missing PDK is a hard error: this never silently skips.
#
# `klt extract --abstract-cells` is given the PDK's own sky130_fd_sc_hd.lef via
# --abstract-cell-lef: without it the std-cell black boxes carry no VNB pin, and
# the fix for klayout-tools#3749 (which merges the LEF's pins into a labelled
# cell's pin list) never engages. See evidence/warmup-klt-lvs.md, Run 2.
#
# In recording mode, exit 0 means the runs completed AND both verdicts equal
# the pins in evidence/warmup-klt-lvs-expected.json (#158): 01 match, 02 the recorded
# tool-side mismatch of klayout-tools#5632. tools/lvs-verdict -- PDK-free,
# self-tested by tools/test-lvs-verdict -- compares both envelopes after both
# references have run, so one run reports both verdicts, and names any moved
# value with its direction. Any move fails, including 02 turning into a match:
# that is a stale pin to promote after the upstream fix, not a pass. Any other
# klt exit -- its clean error (1) or a crash -- is a hard error that propagates
# the code with the reference named and leaves that reference's envelope as it
# was.
set -euo pipefail

if (( $# > 0 )) && [[ $# != 1 || $1 != --check-only ]]; then
  printf 'Usage: %s [--check-only]\n' "${0##*/}" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

TOP="adder_demo"
WARMUP="puzzle/warmup"
BUILD="build"
LAYOUT_NETLIST="$BUILD/warmup-klt-lvs.spice"
PDK="${PDK:-sky130A}"

# Shared klt/PDK/LEF preamble (scripts/lib/klt-lvs-preamble.sh): sets
# PDK_JSON, LIBS_REF and CELL_LEF, exiting 2 with this prefix on any missing
# prerequisite. Sourced, so the variables land in this script's scope.
source scripts/lib/klt-lvs-preamble.sh 'warmup-klt-lvs'

# Shared `klt lvs` report runner (scripts/lib/klt-lvs-report.sh): run_lvs
# stages a report for a verdict exit (0 or 3) and propagates every other
# exit. Sourced, so it reads $LAYOUT_NETLIST, $TOP and $PDK set above.
source scripts/lib/klt-lvs-report.sh 'warmup-klt-lvs'

if [ ! -f "$WARMUP/04_final.gds" ]; then
  ./scripts/fetch-puzzle.sh
fi

mkdir -p "$BUILD" evidence
klt --version

klt extract "$WARMUP/04_final.gds" --deck sky130 --pdk "$PDK" --top "$TOP" \
  --abstract-cells 'sky130_fd_sc_hd__*' --abstract-cell-lef "$CELL_LEF" \
  --def-pins "$WARMUP/03_post_place_and_route.def" \
  -o "$LAYOUT_NETLIST" --format json > "$BUILD/warmup-klt-lvs-extract.json"

if (( $# == 1 )); then
  # `klt lvs --check` exits 0 only on a reproduced report (layout and reference
  # hashes match); any drift is nonzero, which fails the job under set -e.
  for tag in 01 02; do
    klt lvs --check "evidence/warmup-klt-lvs-$tag.json"
  done
  exit 0
fi

record_report() (
  local tag="$1" name="$2"
  local out="evidence/warmup-klt-lvs-$tag.json"
  local staged publish_dir='' redacted rc=0
  staged="$(mktemp "$BUILD/warmup-klt-lvs-$tag.XXXXXX")"
  trap 'rm -f -- "$staged"; [ -z "$publish_dir" ] || rm -rf -- "$publish_dir"' EXIT
  run_lvs "$WARMUP/$name.v" "$staged" "$name" || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "warmup-klt-lvs: nothing installed to $out" >&2
    exit "$rc"
  fi

  # Write the redacted report on the destination filesystem so publication
  # can replace the previous report in a single rename.
  publish_dir="$(mktemp -d evidence/.warmup-klt-lvs.XXXXXX)"
  redacted="$publish_dir/${out##*/}"
  python3 -I - "$staged" > "$redacted" <<'PY'
import json, sys
path = sys.argv[1]
d = json.load(open(path))
# Reference-side identifiers come from an unlicensed upstream netlist
# (CLAUDE.md §3); evidence/warmup-regression.md elides them too. Verdict
# fields and the sha256 inputs `klt lvs --check` reads are left untouched.
d.pop("net_correspondence", None)
for m in d["mismatches"]:
    if isinstance(m.get("instance"), dict) and m["instance"].get("reference"):
        m["instance"]["reference"] = "<elided>"
json.dump(d, sys.stdout, indent=2)
sys.stdout.write("\n")
PY
  mv -f -- "$redacted" "$out"
)

record_report 01 01_netlist
record_report 02 02_netlist_with_power_rails

# Verdict gate (#158): both envelopes exist now, so compare them against the
# pinned expectations before exiting -- a completed run that moved either
# verdict fails, with the moved value and its direction named.
exec "$ROOT/tools/lvs-verdict" evidence/warmup-klt-lvs-expected.json \
  01:evidence/warmup-klt-lvs-01.json 02:evidence/warmup-klt-lvs-02.json
