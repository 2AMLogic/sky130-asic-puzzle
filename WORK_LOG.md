# Work Log

Chronological record of merged PRs and closed issues, maintained by the Guide
triage agent. Entries are appended, never rewritten in place — see
`.loom/roles/guide.md`'s Document Maintenance phase for how this file is
updated.

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)
- [2026-08](work_log/WORK_LOG_2026-08.md)

## Entries

### 2026-12-17

- **PR #324**: perf: skip the contacted-pad walk when poly joins no two pads
- **Issue #323** (closed): Skip contacted-pad traversal when poly connects no distinct pads
- **PR #322**: perf: key the pin-shape deduplication on the polygon itself
- **Issue #321** (closed): Use native polygon keys for pin deduplication
- **PR #319**: refactor: group extractor synthetic checks into one stubbed function
- **PR #316**: refactor: resolve pin labels from one ordered target-layer mapping
- **Issue #317** (closed): Stub the extractor synthetic checks as a group in publication tests
- **Issue #315** (closed): Use one ordered mapping for standard-cell GDS pin-label sources
- **PR #314**: perf: index shift-register stages by feeder in the structural report
- **PR #313**: perf: key the reference extractor's island index by polygon
- **PR #309**: perf: count fill instances by cell instead of retaining records
- **PR #308**: perf: sort each successor list once in the structural SCC traversal
- **PR #305**: fix: join contacted internal pads in the reference extractor
- **PR #303**: perf: build the structural report's gate-output index once
- **PR #306**: fix: stage the puzzle LVS report privately and rename it into place
- **PR #304**: perf: enumerate pin polygons once per target layer in the matcher
- **PR #302**: perf: store only alias links in the Verilog reader's union-find
- **PR #297**: perf: collect tools/compare candidates in the neighbourhood walk
- **PR #279**: perf: run layout-independent extractor checks once in CI
- **PR #284**: perf: group B signatures once per tools/compare branch decision
- **PR #295**: perf: count distinct library cells in the census class loop
- **PR #290**: perf: run each celltable self-test group once in CI
- **PR #287**: docs: trace the anonymous pad join through cell-internal poly
- **PR #280**: perf: convert only pin bounds for extraction containment checks
- **PR #285**: perf: replace tools/compare net neighbourhood scan with pin lookup
- **Issue #312** (closed): Index eligible successors once when finding shift chains
- **Issue #311** (closed): Key the reference extractor island index by polygon
- **Issue #307** (closed): Count fill cells directly when indexing a netlist for comparison
- **Issue #300** (closed): Sort each successor list once in the structural component traversal
- **Issue #289** (closed): Account for contacted internal pads in the puzzle reference extractor
- **Issue #299** (closed): Index combinational gate outputs once per structural report
- **Issue #301** (closed): Replace the puzzle LVS report copy with an atomic rename
- **Issue #298** (closed): Enumerate each cell’s pin polygons once per layer
- **Issue #296** (closed): Store only alias links in the structural Verilog reader
- **Issue #292** (closed): Collect net propagation candidates during neighbourhood validation
- **Issue #269** (closed): Run the layout-independent extractor checks once in CI
- **Issue #273** (closed): Reuse B-side signatures within each comparator branch decision
- **Issue #291** (closed): Classify each distinct GDS cell name once in the inventory census
- **Issue #286** (closed): Run cell-table fixture checks once per CI job
- **Issue #281** (closed): Puzzle regression step 5 is NOT EQUIVALENT with klt 0.10.6.dev130 (EQUIVALENT with the CI pin 0.9.2)
- **Issue #277** (closed): Compute only the bounds needed for extraction pin checks
- **Issue #276** (closed): Use indexed pin lookups to validate matched net neighborhoods
- **Issue #278** (closed): Avoid scanning VCD changes during output-only replay
- **PR #282**: perf: skip the VCD change-list pass for output-only replay
- **Issue #275** (closed): Classify placements once during GDS extraction
- **PR #283**: refactor: build placement class buckets in the region-gathering walk
- **Issue #268** (closed): Remove the retired worktree:return npm command
- **PR #271**: chore: remove the retired worktree:return npm script
- **Issue #263** (closed): Reuse the replay recording for the warm-up clock count
- **PR #274**: perf: reuse the replay recording for the warm-up clock count
- **Issue #266** (closed): Collect replay testbench input changes in one VCD pass
- **PR #272**: perf: collect replay testbench input changes in one VCD pass
- **Issue #262** (closed): Share simulator prerequisite checks between solver skips and CI failures
- **PR #270**: refactor: derive sim-selftests skip and strict diagnostics together
- **Issue #261** (closed): Use one open_pdks commit pin for CI cache and provisioning
- **PR #267**: fix: pin the CI open_pdks commit once for cache and install
- **Issue #253** (closed): Stage warm-up LVS envelopes before replacing evidence
- **PR #258**: fix: stage warm-up klt lvs reports before installing to evidence
- **Issue #242** (closed): Run the warm-up extractor smoke check once across the CI regressions
- **PR #248**: perf: run the warm-up extractor smoke test once per CI run

- **PR #260**: perf: build each output history once per VCD replay comparison
- **PR #259**: fix: report unconnected gate inputs as ModelError, not KeyError
- **PR #257**: perf: resolve extractor layer indices once per layout
- **Issue #252** (closed): Reuse signal histories during VCD replay comparison
- **Issue #254** (closed): Report unconnected inputs as ModelError in the sequential model
- **Issue #250** (closed): Resolve extraction region layer indices once per layout

- **PR #251**: perf: build the seqmodel clock-path instance index once
- **PR #249**: test: share one fixture runner in the LVS verdict self-test
- **PR #247**: perf: run layout-independent inventory and pin checks once in CI
- **PR #244**: test: drop redundant direct compare cases from mutation self-test
- **PR #241**: perf(lint): compile Python tools in one interpreter
- **PR #239**: fix: add a layout selector to the inventory and pin self-tests
- **PR #236**: perf: reuse extractor self-test Verilog in the puzzle regression
- **PR #234**: refactor: derive tools/compare net-pin counts from the match groups
- **PR #233**: chore(lint): compile Python tools in memory
- **PR #229**: test: manage celltable selftest fixture dirs with unittest cleanup
- **PR #228**: refactor: track driven ports directly in the reference extractor
- **Issue #246** (closed): Share the LVS verdict self-test’s fixture runner
- **Issue #245** (closed): Build the sequential model’s clock-path instance index once
- **Issue #243** (closed): Run layout-independent inventory and pin checks once in CI
- **Issue #240** (closed): Remove duplicate comparator calls in the extraction mutation self-test
- **Issue #238** (closed): Keep full-layout smoke checks out of the warm-up gate
- **Issue #237** (closed): Compile Python tools in one lint process
- **Issue #235** (closed): Reuse the extractor smoke test’s Verilog in the puzzle regression
- **Issue #232** (closed): Group corresponding net pins once in the comparator
- **Issue #231** (closed): Compile Python tools in memory during lint
- **Issue #227** (closed): Use one managed scratch directory per celltable fixture
- **Issue #226** (closed): Track driven ports directly in the reference extractor

### 2026-11-29

- **PR #222**: chore: resync installed Loom surfaces

### 2026-11-24

- **PR #217**: docs: replace stale ROADMAP Now inventory with dated pointer
- **PR #220**: docs: replace stale #78/#118 holds in ROADMAP blocked-and-waiting
- **Issue #205** (closed): ROADMAP "## Now" section inventory is stale (says no issue carries loom:issue; names closed #106/#112/#100/#118/#119/#121/#122/#78)
- **Issue #218** (closed): ROADMAP "## Blocked and waiting" names closed #78 and #118 as live holds
- **PR #216**: docs: drop the _Generated stamp from WORK_PLAN
- **Issue #215** (closed): WORK_PLAN regeneration sometimes leaves `_Generated:` stamp at the prior run's value

### 2026-11-23

- **PR #212**: docs: re-derive ROADMAP tracker open-issue list and drop stale status clauses
- **Issue #211** (closed): ROADMAP Tracker paragraph asserts stale present-tense status for closed #203 and #192
- **PR #210**: docs: drop standing open-PR total from ROADMAP tracker paragraph
- **Issue #208** (closed): ROADMAP Tracker asserts a self-counting open-PR total that self-invalidates (ROADMAP.md:102)
- **PR #204**: docs: refresh stale README/ROADMAP status counts and tracker inventory
- **Issue #203** (closed): Stale status counts in README.md and ROADMAP.md: "five further findings closed", upstream.md:10-19 line span, "Nine issues are open"
- **Issue #192** (closed): Loom: concurrent Guide passes open duplicate docs PRs, and Judge's docs fast-path Step 4 reads a gh field 2.102.0 lacks
- **PR #202**: fix: fail puzzle-klt-lvs.sh when a pinned LVS verdict moves
- **PR #188**: ci: assert committed warm-up LVS envelope verdicts ahead of puzzle fetch
- **PR #179**: fix: derive Icarus sim success from vvp exit code
- **PR #175**: docs: retire the stale #2 blocker from the VCD replay docstrings
- **PR #169**: docs: confirm upstream klt fixes #673/#674/#675 from this side
- **Issue #186** (closed): CI gates the warm-up envelopes' input hashes but not their recorded verdicts
- **Issue #178** (closed): Derive Icarus simulation success from the vvp exit code
- **Issue #174** (closed): Remove the obsolete extraction blocker from VCD replay help and docstrings
- **Issue #165** (closed): scripts/puzzle-klt-lvs.sh still exits 0 on a moved compare verdict
- **Issue #160** (closed): Confirm klayout-tools #673, #674 and #675 from this side: run the klt command that replaces each local evidence script on puzzle.gds and record the result
- **PR #200**: fix: report branch-budget exhaustion in tools/compare as INCONCLUSIVE, exit 3
- **PR #198**: test: make the automorphism fixture actually require a backtracking guess
- **PR #176**: refactor(sim): share the CYCLE stdout parser in testbench.parse_sequence_samples
- **Issue #199** (closed): tools/compare: budget exhaustion is reported as 'no correspondence exists', indistinguishable from a proof of non-equivalence
- **Issue #196** (closed): Simplify the backtracking fixture so it actually requires a guess
- **Issue #172** (closed): Share the sequence-testbench CYCLE stdout parser: CYCLE_RE and sample loop are duplicated in solve.py and selftest_answer.py
- **PR #195**: fix: require comparator exit 1 in shared extraction mutation check
- **PR #193**: refactor: remove five never-called helpers from tools/
- **PR #189**: fix: drop tools/compare fallback to signature-incompatible backtracking guesses
- **Issue #194** (closed): Share the extraction mutation check and require comparator exit 1
- **Issue #182** (closed): Remove redundant backtracking guesses after a netlist signature mismatch
- **Issue #78** (closed): Remove dead code in tools/sim/solve.py: unreferenced concrete_trace() and the unused free_lits accumulation
- **PR #173**: refactor: remove version forwarding from klt-extract
- **PR #168**: refactor: share GDS label-to-polygon matching between pin resolvers
- **PR #167**: ci: gate warm-up LVS envelopes with klt lvs --check and record Run 3
- **Issue #171** (closed): Remove tools/klt-extract --version and klt_version(): dead, undocumented, and broken by required -o
- **Issue #164** (closed): Share GDS label-to-polygon matching between the pin reporter and extractor
- **Issue #159** (closed): Put the warm-up klt lvs result under CI now that klayout-tools#5631 is closed: re-verify --check on the nested puzzle/ clone and gate it

### 2026-11-22

- **PR #181**: refactor: remove dead _UnionFind.groups and duplicate label pass in gds_extract
- **Issue #180** (closed): Simplify tools/gds_extract.py: remove dead _UnionFind.groups()/pre-registration and duplicate top-label pass

### 2026-11-20

- **PR #163**: fix: fail warmup-klt-lvs.sh when a pinned LVS verdict moves
- **PR #162**: Bump CI klayout-tools pin to 0.9.2 and record Run 4
- **Issue #158** (closed): warmup-klt-lvs.sh: fail when the 01 match regresses or the 02 mismatch counts move, instead of exiting 0 whenever the runs complete
- **Issue #157** (closed): Bump the CI klt pin from 0.9.1 to 0.9.2 and record the run in evidence/klt-extract.md

### 2026-11-19

- **PR #155**: chore: refresh Squad block and skill so unattended roles do not stop

### 2026-11-18

- **Issue #141** (closed): create-pr.sh accepts a literal `@path` as --body, silently publishing the path string instead of the PR body

### 2026-11-17

- **PR #151**: chore: ship $schema in opencode.json so OpenCode stops dirtying the checkout

### 2026-11-16

- **PR #149**: docs(lint): say '--help arm' in the section-5 skip message and comment
- **Issue #146** (closed): lint section 5: skip message and line-108 prose still say "-h|--help arm" after #144 narrowed the gate to --help
- **PR #145**: lint: require section-5 help arm to name --help
- **PR #142**: lint: report section-5 skips and widen the anchored help-arm match
- **PR #139**: refactor: share the CLI GDS-open-failure probe via testutil.check_cli_open_failures
- **Issue #144** (closed): lint.sh section 5: a bare `-h)`-only arm gates in but is tested with `--help`, yielding a vacuous `ok`
- **Issue #140** (closed): lint.sh section 5: a reformatted -h|--help case arm silently drops a script from the help-output gate
- **Issue #137** (closed): Share the CLI open-failure probe: _check_open_failure/test_cli_open_failures is triplicated across test-pins, test-inventory and test-extract
- **PR #138**: fix: attribute selftest_celltable's provenance print to the install each commit belongs to
- **PR #136**: fix: derive scripts' --help output by pattern, not hard-coded line range
- **Issue #133** (closed): selftest_celltable's "baseline recorded from:" line names source.version (ciel f6eeac7d), but the cells map was first parsed from the volare c6d73a35 path printed beside it
- **Issue #132** (closed): sim-selftests.sh --help prints 11 lines of shell code after the header
- **Issue #122** (closed): selftest_celltable's golden 69-cell check is pinned to an absolute volare path, so it skips everywhere but the recording host

### 2026-11-15

- **PR #135**: fix: ignore a root puzzle symlink and catch it in the embargo guard
- **PR #131**: refactor: share the klt-lvs PDK/LEF preamble in one sourced helper
- **PR #129**: fix: resolve selftest_celltable's golden check via the PDK resolver, not the recorded baseline path
- **Issue #128** (closed): gitignore: a `puzzle` symlink is not ignored (`puzzle/` matches directories only)
- **Issue #123** (closed): Share the klt-lvs PDK/LEF preamble: warmup-klt-lvs.sh and puzzle-klt-lvs.sh duplicate ~25 lines
- **PR #130**: ci: gate selftest_solve into the sim self-tests with a pinned python-sat
- **PR #127**: test-extract, lint: give every scratch path a per-run temp file
- **PR #126**: fix(sim): solver CLIs exit 2 on an unresolvable PDK, not a traceback
- **PR #124**: ci: pin klayout, ruff and ciel installs in ci.yml
- **PR #120**: fix: isolate CLI open-failure probes in per-run temp dirs
- **Issue #121** (closed): Test hygiene: tools/test-extract's remaining fixed /tmp paths are also write-then-read-back, not write-only
- **Issue #119** (closed): ci.yml pins the open_pdks commit but installs ciel unpinned
- **Issue #118** (closed): sim-selftests.sh still skips selftest_solve 'blocked on #98' after #98 landed — decide whether to gate it
- **Issue #112** (closed): Test hygiene: the GDS-open failure-path tests use fixed /tmp paths with a create-read-delete lifecycle
- **Issue #100** (closed): run_solve/run_answer still escape PdkResolutionError as a traceback, despite docstrings promising exit 2
- **PR #116**: ci: gate the tools/sim self-tests and the shift-load protocol in CI
- **PR #115**: refactor: read celltable's supply-pin filter from verilog_netlist.POWER_PINS
- **PR #114**: fix: parse 'input wire X;' cell ports so load_design() works on current open_pdks
- **PR #111**: refactor: share the GDS-open preamble as klayout_env.open_layout
- **PR #109**: fix: fail soft on klt-lvs probe stage and check PDK before fetching puzzle
- **PR #107**: refactor: share the warm-up shift-load protocol between both testbench generators
- **PR #104**: refactor: share the klayout bootstrap and skip-all guard via tools/testutil.py
- **PR #101**: refactor: share the tools/sim CLI preamble blocks; route IcarusNotFoundError to exit 2
- **PR #73**: docs: roadmap as of 2026-11-15
- **PR #105**: test: add CLI main() return-contract selftest for the five tools/sim CLIs
- **PR #103**: README: close the capability-gap section, keep the premise as history
- **PR #95**: refactor(tools): share one driven/supply pin definition, widening it to HI/LO
- **PR #99**: docs(evidence): check the 15 featured writeups against our record
- **PR #90**: feat(puzzle-lvs): run klt lvs on puzzle.gds, file the port-name reader defect
- **Issue #117** (closed): main is red since dd2925e: selftest_cli patches run_solve.load_design, renamed to load_design_for_cli by #101
- **Issue #113** (closed): tools/sim/selftest_cli.py fails on main: patches run_solve.load_design, which the #101 preamble refactor removed
- **Issue #108** (closed): Gate the tools/sim self-tests in CI: only selftest_cli runs today, and the shift-load protocol has no semantic gate at all
- **Issue #106** (closed): tools/sim/celltable.py keeps a fourth local supply-pin set after #93 collapsed the others
- **Issue #98** (closed): tools/sim/celltable.py cannot parse 'input wire X;' cell ports, so load_design() fails against current open_pdks
- **Issue #96** (closed): Share the klayout bootstrap in the test harnesses: tools/test-inventory, test-pins and test-extract triplicate the same try/except and the same skip-all guard
- **Issue #94** (closed): Share the GDS-open preamble: tools/extract, tools/inventory and tools/pins each re-roll the same 20-line klayout-resolve-and-read block
- **Issue #92** (closed): puzzle-klt-lvs.sh: let a probe failure fall through to stage 2, and check the PDK before fetching puzzle/
- **Issue #91** (closed): Share the tools/sim CLI preamble: a 15-line block triplicated, a 19-line block doubled, and no CLI catches IcarusNotFoundError
- **Issue #89** (closed): Share the warm-up shift-load protocol: the recorder testbench re-emits 30 of its 34 lines from build_shift_load_testbench
- **Issue #102** (closed): No test exercises any tools/sim CLI main(): a return-contract regression reached review undetected
- **Issue #93** (closed): One source of truth for driven/supply pin names: tools/floating-nets re-rolls both, and its copy disagrees with the gds_extract.py constant it cites
- **Issue #75** (closed): README: the "capability gap" section still describes klt extract as device-level only
- **Issue #77** (closed): Check the 15 featured writeups against our record and append the result to evidence/easter-eggs.md
- **Issue #76** (closed): Run klt lvs on puzzle.gds against evidence/puzzle-extracted.v (scope item 3 of #47)

### 2026-11-14

- **PR #88**: refactor(regressions): call tools/rename for the drop-instance mutation check
- **PR #87**: refactor: share the self-test summary line via testutil.summarize()/report_checks()
- **PR #86**: refactor: drop tools/compare --emit-json-netlist write side-channel
- **PR #84**: ci: run tools/test-extract in the puzzle regression, find-enumerate lint's exec check
- **PR #81**: warmup-lvs: pass --abstract-cell-lef, name the PDK in the request, record Run 2
- **Issue #85** (closed): Remove tools/compare --emit-json-netlist: a dead, undocumented flag superseded by tools/extract --json
- **Issue #83** (closed): Stop re-rolling drop-instance in shell: both regression scripts inline a mutation tools/rename already implements
- **Issue #80** (closed): Finish the tools/testutil.py consolidation: triplicated summary block and test-klt-extract's re-rolled tracker
- **Issue #79** (closed): Stop hand-maintaining three tool inventories: tools/test-extract runs in no CI path
- **Issue #74** (closed): Re-run the warm-up klt lvs on a klt that contains the fixes for klayout-tools #3748 and #3749

### 2026-11-12

- **PR #71**: Bump Repo Skills 0.25.10 -> 0.26.1

### 2026-11-07

- **PR #69**: test: add puzzle.gds extraction regression to CI
- **Issue #68** (closed): Add a puzzle.gds extraction regression to CI: tools/extract and klt vs puzzle-extracted.v
- **PR #66**: Bump Repo Skills 0.25.1 -> 0.25.10

### 2026-11-06

- **PR #64**: ci: install pinned klt and add --require-klt to the warm-up regression
- **Issue #63** (closed): CI: install a pinned klt so warm-up regression step 5 (klt extract cross-check) runs

### 2026-11-03

- **PR #61**: chore: reinstall squad 0.19.24 (from 0.2.x)

### 2026-10-31

- **PR #59**: Bump Repo Skills 0.24.7 -> 0.25.1

### 2026-10-21

- **PR #56**: Bump Repo Skills 0.24.3 -> 0.24.7
