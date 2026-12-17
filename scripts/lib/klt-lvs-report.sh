# shellcheck shell=bash
# Shared `klt lvs` report runner for the klt-lvs recording scripts
# (issue #253). Source it, never execute it:
#
#   source scripts/lib/klt-lvs-report.sh 'warmup-klt-lvs'
#   run_lvs <reference-path> <envelope-path> <label>
#
# The argument is the calling script's message prefix (the convention of
# klt-lvs-preamble.sh), kept in LVS_CALLER for the diagnostic run_lvs prints
# when it is called. Requires $LAYOUT_NETLIST, $TOP and $PDK in the caller's
# scope -- sourced, so it reads them there -- and runs under the caller's
# `set -euo pipefail`.
#
# <envelope-path> is where the report is STAGED. The path is the caller's,
# and it must belong to that run alone: run_lvs truncates it before klt
# answers, a failed request included, so a fixed path shared by every run
# lets a failed run empty another run's validated report (#301). Take it
# from mktemp. Stage under build/ and install into evidence/ only once
# run_lvs has returned 0 and you have post-processed it (the warm-up elides
# reference-side names), or stage under evidence/ itself when the report is
# published as written, so that installation is a rename (the puzzle; its
# reference is this repo's own). `klt lvs --help` documents the contract: 0
# is a verdict, 3 is a mismatch verdict, and anything else -- the clean error
# of exit 1, which puts an {"error": ...} envelope on stderr and nothing on
# stdout, or a crash -- produced no report to keep. So run_lvs returns 0
# only for the two verdict exits, after summarising the staged report on
# stdout, and propagates every other exit with the reference named; a caller
# that honours the nonzero return leaves its committed envelope as it was.
# The warm-up once accepted `rc <= 3`, which let an exit-1 error envelope
# through to be parsed as a report.
#
# The request goes in on stdin so every path is relative to the repo root, the
# same base `klt lvs --check` resolves them against when re-run from there.
#
# Lives under scripts/lib/ for the same reason as klt-lvs-preamble.sh (#123):
# scripts/lint.sh's `-maxdepth 1` executable check must not demand the +x bit
# a sourced file deliberately does not carry.

LVS_CALLER="${1:?usage: source scripts/lib/klt-lvs-report.sh <message-prefix>}"

run_lvs() {  # run_lvs <reference-path> <envelope-path> <label>
  local ref="$1" out="$2" label="$3" rc=0
  klt lvs - --format json > "$out" <<JSON || rc=$?
{"layout": {"netlist": "$LAYOUT_NETLIST", "top": "$TOP"},
 "reference": {"netlist": "$ref", "top": "$TOP",
               "form": "gate-level-verilog", "library": "sky130_fd_sc_hd",
               "pdk": "$PDK"}}
JSON
  if [ "$rc" -ne 0 ] && [ "$rc" -ne 3 ]; then
    echo "$LVS_CALLER: klt lvs produced no report (rc=$rc) for reference $ref -- see its error above" >&2
    return "$rc"
  fi
  python3 -I - "$out" "$label" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
pc, bv = d["power_connectivity"], d["body_verification"]
print(f"{sys.argv[2]}: status={d['status']} power_connectivity={pc['status']} "
      f"body_verification={bv['status']} mismatches={d['mismatch_count']}")
PY
}
