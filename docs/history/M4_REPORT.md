# M4 — Differentiable planner (2026-11-23)
Status: historical (milestone report, 2026-11-22/24). Describes the legacy KiCad push-and-shove (PNS) path as built then; for how to run the tool today see the README.

## What it is
`pcbroute/planner/`: 1 mm gcell grid with per-layer edge capacity from a 0.2 mm blockage raster;
per connection L- and Z-shaped candidates (2 offsets each way) × layer assignments (one layer, or H/V on
different layers with vias at bends); Gumbel-softmax choice over candidates, expected demand by `index_add`,
loss = w_o Σσ(sharp·(d − cap − shift)) + w_v E[vias] + w_l E[WL] + w_h Σ hist·d; Adam; M restarts batched.
Plans feed the executor as (a) congestion-ranked net order, (b) per-connection waypoints tried after the direct
line, (c) the soft corridor for the grid A* detour and rip-up search.

## Tuned hyperparameters (logged per run in `summary`/plan output)
| | DGR start | PCB value | Why |
|---|---|---|---|
| w_overflow / w_via / w_wl | 500 / 4 / 0.5 | 500 / 4 / 0.5 | kept |
| overflow term | σ(d − c) | σ(6·(d − c − 0.5)) | DGR's form charged ~50 per track *below* capacity (more than a via), so plans hopped layers: 26–29 expected vias on a 38-connection board; now in-capacity use is ~free |
| pin-access edges | counted | excluded | every connection was charged for its own pads' blockage (17 overflowing edges → 0) |
| iterations | 1000 | ≤ 300, early stop at < 0.1 % loss change per 50 | converges in ~150 on D3 boards |
| lr, τ schedule | 0.3, ×0.9/100 | same | |
| history weight w_h | — | 20 | M5 |

## CPU vs XPU (Arc 140V, WSL2)
- Agree within tolerance (`tests/test_m4_planner.py`: ≥ 95 % identical choices, loss within 1e-3, equal vias).
- Two PyTorch-XPU defects found and worked around: multi-tensor Adam (`foreach=True`) kills the device
  (`UR_RESULT_ERROR_DEVICE_LOST`); `F.one_hot` returns all-zero rows for some entries.
- At D3 scale the GPU is slower (launch overhead; InstantGR's warning): planning runs on CPU in worker processes
  (0.1–0.2 s per board warm). The first measurement's 3.4 s/board was XPU initialisation in the main process.

## Executor fix found while tuning (helps planner and baseline)
Placing a via at a waypoint the route has just been fixed at fails unless the head is `move()`d there first.
Grid-A* detours and plan waypoints with layer changes were failing on this. D3-A single attempt 0.818 → 0.939.

## Results (anytime waves: candidate i only for boards still failing; planner only plans those)
D3-A, 99 boards, 6 workers, after the via fix:
| k | 1 | 2 | 3 | 4 | 5 | wall |
|---|---|---|---|---|---|---|
| M2 orders | 0.939 | 0.960 | 0.960 | 0.960 | 0.970 | 39 s |
| planner | 0.939 | **0.970** | 0.970 | 0.970 | 0.970 | 46 s |

D3-B first 100 boards (before the via fix): M2 0.56 / 0.63 / 0.67 (k = 1/3/5, 1672 s);
planner 0.56 / 0.62 / **0.71** (1689 s). After the via fix:
| k | 1 | 3 | 5 | wall |
|---|---|---|---|---|
| M2 orders | 0.85 | 0.88 | 0.91 | 403 s |
| planner | 0.85 | **0.90** | 0.91 | 411 s (+2 %) |

Full D3-B medium pool (286 boards) and D3-C (10 large boards), same protocol:
| split | arm | CP@1 | CP@3 | CP@5 | wall |
|---|---|---|---|---|---|
| D3-B 286 | M2 orders | 0.766 | 0.825 | 0.857 | 2593 s |
| D3-B 286 | planner | 0.769 | **0.846** | **0.867** | **2550 s** |
| D3-C 10 | M2 orders | 0.4 | 0.4 | 0.5 | 1449 s |
| D3-C 10 | planner | 0.4 | **0.5** | 0.5 | 1576 s |
On the 62 D3-B boards that candidate 0 fails: planner 20 vs 15 clean by k = 3, 26 vs 23 by k = 5.
(CP@1 differs by one board between identical candidate-0 configurations: the per-board time budget makes
results slightly load-dependent.)

Verdict (D3-A, first 100 D3-B): with the shared executor fix, the planner is never worse than M2's orders at any k on D3-A or D3-B and
is ahead at intermediate k (D3-A k = 2–4, D3-B k = 3), for 2–15 % more wall time; at k = 5 both tie. The margin
is one board per split, i.e. within run-to-run noise. The via fix (+12 to +29 points) dwarfs the planner.

## Tuning round 2 (2026-11-23): what the planner should vary
Test set: the 62 D3-B boards that the unplanned first candidate fails (anytime waves, 6 workers).
| variant | clean by k = 3 | clean by k = 5 | wall |
|---|---|---|---|
| M2 orders, no planner | 15 | 23 | |
| planner, 1 mm gcells (round-1 default) | 20 | 26 | |
| via weight 20 (fewer planned vias) | 21 | – | 1537 s |
| 0.5 mm gcells | 24 | – | 1124 s |
| 2 mm gcells | 24 | – | 1181 s |
| **mixed 0.5 / 2 / 1 mm across restarts** (new default) | 23 | **27** | 1645 s (k = 5) |

Variants are within ±2 boards of each other; every one beats unplanned retries. Mixing grid sizes was the most
robust (diversity across restarts), so it is the default (`planner/plan.py: DEFAULT_SIZES`).
Validation with the new default: D3-A 0.939 / 0.970 / 0.970 (k = 1/2/5, 62 s); full D3-B 0.766 / **0.850** /
**0.867** (k = 1/3/5, 2654 s) vs unplanned 0.766 / 0.825 / 0.857 (2593 s).

`pcbroute route` and `auto` now use the same anytime scheme: one unplanned candidate, then k − 1 planned
candidates (mixed sizes) only if it fails (`portfolio.run_waves`; `--no-planner` to disable).
