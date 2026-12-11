# v5 product and architecture decision (2026-12-05)
Status: current decision (2026-12-05); the Progress list at the end is a log as of that date. How to run the tool: [user guide](../USER_GUIDE.md).

Supersedes the goal, operating model, non-goals and architecture of `docs/history/PCB_ROUTER_SPEC.md` (v4) where they conflict.
The v4 spec and the M0-M10 reports stay as history. Basis: the owner's decisions after review 8 (docs/history/M9_REVIEW.md)
and the project review (docs/history/PROJECT_REVIEW.md).

## Product
Given a schematic and a user-approved frame (a KiCad board holding the outline, mechanical parts and the parts the
user placed: connectors, edge parts, key ICs), place the remaining parts and route a small / mid-size KiCad board,
without moving any part the user placed and without modifying the input files. Report connectivity, whole-board
KiCad DRC, router-caused DRC, unsupported constraints and route-quality metrics.

Also supported: routing an already placed board (`pcbroute auto board.kicad_pcb`).

## What changed from v4
| v4 | v5 |
|---|---|
| Router: plan search executed by KiCad's push-and-shove router (PNS) | Router: our own GPU router (`pcbroute/router/`, M10) is the primary backend; the PNS portfolio is a legacy backend kept for comparison |
| Placement a non-goal | Placement of the non-fixed parts is in scope; the user's placed parts are never moved |
| Claude as the planner / reviser when revision stalls | Optional and experimental (5 wins in 58 rounds); never required to finish a board |
| All board sizes | Small / mid boards; large FPGA / SoC / BGA boards are not qualified (warn, don't promise) |

## Non-goals (this stage)
- autonomous placement of every part;
- large FPGA / SoC / BGA boards unless separately qualified;
- sign-off-quality layout without human review;
- a universal "beats FreeRouting" claim;
- depending on an LLM to complete a board.

## Words used in reports
- `connected`: zero unconnected items (KiCad DRC after a pour refill).
- `router_clean`: zero DRC violations involving the router's tracks / vias.
- `board_clean`: zero unconnected and zero KiCad DRC errors on the whole board.

## Work order (from the project review; algorithm work waits for 1-4)
1. This note; README updated.
2. Backend / CLI contract: router selection honoured for every input, one report shape, the three clean labels,
   existing copper preserved unless `--rip-existing`; CLI tests first.
3. Trustworthy tests: one torch CPU thread, a global timeout, a real deadline inside the router's search, a fast CI
   lane.
4. Fixed-part invariant end to end (exact x / y / rotation / side in the written and routed board); hybrid
   baseline at 4 seeds with designer replay and the three clean counts.
5. Then: placement work against that baseline; a current FreeRouting comparison on the small / mid stratum.

## Progress
- 1 done (3571bfa).
- 2 done for the parts that misled users (636fa3a): board input honours `--router gpu`; options it cannot honour
  (`-c`, `--guides`, existing copper without `--rip-existing`) are refused, not ignored; every command prints
  connected / router_clean / board_clean; `revise` refuses runs it cannot use. Still open: one report schema for
  both backends; constraints and guides carried into the GPU router (until then they are refused).
- 3 done (bc24d89, 19cc183): one torch CPU thread and a per-test timeout in tests/conftest.py; a deadline inside the
  router's Python search loops (the Rust/CUDA loop does not check it yet); `run_drc` no longer rewrites the board
  it checks (it did with `PCBROUTE_REFILL_POURS=1`, including a user's board under `pcbroute verify`); a fast
  GitHub CI lane (156 passed, 37 skipped without KiCad / engine / GPU). Full local suite: 177 passed, 19 skipped,
  ~45 s.
- 4: the invariant is in (e307e8d): placement fails if a frame part is missing or moved; checked through routing.
  Baseline done (docs/history/M9_REPORT.md, "v5 baseline"): 404-453 unconnected per seed over 14 boards vs 137 for replay;
  connected on 11 of 56 runs (replay 6 of 14 boards); 1 board better than replay, 2 tied, 11 worse.
- 2 (rest): report.json has the same top-level fields for every path (b9999d9). Constraints / guides into the GPU
  router: still refused, not implemented.
