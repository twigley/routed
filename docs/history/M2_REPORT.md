# M2 — Baseline executor (2026-11-22)
Status: historical (milestone report, 2026-11-22/24). Describes the legacy KiCad push-and-shove (PNS) path as built then; for how to run the tool today see the README.

**Acceptance: passed.** Single attempt, seed 0, engine DRC under PCBWorld's DRV protocol (error severity +
dangling via/track + net conflict; unconnected items count as unrouted).

| Split | Boards | CP | Target | Reference (no LLM) | DRV/board | vias/board | s/board |
|---|---|---|---|---|---|---|---|
| D2-A (synthetic) | 128 | **1.000** (kicad-cli 10 verified 1.000, 0 disagreements) | ≥ 0.95 | PCBRouteAgent D2 0.961 | 0 | 2.15 | 0.5 |
| D3-A | 99 | **0.818** | ≥ 0.50 | PCBRouteAgent 0.535 | 0 | 0.75 | 0.7 |
| D3-B (shipped test split) | 10 | 0.40 | report | PCBRouteAgent 0.000 | 0 | 3.8 | 9 |
| D3-B (full medium pool) | 286 | **0.448** | report | | 0 | 2.97 | 28 |

The executor never commits a violating route: every attempt is checkpointed and kept only if it removed a
ratsnest edge without adding DRC items. All remaining failures are unrouted connections.

## Pipeline (`pcbroute/executor/worker.py`)
- Topology: the engine's ratsnest, which KiCad builds as an MST over connectivity clusters (§6.1 baseline).
- Order: shortest estimated net first (alternatives `longest`, `random` for the portfolio).
- Per connection, bounded ladder, walkaround then shove: direct a→b and b→a on every shared layer;
  PNS `finish()` from either end; grid-A* detour through PNS waypoints (§6.4); layer change with the via at
  ½, ¼, ¾ of the way. Then rip-up of the net with the most copper in the 1.5 mm bbox corridor, re-queued
  (≤ 4 per connection, ≤ 12 per board), then up to 5 batch rounds over failed connections.
- Failure packets (§8): endpoints, every attempt with the step that failed, last head position, corridor,
  blocking nets with copper-in-corridor, suggested category.
- Grid A*: 0.1 mm grid in a window around the connection, EDT legality (`clearance + width/2`), 8-neighbour +
  vias, soft corridor penalty; verified optimal against the reference Dijkstra (`tests/test_m2_astar.py`).

## Measured engine behaviour (not in the spec)
1. `get_failure_reason()` is not reset: after a `fix_route(reject_if_stuck=True)` failure it still shows an
   older reason. The executor records the failing step itself.
2. Via insertion: `fix_route(wp, force_finish=False)` + `switch_layer` fails mid-route; committing the first
   leg ending on a via (`set_via_placement` + `require_via`) and starting the second leg from the via works.
3. KiCad 10 omits `(filled_areas_thickness no)`; KiCad 9 then inflates zone fills by min_thickness/2. The
   down-converter restores the token (regression test added).
4. 6 D3-B boards have footprint-level drill-hole findings ("Drilled holes co-located"); they are warnings in
   KiCad's DRC and not counted as DRVs, as in PCBWorld.

## Data
- D3: PCBench → PCBWorld's `prepare_pcbench.sh` chain (KiCad 5→9, DRC filter, guide widths, sort):
  1182 converted, 679 kept, exactly the paper's corpus. DSN/ORP exported for Freerouting.
- D2-A: PCBWorld's generator, test seed 9999, 128 boards (`d2a.json`).
- Needed workarounds in PCBWorld's scripts' environment: repo on `PYTHONPATH`, `PCBWORLD_ENGINE_HOME`,
  `engine/` symlink.

## Update 2026-11-23: via fix
A via placed at a waypoint the route had just been fixed at failed unless the head was `move()`d there first;
this broke most grid-A* detours with a layer change. After the fix (anytime waves, seed 0): D3-A single attempt
0.818 → **0.939**; first 100 D3-B boards 0.56 → **0.85**.

## Update 2026-11-24: profiling-driven speed-up
Profile of a large board (D3-C `0473`, 113 s): 61 % of the time was our Python, mostly drawing obstacles for the
grid-A* window (per-sample disc loops), and PNS `finish()` took ~45 % of ladder time for 1 success in 285 tries.
Changes: vectorised obstacle raster (one pass per segment bounding box), obstacles outside the window are
skipped and the window rim is kept off-limits instead of painting out-of-window obstacles onto the border, pads
drawn half a cell generous (exact-size pads let A* plan paths PNS cannot follow), `finish()` removed from the
ladder (`Budget.finish_last` keeps it available as a last resort), unreachable intermediate guide points skipped.
Result: that board 113 s → ~20 s. Same quality at lower cost: first 100 D3-B boards, single attempt, CP 0.84 vs
0.85 in 124 s vs 205 s; D3-C reaches 6/10 by k = 5–10 in 590 s vs 950 s for the old code (D3-C alone varies by
±2 boards between identical runs).
