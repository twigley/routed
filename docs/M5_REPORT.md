# M5 — Scripted revision and history costs (2026-11-23)
Status: historical (milestone report, 2026-11-22/24). Describes the legacy KiCad push-and-shove (PNS) path as built then; for how to run the tool today see the README.

## Result on the full D3-B medium pool (286 boards)
`pcbroute bench --split D3-B --part train --revise 5 --k 3 --planner` (6 workers, 300 s per candidate,
board rules only, PCBWorld DRV protocol, engine DRC):

| | CP |
|---|---|
| round 0 (3 candidates: unplanned + 2 planned) | 0.871 |
| after round 1 (patch + history) | 0.892 |
| after round 2 | **0.902** (rounds 3–4 add nothing; patience 2) |
| wall | 5512 s |

**Acceptance: passed** (D3-B CP ≥ local Freerouting under the same protocol).

Local Freerouting 2.1.0 on the same 286 boards (`--compare freerouting`: PCBWorld's DSN export, `-mp 10`, 4 GiB
heap, 600 s per board, SES injected into the unrouted board, same engine evaluator):
| | CP | fully connected | note |
|---|---|---|---|
| Freerouting, strict (PCBWorld DRV protocol) | 0.455 | 0.689 | 36 failing boards only have "Track has unconnected end" (dangling stubs, promoted to DRV by PCBWorld) |
| Freerouting + KiCad dangling-track/via cleanup | 0.647 | | matches CADET's reported Freerouting @1 on D3-B (0.656) |
| pcbroute, single attempt (M2/M4) | 0.766 | | |
| **pcbroute, scripted revision** | **0.902** | | no DRVs on any board |
Freerouting: 13 of 286 boards hit the 600 s limit; mean 74 s per board on 4 workers (5509 s wall).
pcbroute revision: 5512 s wall on 6 workers (each board's rounds run sequentially inside one job).

## How
- `revise/rules.py`: failure packets → patch: failed nets first, then each failed net ahead of the nets that
  blocked it, shove-first for blocked connections, +1 gcell corridor for no-room failures, history regions,
  placement flags for pin-escape failures. Patches accumulate across rounds and keep guide fields.
- `revise/history.py`: PathFinder history on gcell edges inside failure corridors, 1.15^round capped at 8,
  never decayed; planner loss gains w_h · Σ h_e · d_e (w_h = 20).
- `revise/loop.py`: rounds of k candidates with the patch and history; stop at the first clean candidate, after
  `rounds`, or when the best Φ has not improved for 2 rounds. Candidates run in parallel when given workers
  (`auto`, `route`), sequentially inside one bench job otherwise.
