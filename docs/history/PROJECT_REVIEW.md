# Project review: direction, testing and goals
Status: historical (review or brief, kept as a record; its recommendations were decided in V5_DECISION.md and may be done, changed or dropped).

Date: 2026-12-05  
Reviewed revision: `1fc64e7` on `pcbroute-m0-m8`  
Scope: repository documentation, implementation, benchmark evidence, test suite, and the owner's latest
product decisions in `M9_REVIEW.md`.

## Executive assessment

pcbroute is a strong research prototype with an unusually good failure-analysis culture, but it is not yet a
coherent or reliably validated product. Its main assets are the real-board corpus, independent KiCad DRC
scoring, deterministic root-cause work, route-quality metrics, and regression tests derived from real failures.

The most promising direction is the **own router plus approved-floorplan workflow**: the user places connectors,
edge parts and key ICs; the tool places the remaining parts and routes small/mid-size boards. The own router is
a reasonable primary research bet. The placement half, however, currently lacks a valid supporting experiment
after the H1/H1p/H0 retraction.

The immediate need is consolidation, not more routing or placement heuristics:

1. make the documented product, CLI and implemented router agree;
2. make the test suite green, bounded and representative of the headline claim;
3. rerun the hybrid placement baseline with fixed-part invariants;
4. only then resume algorithm work against pre-registered acceptance gates.

## Direction: keep, change, or park

| Area | Assessment |
|---|---|
| Own GPU router (`pcbroute/router/`) | **Keep as the primary router candidate.** It substantially outperforms headless KiCad PNS as an autorouter and has a useful initial FreeRouting comparison. It is not yet a drop-in default: CLI, constraints, copper-preservation and reporting integration are incomplete. |
| User-fixed intent parts, tool places the rest | **Keep as the product hypothesis.** This is a sensible narrowing after the poor all-parts placement results, but the retraction means there is not yet valid evidence for how well this workflow performs. |
| Autonomous placement of every part | **Drop as a goal**, consistent with the owner's 2026-12-05 decision. The valid all-parts results were far behind designer layouts. |
| PNS plan-search / portfolio | Treat as a legacy or benchmark backend unless it demonstrates a unique benefit behind a common backend interface. Do not continue investing in two unrelated routing stacks by default. |
| LLM/Claude routing revision | **Park as experimental.** M6 attributes one additional board to the agent; D3-C did not improve. Later logs record only 5 wins in 58 Claude rounds, by 1–2 connections. Keep the optional interface, but do not make it a core dependency. |
| Small/mid boards only | **Make this an explicit, tested scope.** Large FPGA/SoC boards have different memory, runtime and congestion behavior. Reject or clearly warn on unsupported sizes rather than letting them fail through OOM or timeout. |
| Intel Arc / XPU target | **Decide explicitly.** The optimized M10 path is CUDA/Triton/Rust-NVRTC; XPU router performance and correctness are not established. Either validate Arc/CPU as supported targets or document CUDA as the fast-path requirement. |

## What is strong

- **Real evidence rather than only synthetic demonstrations.** The project uses a large corpus of human-designed
  KiCad boards and `kicad-cli` as an independent referee.
- **Good root-cause discipline.** M10 records concrete board failures, causes, fixes and regression tests.
  Geometry, custom pads, mask openings, plane islands, clearance classes and fine-pitch escapes are all examples.
- **Good algorithmic cross-checks.** A* is compared with Dijkstra, sweep/EDT with CPU references, CPU/XPU planner
  behavior is compared, and Rust scan/via/trace kernels are checked against Triton.
- **Quality is measured beyond DRC.** `router/quality.py` tracks length, vias, plane fill, pair coupling/skew,
  power width, return paths and shape. This is essential: DRC-clean is not synonymous with a good board.
- **Honest records.** `GAPS.md` preserves negative results, and the M9 report explicitly retracts invalid H1/H1p/H0
  conclusions instead of quietly rewriting them.
- **Useful experimental hygiene is emerging.** Frozen worktrees, deterministic round-capped A/Bs, a committed
  held-out list, paired board comparisons and run manifests are all steps in the right direction.

## Principal findings

### 1. The product contract is inconsistent across spec, documentation and CLI

`docs/history/PCB_ROUTER_SPEC.md` and `README.md` still describe PNS plan-search as the product and placement as a non-goal.
The latest reports instead describe the own router and an approved-floorplan workflow. The CLI exposes a third
state:

- `pcbroute auto --router` defaults to `portfolio` (`pcbroute/cli.py:446-447`).
- For board input, `args.router` is not passed to `run_auto`, so `--router gpu` is silently ignored
  (`pcbroute/cli.py:218-230`).
- For schematic input, the GPU path calls `pcbroute.router.route.main` directly (`pcbroute/cli.py:198-206`).
  It bypasses constraints preparation/writeback, guides, SI planning/reporting, practice checks and the common
  revision/agent flow.
- The GPU writer removes existing tracks/vias. Wiring it directly into board `auto` would violate the documented
  “keep and lock existing copper unless `--rip-existing`” contract.
- GPU `clean_pass` means zero unconnected plus zero **router-attributed** errors. It does not mean the whole board
  passes KiCad DRC, although the CLI prints the same unqualified `CLEAN` label.
- Schematic-GPU reports use a different top-level shape from `run_auto` reports. In particular, `revise` expects
  `work_board` and `best_engine_board`, which the schematic summary does not provide.

This is a trust issue, not just an architectural cleanup. A user can currently select or supply options that are
silently ignored, and the same `CLEAN` label has different meanings by backend.

**Recommendation:** define a backend contract shared by PNS and the own router:

```text
route(board, constraints, guides, existing-copper policy, budget, seed, output)
    -> standard report + board + verification + declared unsupported features
```

Both `auto` and `route` should use it. Unsupported constraints or features must produce explicit warnings or
errors. Preserve the existing-copper policy, normalize report schemas, and distinguish:

- `connected`: zero unconnected;
- `router_clean`: zero router-caused DRC errors;
- `board_clean`: zero unconnected and zero total KiCad DRC errors.

### 2. The new hybrid-placement direction has no valid baseline yet

The H1/H1p/H0 experiments appeared to show that designer-placed ICs explained most of the placement gap. They
were retracted because pinned ICs were omitted from the written boards (`docs/history/M9_REPORT.md:481-489`). The low
unconnected counts measured missing parts, not better placement.

The fix is present: `bench/corpus.py:make_frame(..., ics=True)` keeps ICs in the frame, and
`tests/test_practice.py` checks that they appear in the frame. That is necessary but not sufficient. There is no
end-to-end assertion that every fixed reference:

- survives schematic-to-board generation;
- remains at the exact requested x, y, rotation and side;
- is not moved by legalisation, macro search or refinement;
- is present in the final routed board with the expected connectivity.

**Recommendation:** pause placement-heuristic tuning until this invariant and a valid hybrid baseline exist.
The owner's product decision stands on its own, but it must not be justified using the retracted H1/H1p/H0 numbers.

### 3. Test coverage is strong at unit level and weak at product level

The suite has good unit and regression coverage, but almost no CLI or end-to-end acceptance coverage:

- No tests invoke `pcbroute.cli` or the command entry points, so argument dispatch, exit codes, `--json`, and
  router selection are unverified.
- `test_m6_auto.py` calls `run_auto` directly and uses `verify=False`.
- Full-route tests generally rely on engine `clean_pass`; there is no complete autoroute test that asserts
  independent `kicad-cli` DRC clean plus zero unconnected on the final output.
- No CI workflow runs tests. `.github/workflows/` only builds the GPU pod image. Missing engine, KiCad,
  CUDA or Rust components can silently skip important coverage.
- M7 electrical validation is one generated fixture. Negative unit tests are missing for impedance,
  reference-plane and via-stub checks. The own router does not consume the full M7 constraints/SI path.
- Rust `pc.relax`, the fused default CUDA search loop, lacks a direct equivalence test against the Triton path.
- XPU routing is untested; `test_router.py` covers CPU and optional CUDA only.
- Benchmark split handling, CP@k, best-of-k selection and the SES converter have little or no direct validation.
- Several tests mutate fixtures with exact whitespace `.replace()` calls, making fixture re-saves fragile.

The result is that the suite can pass many component checks without demonstrating the product's headline claim.

### 4. The current test baseline is red, and budgets are not hard bounds

A full-suite attempt on this host reached **128 passed, 13 skipped, 2 failed** before it was stopped after 17m52s
in the router tests. The failures were:

- `tests/test_router.py::test_zero_slack_pins_get_exact_staggered_escapes[cpu]`
- `tests/test_router.py::test_blocked_connection_rips_the_one_in_its_way`

Both reproduced in a targeted rerun. The zero-slack test left 1 unrouted connection in the full run and 3 in the
targeted rerun, which also demonstrates run-to-run variability on the CPU path. The remaining practice/via-neck
test files passed separately (6 tests).

There is also a structural budget problem:

- `Router.run` checks its wall-clock budget between negotiation rounds.
- `grid.search()` and `grid.relax()` have no deadline parameter and can execute a full search to `max_iter`.
- Two other CPU router tests were observed exceeding 100 seconds despite `budget_s=60`.
- Tests do not limit PyTorch CPU threads. On this XPU host, a small-op benchmark took 2.88 s/100 ops at 8 threads
  versus 0.0022 s at 1 thread, making CPU tests pathologically slow and load-sensitive.

This is both a test problem and a product problem: a user-supplied routing budget is not a reliable upper bound.

**Recommendation:** enforce a deadline inside search/relax, return a controlled timeout result, set one torch CPU
thread in tests, add `pytest-timeout`, and prefer iteration-capped runs for deterministic A/Bs. Split fast unit,
engine/KiCad integration, GPU, and long corpus suites into separate CI lanes.

### 5. Benchmark evidence is useful, but not all claims are decision-grade

The old D3 splits are not independent test sets:

| Split | Test boards also present in train |
|---|---:|
| D3-A | 99 / 99 |
| D3-B | 10 / 10 |
| D3-C | 10 / 10 |

Consequently, M2–M6 “test” results are not clean generalization estimates. Other limitations matter when using
the reports to choose direction:

- M4's final planner gain at k=5 is about one board per split, within observed run-to-run noise, and tuning used
  boards later included in the reported pool.
- M5's Freerouting comparison does not use equal compute budgets.
- M6's agent result is one additional board on a failure-selected set; D3-C is 0/5 in both arms.
- The M10 FreeRouting comparison is more meaningful and supports keeping the own router, but it is from an older
  router revision and FreeRouting produced no result on 8 of 16 boards at 300 s. Timeouts must remain visible.
- M10 has one documented held-out evaluation; later router revisions need a second evaluation on the target
  stratum. Pilot zero-error results did not generalize to every broad-corpus board.
- Placement reports mix cohorts and code revisions, and the 43-board harness was described as scratch rather than
  committed. Every headline table needs a commit, command, host, seed set, input manifest and raw summary.

The correct response is not to discard the evidence. It is to label which claims are exploratory, which are
regression checks, and which are independent acceptance results.

### 6. Electrical and physical-quality acceptance remains open

The own router has useful pair, plane and power-quality work, but it does not yet provide the full constraints
pipeline's guarantees:

- `.kicad_dru` conditions are scanned for names, not evaluated; relaxations and area/courtyard-scoped rules can be
  missed or applied incorrectly (`pcbroute/router/board.py:295-301`).
- Explicit current/impedance-derived rules, arbitrary length groups, keep-aways and reference-plane acceptance are
  not equivalent between the PNS and own-router paths.
- Pair coupling and power-width metrics have improved but remain behind designers on the reported comparison sets.
- Plane splitting remains an electrical-quality risk even when DRC passes.
- Unsupported semantics are mostly code comments, not user-facing warnings.

**Recommendation:** publish a backend feature/constraint matrix. A requirement that a backend cannot honor must be
reported as unsupported, never silently treated as satisfied. Validate electrical behavior on real designs, not
only the M7 fixture.

## Revised product goal

> Given a schematic and a user-approved frame containing fixed intent parts, place the remaining parts and route a
> small/mid-size KiCad board without moving any fixed part or modifying the original input. Report connectivity,
> whole-board KiCad DRC, router-caused DRC, unsupported constraints and route-quality metrics.

Explicit non-goals for this stage:

- autonomous placement of every part;
- large FPGA/SoC/BGA boards unless separately qualified;
- sign-off-quality layout without human review;
- a universal Freerouting win claim;
- dependence on LLM revision for successful completion.

## Acceptance goals

| Goal | Acceptance evidence |
|---|---|
| Preserve user intent | 100% of fixed references present at exact x/y/rotation/side in the written and routed boards; no silent part drops; existing-copper policy honored. |
| Establish the hybrid baseline | 14 Tier-1 boards × 4 placement seeds, plus designer-layout replay through the same frame/writer/refill path. Publish fully connected, `router_clean` and `board_clean` counts, paired wins/ties/losses, median/total unconnected, runtimes and manifests. |
| Demonstrate target-stratum routing | A frozen target set of at least 25 small/mid boards, separated from large FPGA/SoC boards. Report clean-board counts with board-level confidence intervals and a second documented held-out evaluation. |
| Compare against the right baseline | Current own router versus FreeRouting on identical placements, rules, scoring and 300 s budget. Count timeouts as failures and include a longer-budget sensitivity run. Use designer replay as the placement reference. |
| Preserve electrical sanity | Track length, vias, plane integrity, pair coupling/skew, power width and return paths against designer/replay boards. Explicitly report every unsupported constraint. Validate on at least five real designs with USB, length or keep-away requirements. |
| Make runs reproducible | One immutable worktree per experiment, with commit, script hash, inputs, host, seeds, budgets and raw summaries. Use deterministic iteration-capped A/Bs and wall-clock runs for headline user-facing results. |
| Prove the workflow on a real design | In addition to corpus metrics, complete one owner-selected real board and have an experienced reviewer assess whether it is acceptable for fabrication. The review's initial 8/10 clean-board gate is a useful dogfood milestone, not a substitute for held-out evidence. |

Boards, not seeds, are the independent cases. A change should clear a pre-registered minimum effect—preferably at
least two additional clean target boards—before replacing a default. Small one-board differences should remain
hypotheses.

## Testing plan

### Fast pull-request lane

- Geometry, constraints, formulas, placement math and guide/schema tests.
- CLI contract tests for `auto`, `route`, `verify`, `revise`, `report`, `constraints` and `infer-constraints`,
  including exit codes and `--json`.
- Backend dispatch tests proving board and schematic inputs select the requested router.
- Fixed-part survival and exact-pose tests through the complete board writer.
- Report-schema compatibility tests across backends and `revise`/`report`.
- One torch CPU thread and a global test timeout.

### Engine/KiCad integration lane

- At least one complete autoroute on a small real fixture, followed by independent `kicad-cli` DRC and zero
  unconnected assertions.
- Existing-copper preservation and `--rip-existing` behavior.
- Both DRCs reported separately, with disagreement treated as a failure.
- SI positive and negative tests, including impedance, reference and via stubs.

### GPU/hardware lane

- Direct Rust `pc.relax` equivalence against Triton, including unreachable targets and via targets.
- Repeated-run own-router determinism.
- CUDA and, if supported, XPU routing smoke tests.
- `check-env` coverage for the selected router's actual dependencies.

### Milestone lane

- Frozen target and held-out corpus runs with manifests.
- Current own router versus FreeRouting under one protocol.
- Quality metrics beside DRC metrics.
- No tuning on the final acceptance set; failures are logged and only fixed after reproducing outside it.

## Recommended order of work

1. **Write the v5 product/architecture decision.** Update `README.md` and replace or explicitly supersede the
   obsolete PNS/placement-non-goal parts of the spec. Keep old reports as history.
2. **Repair the backend/CLI contract.** Fix ignored router selection, constraints propagation, clean semantics,
   copper preservation, report schemas and `revise` compatibility. Add CLI tests first so these regressions stay fixed.
3. **Make the baseline test suite trustworthy.** Fix the two current router failures, bound search by wall clock,
   control CPU threads, and establish fast and integration CI lanes.
4. **Validate the approved-floorplan workflow.** Add exact fixed-part invariants and rerun the 14-board/4-seed
   baseline with designer replay. Do not quote H1/H1p/H0 as support.
5. **Re-evaluate the own router on the target stratum.** Use the second held-out evaluation, a current FreeRouting
   comparison, quality gates, and explicit unsupported-rule reporting.
6. **Decide the hardware target and park low-return work.** Validate Arc/XPU or state CUDA as the fast-path
   requirement. Keep LLM revision, autonomous floorplanning and further PNS planner work out of the critical path.

The project does not need more candidate ideas right now. It needs one reliable product path whose claims are
reproducible and whose tests exercise the same workflow users are asked to trust.

## Test environment note

The working tree already contained modified fixture `.kicad_pro` files and untracked `.history/` directories
before this review. No source files were changed during the review. Test runs used that working state; the two
reported router failures use generated boards and are independent of those fixture modifications.