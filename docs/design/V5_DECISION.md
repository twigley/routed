# v5 product and architecture decision (2026-12-05)

Status: current decision (2026-12-05). The "Progress" list at the end is a log as of that date. To run the tool, read
the [user guide](../USER_GUIDE.md).

This decision replaces the goal, the operating model, the non-goals and the architecture of the
[v4 spec](../history/PCB_ROUTER_SPEC.md) where they conflict. The v4 spec and the M0 to M10 reports stay as history.
The basis is the decisions of the owner after review 8 ([M9 review](../history/M9_REVIEW.md)) and the
[project review](../history/PROJECT_REVIEW.md).

## Product

The input is a schematic and a frame that the user approved. The frame is a KiCad board with the outline, the
mechanical parts and the parts that the user placed (connectors, edge parts, key ICs).

The tool places the remaining parts and routes a small or mid-size KiCad board. It does not move any part that the user
placed. It does not change the input files. It reports these items:

- connectivity
- the design rule check (DRC) of KiCad for the whole board
- the DRC violations that the router caused
- the constraints that the tool does not support
- the quality metrics of the routes

The tool can also route a board that is already placed: `copperway auto board.kicad_pcb`.

## What changed from v4

| v4 | v5 |
|---|---|
| Router: plan search executed by KiCad's push-and-shove router (PNS) | Router: our own GPU router (`copperway/router/`, M10) is the primary backend; the PNS portfolio is a legacy backend kept for comparison |
| Placement a non-goal | Placement of the non-fixed parts is in scope; the user's placed parts are never moved |
| Claude as the planner / reviser when revision stalls | Optional and experimental (5 wins in 58 rounds); never required to finish a board |
| All board sizes | Small / mid boards; large FPGA / SoC / BGA boards are not qualified (warn, don't promise) |

## Non-goals (this stage)

- autonomous placement of every part;
- large FPGA / SoC / BGA boards unless separately qualified;
- sign-off-quality layout without human review;
- a universal "beats FreeRouting" claim;
- depending on an LLM to complete a board.

## Result words in reports
- `connected`: zero unconnected items (KiCad DRC after a pour refill).
- `router_clean`: zero DRC violations involving the router's tracks / vias.
- `board_clean`: zero unconnected and zero KiCad DRC errors on the whole board.

## Work order

This order comes from the project review. Algorithm work waits for steps 1 to 4.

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
  it checks (it did with `COPPERWAY_REFILL_POURS=1`, including a user's board under `copperway verify`); a fast
  GitHub CI lane (156 passed, 37 skipped without KiCad / engine / GPU). Full local suite: 177 passed, 19 skipped,
  ~45 s.
- 4: the invariant is in (e307e8d): placement fails if a frame part is missing or moved; checked through routing.
  Baseline done ([M9 report](../history/M9_REPORT.md), "v5 baseline"): 404-453 unconnected per seed over 14 boards vs 137 for replay;
  connected on 11 of 56 runs (replay 6 of 14 boards); 1 board better than replay, 2 tied, 11 worse.
- 2 (rest): report.json has the same top-level fields for every path (b9999d9). Constraints / guides into the GPU
  router: still refused, not implemented.
