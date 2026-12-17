#!/usr/bin/env bash
# Self-test for the shared `klt lvs` report runner
# (scripts/lib/klt-lvs-report.sh, issue #253) and the two recording scripts
# that stage through it, scripts/warmup-klt-lvs.sh and
# scripts/puzzle-klt-lvs.sh.
#
# A klt double answers each `klt lvs` request from a case directory, keyed by
# the reference netlist's basename without its .v: exit-<ref> is the exit
# status and report-<ref> the report to write. No report configured is the
# shape of a clean error, whose {"error": ...} envelope goes to stderr and
# leaves stdout empty -- evidence/puzzle-klt-lvs.md, "Stage 2". Every case
# runs the real script over a scratch repo whose evidence/ holds copies of the
# committed envelopes, so "left untouched" is cmp against the bytes the run
# started with, and whose tools/lvs-verdict is a double that records being
# reached. No PDK, no klt and no puzzle/ files required.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# The PATH and verdict doubles must be executable even when /tmp is noexec.
mkdir -p build
scratch="$(mktemp -d "$ROOT/build/klt-lvs-report-test.XXXXXX")"
trap 'rm -rf "$scratch"' EXIT

fail=0
pass() { printf '  ok    %s\n' "$1"; }
err() { printf '  FAIL  %s\n' "$1" >&2; fail=1; }

# ---- Scratch repo: the scripts under test, prior evidence, two doubles ------
repo="$scratch/repo"
pdk="$scratch/pdk"
case_dir="$scratch/case"
mkdir -p "$repo/scripts/lib" "$repo/tools" "$repo/evidence" "$repo/puzzle/warmup" \
  "$scratch/bin" "$pdk/sky130_fd_sc_hd/lef"
cp scripts/warmup-klt-lvs.sh scripts/puzzle-klt-lvs.sh "$repo/scripts/"
cp scripts/lib/*.sh "$repo/scripts/lib/"
# The committed envelopes are the "prior" evidence every case starts from;
# new_case restores them before each case so `intact` is always a comparison
# against the committed bytes, whatever an earlier case installed.
committed=(evidence/warmup-klt-lvs-01.json evidence/warmup-klt-lvs-02.json
  evidence/puzzle-klt-lvs-01.json)
cp "${committed[@]}" evidence/puzzle-extracted.v "$repo/evidence/"
evidence_files="$(ls -A "$repo/evidence")"
# Both scripts fetch puzzle/ when their layout is absent; empty markers spare
# the fetch. The preamble only tests the std-cell LEF with -f.
: > "$repo/puzzle/warmup/04_final.gds"
: > "$repo/puzzle/puzzle.gds"
: > "$pdk/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef"

# The verdict gate both scripts exec last: records its arguments and passes.
cat > "$repo/tools/lvs-verdict" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$@" > "$KLT_DOUBLE/gate-args"
EOF
chmod +x "$repo/tools/lvs-verdict"

cat > "$scratch/bin/klt" <<'EOF'
#!/usr/bin/env bash
# klt double, configured by $KLT_DOUBLE. `lvs -` logs the request on stdin to
# requests.log, then for a reference netlist <ref> writes report-<ref> to
# stdout and exits with exit-<ref>; with no report configured it writes an
# error envelope to stderr, as a clean exit-1 refusal does.
set -euo pipefail
case "$1" in
  --version) echo "klt double" ;;
  pdk) printf '{"assets": {"libs_ref": "%s"}}\n' "$KLT_DOUBLE_PDK" ;;
  extract)
    printf '{"status": "extracted", "net_count": 1, "pin_count": 1, "device_count": 0,'
    printf ' "abstracted_cells": [{"instance_count": 1}], "nets": [{"name": "A", "pin": true}]}\n'
    ;;
  lvs)
    if [ "${2:-}" = --check ]; then echo "[OK] $3"; exit 0; fi
    request="$(cat)"
    printf '%s\n' "$request" >>"$KLT_DOUBLE/requests.log"
    ref="$(printf '%s' "$request" \
      | python3 -I -c 'import json, sys; print(json.load(sys.stdin)["reference"]["netlist"])')"
    base="${ref##*/}"
    base="${base%.v}"
    if [ -f "$KLT_DOUBLE/report-$base" ]; then
      cat "$KLT_DOUBLE/report-$base"
    else
      echo '{"error": {"message": "could not convert the reference netlist"}}' >&2
    fi
    exit "$(cat "$KLT_DOUBLE/exit-$base")"
    ;;
  *) echo "klt double: unexpected arguments: $*" >&2; exit 99 ;;
esac
EOF
chmod +x "$scratch/bin/klt"

# Canned reports: the fields the runner summarises, the fields the warm-up
# elides, and a SECRET marker on the reference side for the assertions.
cat > "$scratch/match.json" <<'EOF'
{"status": "match", "mismatch_count": 1, "error_count": 0,
 "power_connectivity": {"status": "match"}, "body_verification": {"status": "match"},
 "net_correspondence": [{"layout": "NET_0001", "reference": "SECRET_NET"}],
 "mismatches": [{"category": "topology.power_only_pruned", "severity": "warning",
                 "instance": {"layout": "INST_1", "reference": "SECRET_INSTANCE"}}],
 "environment": {"layout_sha256": "aa", "reference_sha256": "bb"}}
EOF
cat > "$scratch/mismatch.json" <<'EOF'
{"status": "mismatch", "mismatch_count": 30, "error_count": 28,
 "power_connectivity": {"status": "mismatch"}, "body_verification": {"status": "match"},
 "net_correspondence": [{"layout": "NET_0001", "reference": "SECRET_NET"}],
 "mismatches": [{"category": "net.merged", "severity": "error",
                 "instance": {"layout": "INST_1", "reference": "SECRET_INSTANCE"}}],
 "environment": {"layout_sha256": "aa", "reference_sha256": "bb"}}
EOF

# answer <reference-stem> <exit> [<report>]: what the double returns for a
# request against that reference.
answer() {
  printf '%s' "$2" > "$case_dir/exit-$1"
  if [ "$#" -ge 3 ]; then cp "$3" "$case_dir/report-$1"; fi
}

# invoke_script <script> [<arg>...]: run from outside the scratch repo.
invoke_script() (
  local script="$1"
  shift
  cd "$scratch" || exit
  export PATH="$scratch/bin:$PATH" KLT_DOUBLE="$case_dir" KLT_DOUBLE_PDK="$pdk" PDK=sky130A
  bash "$repo/scripts/$script" "$@"
)

# run_script <script> [<arg>...]: sets CASE_RC, CASE_OUT and CASE_ERR.
run_script() {
  local rc=0
  invoke_script "$@" >"$scratch/out" 2>"$scratch/err" || rc=$?
  CASE_RC=$rc
  CASE_OUT="$(cat "$scratch/out")"
  CASE_ERR="$(cat "$scratch/err")"
}

# new_case: a fresh case directory and pristine evidence/ in the scratch repo,
# so `intact` is always a comparison against the committed bytes, whatever an
# earlier case installed.
new_case() {
  rm -rf -- "$case_dir"
  mkdir -p "$case_dir"
  cp "${committed[@]}" "$repo/evidence/"
}

# intact <envelope>: the scratch repo's copy still matches the committed bytes.
intact() { cmp "$1" "$repo/$1"; }

# evidence_clean: the scratch repo's evidence/ holds exactly the files the
# run started with -- no private staging directory outlived the run.
evidence_clean() { [ "$(ls -A "$repo/evidence")" = "$evidence_files" ]; }

# elided <envelope>: no reference-side identifier survives, while the layout
# side and the hashes `klt lvs --check` reads do.
elided() {
  python3 -I - "$repo/$1" <<'PY'
import json, sys
text = open(sys.argv[1]).read()
d = json.loads(text)
assert "net_correspondence" not in d, "net_correspondence survived"
assert d["mismatches"][0]["instance"] == {"layout": "INST_1", "reference": "<elided>"}
assert d["environment"] == {"layout_sha256": "aa", "reference_sha256": "bb"}
assert "SECRET" not in text, "a reference-side name survived"
PY
}

# gate_reached <arg>... / gate_not_reached: whether the verdict-gate double
# was exec'd, and with exactly these arguments.
gate_reached() { diff <(printf '%s\n' "$@") "$case_dir/gate-args"; }
gate_not_reached() { [ ! -e "$case_dir/gate-args" ]; }

echo "klt lvs report runner self-test"
echo "------------------------------------------------------------"

# 1. Warm-up, both verdict exits (0 and 3): each staged report is elided and
#    installed, and the pinned-verdict gate is reached with both.
new_case
answer 01_netlist 0 "$scratch/match.json"
answer 02_netlist_with_power_rails 3 "$scratch/mismatch.json"
run_script warmup-klt-lvs.sh
if [ "$CASE_RC" -eq 0 ] \
    && elided evidence/warmup-klt-lvs-01.json \
    && elided evidence/warmup-klt-lvs-02.json \
    && grep -q '^01_netlist: status=match power_connectivity=match body_verification=match mismatches=1$' <<<"$CASE_OUT" \
    && grep -q '^02_netlist_with_power_rails: status=mismatch .*mismatches=30$' <<<"$CASE_OUT" \
    && ! grep -q SECRET <<<"$CASE_OUT" \
    && gate_reached evidence/warmup-klt-lvs-expected.json \
      01:evidence/warmup-klt-lvs-01.json 02:evidence/warmup-klt-lvs-02.json; then
  pass "warm-up installs elided reports for exit 0 and exit 3, then reaches the gate"
else
  err "warm-up verdict exits (rc=$CASE_RC, stdout=$CASE_OUT, stderr=$CASE_ERR)"
fi
# The request both scripts send names repo-relative paths, the base `klt lvs
# --check` resolves them against when re-run from the repo root.
if grep -q '"netlist": "build/warmup-klt-lvs.spice"' "$case_dir/requests.log" \
    && grep -q '"netlist": "puzzle/warmup/01_netlist.v"' "$case_dir/requests.log" \
    && grep -q '"netlist": "puzzle/warmup/02_netlist_with_power_rails.v"' "$case_dir/requests.log" \
    && grep -q '"pdk": "sky130A"' "$case_dir/requests.log" \
    && ! grep -qF "$scratch" "$case_dir/requests.log"; then
  pass "warm-up request carries repo-relative paths and the PDK variant"
else
  err "warm-up request shape ($(cat "$case_dir/requests.log"))"
fi

# 2. Warm-up, exit 1 on the first reference: an error envelope is not a
#    report. Both committed envelopes stay byte-identical, the code propagates
#    with the reference named, the second reference is never requested, and
#    nothing is parsed as a report.
new_case
answer 01_netlist 1
run_script warmup-klt-lvs.sh
if [ "$CASE_RC" -eq 1 ] \
    && intact evidence/warmup-klt-lvs-01.json \
    && intact evidence/warmup-klt-lvs-02.json \
    && grep -q 'rc=1' <<<"$CASE_ERR" && grep -q '01_netlist.v' <<<"$CASE_ERR" \
    && ! grep -q Traceback <<<"$CASE_ERR" \
    && ! grep -q '02_netlist_with_power_rails' "$case_dir/requests.log" \
    && gate_not_reached; then
  pass "warm-up exit-1 error leaves both committed envelopes intact, exits 1"
else
  err "warm-up exit-1 error (rc=$CASE_RC, stdout=$CASE_OUT, stderr=$CASE_ERR)"
fi

# 3. Warm-up, exit 4 on the second reference: a crash propagates its code and
#    leaves that envelope byte-identical. The first report, already elided and
#    installed, is kept; the gate is not reached.
new_case
answer 01_netlist 0 "$scratch/match.json"
answer 02_netlist_with_power_rails 4
run_script warmup-klt-lvs.sh
if [ "$CASE_RC" -eq 4 ] \
    && intact evidence/warmup-klt-lvs-02.json \
    && elided evidence/warmup-klt-lvs-01.json \
    && grep -q 'rc=4' <<<"$CASE_ERR" \
    && grep -q '02_netlist_with_power_rails.v' <<<"$CASE_ERR" \
    && gate_not_reached; then
  pass "warm-up exit-4 crash propagates 4 and leaves its envelope intact"
else
  err "warm-up exit-4 crash (rc=$CASE_RC, stdout=$CASE_OUT, stderr=$CASE_ERR)"
fi

# 4. Puzzle, exit 1 on the probe and 3 on the committed reference (#92, #230):
#    the probe's failure is reported and falls through. Stage 2's mismatch
#    report is installed verbatim (this reference is the repo's own, nothing is
#    elided) and the gate is reached with it.
new_case
answer puzzle-klt-lvs-busport 1
answer puzzle-extracted 3 "$scratch/mismatch.json"
run_script puzzle-klt-lvs.sh
if [ "$CASE_RC" -eq 0 ] \
    && grep -q 'rc=1' <<<"$CASE_ERR" && grep -q 'probe failed' <<<"$CASE_ERR" \
    && cmp "$scratch/mismatch.json" "$repo/evidence/puzzle-klt-lvs-01.json" \
    && grep -q '^puzzle-extracted.v: status=mismatch .*mismatches=30$' <<<"$CASE_OUT" \
    && gate_reached evidence/puzzle-klt-lvs-expected.json 01:evidence/puzzle-klt-lvs-01.json \
    && evidence_clean; then
  pass "puzzle probe failure falls through to the committed reference and its gate"
else
  err "puzzle probe failure (rc=$CASE_RC, stdout=$CASE_OUT, stderr=$CASE_ERR)"
fi
# The same runner assembles the puzzle's two requests, probe first and then
# the committed reference, every path relative to the repo root.
probe_line="$(grep -n 'puzzle-klt-lvs-busport.v' "$case_dir/requests.log" | cut -d: -f1)"
stage2_line="$(grep -n '"netlist": "evidence/puzzle-extracted.v"' "$case_dir/requests.log" | cut -d: -f1)"
if grep -q '"netlist": "build/puzzle-klt-lvs.spice"' "$case_dir/requests.log" \
    && [ "$(grep -c '"layout"' "$case_dir/requests.log")" -eq 2 ] \
    && [ -n "$probe_line" ] && [ -n "$stage2_line" ] && [ "$probe_line" -lt "$stage2_line" ] \
    && ! grep -qF "$scratch" "$case_dir/requests.log"; then
  pass "puzzle requests carry repo-relative paths, probe before committed reference"
else
  err "puzzle request shape ($(cat "$case_dir/requests.log"))"
fi

# 5. Puzzle, exit 1 on the committed reference (the pre-#7452 reader error):
#    the committed envelope stays byte-identical and the gate is not reached.
new_case
answer puzzle-klt-lvs-busport 0 "$scratch/match.json"
answer puzzle-extracted 1
run_script puzzle-klt-lvs.sh
if [ "$CASE_RC" -eq 1 ] \
    && intact evidence/puzzle-klt-lvs-01.json \
    && grep -q 'rc=1' <<<"$CASE_ERR" && grep -q 'evidence/puzzle-extracted.v' <<<"$CASE_ERR" \
    && grep -q 'nothing installed' <<<"$CASE_ERR" \
    && gate_not_reached && evidence_clean; then
  pass "puzzle exit-1 on the committed reference leaves its envelope intact, exits 1"
else
  err "puzzle exit-1 on committed reference (rc=$CASE_RC, stdout=$CASE_OUT, stderr=$CASE_ERR)"
fi

# 6. Warm-up --check-only (the CI path, #159) ends at `klt lvs --check` on
#    both committed envelopes and rewrites neither.
new_case
run_script warmup-klt-lvs.sh --check-only
if [ "$CASE_RC" -eq 0 ] \
    && intact evidence/warmup-klt-lvs-01.json && intact evidence/warmup-klt-lvs-02.json \
    && [ "$(grep -c '^\[OK\] evidence/warmup-klt-lvs-0[12].json$' <<<"$CASE_OUT")" -eq 2 ] \
    && [ ! -e "$case_dir/requests.log" ] \
    && gate_not_reached; then
  pass "warm-up --check-only re-checks both committed envelopes without rewriting"
else
  err "warm-up --check-only (rc=$CASE_RC, stdout=$CASE_OUT, stderr=$CASE_ERR)"
fi

# 7. Pause a successful recording immediately before it publishes an
#    envelope. Run a second recording of the same script that exits 1, then
#    resume the first and compare the installed bytes with the report it had
#    completed at the pause. Each recorder once published through a path
#    every run shared, which the failed run's redirect could empty before
#    the first run published it (#253, #301).
export KLT_REAL_CP KLT_REAL_MV
KLT_REAL_CP="$(command -v cp)"
KLT_REAL_MV="$(command -v mv)"
cat > "$scratch/bin/mv" <<'EOF'
#!/usr/bin/env bash
# Publication double: before the mv or cp whose destination is
# $KLT_PUBLISH_TARGET, save the bytes about to be installed as
# $KLT_PUBLISH_PAUSE/expected and wait for $KLT_PUBLISH_PAUSE/resume.
set -euo pipefail
if [ -n "${KLT_PUBLISH_PAUSE:-}" ] && [ "${!#}" = "${KLT_PUBLISH_TARGET:-}" ]; then
  "$KLT_REAL_CP" "${@: -2:1}" "$KLT_PUBLISH_PAUSE/expected"
  : > "$KLT_PUBLISH_PAUSE/ready"
  for ((attempt = 0; attempt < 200; attempt++)); do
    if [ -e "$KLT_PUBLISH_PAUSE/resume" ]; then break; fi
    sleep 0.05
  done
  [ -e "$KLT_PUBLISH_PAUSE/resume" ] || { echo "publication pause timed out" >&2; exit 1; }
fi
case "${0##*/}" in
  cp) exec "$KLT_REAL_CP" "$@" ;;
  mv) exec "$KLT_REAL_MV" "$@" ;;
esac
EOF
chmod +x "$scratch/bin/mv"
# Also intercept the old publication command so this case reproduces the race.
ln "$scratch/bin/mv" "$scratch/bin/cp"

# overlap <script> <envelope> <failing-stem> [<passing-stem>...]: with the
# first run's answers already in $case_dir, run <script> in the background
# paused before it publishes <envelope>; run a second <script> over the same
# repo that exits 1 for <failing-stem> and 0 with the match report for each
# <passing-stem>; then resume the first and wait for it. Leaves $case_dir at
# the first run's case directory, OVERLAP_OK set when the second run exited 1
# with the envelope intact and its gate unreached, and OVERLAP_FIRST_RC.
overlap() {
  local script="$1" envelope="$2" failing="$3" first_case="$case_dir" first_pid rc=0 stem
  shift 3
  KLT_PUBLISH_PAUSE="$first_case" KLT_PUBLISH_TARGET="$envelope" \
    invoke_script "$script" >/dev/null 2>"$scratch/first-err" &
  first_pid=$!
  for ((attempt = 0; attempt < 200; attempt++)); do
    if [ -e "$first_case/ready" ]; then break; fi
    sleep 0.05
  done

  case_dir="$scratch/second-case"
  rm -rf -- "$case_dir"
  mkdir "$case_dir"
  for stem in "$@"; do answer "$stem" 0 "$scratch/match.json"; done
  answer "$failing" 1
  OVERLAP_OK=0
  if [ -e "$first_case/ready" ]; then
    run_script "$script"
    if [ "$CASE_RC" -eq 1 ] && grep -q 'rc=1' <<<"$CASE_ERR" \
        && intact "$envelope" && gate_not_reached; then
      OVERLAP_OK=1
    fi
  fi
  : > "$first_case/resume"
  wait "$first_pid" || rc=$?
  OVERLAP_FIRST_RC=$rc
  case_dir="$first_case"
}

# 7. Warm-up: the second run fails on 01, the reference whose report the
#    first run is about to publish.
new_case
answer 01_netlist 0 "$scratch/match.json"
answer 02_netlist_with_power_rails 3 "$scratch/mismatch.json"
overlap warmup-klt-lvs.sh evidence/warmup-klt-lvs-01.json 01_netlist
if [ "$OVERLAP_OK" -eq 1 ] && [ "$OVERLAP_FIRST_RC" -eq 0 ] \
    && cmp "$case_dir/expected" "$repo/evidence/warmup-klt-lvs-01.json" \
    && elided evidence/warmup-klt-lvs-01.json \
    && gate_reached evidence/warmup-klt-lvs-expected.json \
      01:evidence/warmup-klt-lvs-01.json 02:evidence/warmup-klt-lvs-02.json; then
  pass "a failed overlapping warm-up leaves the first run's redacted report intact"
else
  err "overlapping warm-up (first rc=$OVERLAP_FIRST_RC, stderr=$(cat "$scratch/first-err"))"
fi

# 8. Puzzle (#301): the second run fails on the committed reference while
#    the first is about to publish. The puzzle recorder once wrote every
#    run's report to one fixed build/ file and copied it into evidence/, so
#    the failed run emptied the first run's validated report through the
#    runner's redirect and the first published the zero bytes. The report is
#    now staged privately under evidence/ and renamed into place: the first
#    run publishes its own validated bytes and reaches its gate.
new_case
answer puzzle-klt-lvs-busport 0 "$scratch/match.json"
answer puzzle-extracted 3 "$scratch/mismatch.json"
overlap puzzle-klt-lvs.sh evidence/puzzle-klt-lvs-01.json puzzle-extracted puzzle-klt-lvs-busport
if [ "$OVERLAP_OK" -eq 1 ] && [ "$OVERLAP_FIRST_RC" -eq 0 ] \
    && cmp "$case_dir/expected" "$repo/evidence/puzzle-klt-lvs-01.json" \
    && cmp "$scratch/mismatch.json" "$repo/evidence/puzzle-klt-lvs-01.json" \
    && gate_reached evidence/puzzle-klt-lvs-expected.json 01:evidence/puzzle-klt-lvs-01.json \
    && evidence_clean; then
  pass "a failed overlapping puzzle run leaves the first run's report intact"
else
  err "overlapping puzzle (first rc=$OVERLAP_FIRST_RC, stderr=$(cat "$scratch/first-err"))"
fi

echo "------------------------------------------------------------"
if [ "$fail" -ne 0 ]; then
  echo "KLT LVS REPORT RUNNER SELF-TEST FAILED" >&2
  exit 1
fi
echo "klt lvs report runner self-test passed."
