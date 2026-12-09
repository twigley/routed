# M3 — Portfolio and selection (2026-11-22)
Status: historical (milestone report, 2026-11-22/24). Describes the legacy KiCad push-and-shove (PNS) path as built then; for how to run the tool today see the README.

**Acceptance: passed.** D3-A best-of-5 CP **0.899** > M2 single-attempt 0.818.

## CP vs k (D3-A, 99 boards, 6 workers)
| k | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| CP@k | 0.818 | 0.879 | 0.879 | 0.889 | **0.899** |

References on D3-A: Freerouting best-of-5 0.80 (PCBWorld), single 0.821 (CADET); CADET best-of-3 0.963;
PCBRouteAgent with LLM revision 0.949. Local Freerouting under our protocol: see M5.

## Wall time vs workers (D3-A, k = 5, 495 candidate jobs)
| workers | 1 | 2 | 4 | 6 |
|---|---|---|---|---|
| wall (s) | 867 | 427 | 267 | 197 |
| speed-up | 1.0× | 2.03× | 3.25× | 4.40× |
| CP@5 | 0.899 | 0.899 | 0.899 | 0.899 |

Core Ultra 7 258V: 8 cores (4 P + 4 LP E-cores, no SMT); each worker drives its own engine process, so beyond
~4 workers the jobs land on the slower E-cores and share them with the engines.

Same seed and k give the same CP@5 at every worker count (results are committed in job-id order).

## Pieces
- Candidates: i = (net order, seed + i), schedule shortest / random / shortest / longest / random
  (`pcbroute/portfolio.py`). Engine seed varies with i as well.
- Selection: Clean Pass first, then PCBWorld potential Φ = −(f_drv + 0.002·WL + 0.1·vias) with unconnected
  items counted as violations (`pcbroute/select/potential.py`). Measured: Φ alone ranks a board with one
  violation and shorter wire above a clean board, so CP must lead. Pareto set helper included.
- `pcbroute route board [-c constraints.yaml] -o out/ [--budget] [--workers] [-k] [--seed]`: constraints →
  working copy → K candidates in parallel → best spliced into the user's original file (KiCad 9 or 10) →
  kicad-cli verify → `out/report.json`. Existing copper is kept and locked (never ripped up) unless
  `--rip-existing`. Verified end to end on the KiCad 10 ecc83 demo (engine and kicad-cli 10 both clean).
