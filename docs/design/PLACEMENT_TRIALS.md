# Placement trials, 13 December 2026

**Keep all three switches off by default.** This is a development pilot. A single outer seed on two known boards can expose integration problems but cannot rank the algorithms.

## Method

The [paired staging tool](../../copperway/bench/paired.py) copied the corpus projects and retained source footprints. It pinned mechanical parts, connectors and ICs in the frame. The PMW3360 breakout used seven pinned references among 20 designer parts. Machdyne Werkzeug used 19 among 56. Both are two-layer boards. The source revisions were `cd8874d863a454403262b8525a7f16351b66f0b8` and `567c961c969ffb72cac603f642b55aa5626c0b36`, respectively.

I ran the working tree based on `2c2592c` in WSL with an Intel XPU, KiCad 10.0.6 and the JLCPCB profile. Each job had a soft 90 s auto budget and a 180 s process timeout. The harness ran strict verification separately. Schematic parity was not requested. The two suites overlapped on the same host. Times show observed costs only. They cannot establish a speed advantage. The harness records source hashes at suite launch. Development continued during the pilot, including a fix for power move rounding before the power run. Freeze the code and run sequentially to reproduce the comparison under controlled conditions.

| Variant | Experiment |
|---|---|
| fixed | Baseline with all three switches off |
| capacity | `COPPERWAY_PLACE_CAPACITY=1` discounts space occupied by pads, keep-outs and cutouts in the congestion estimate |
| align | `COPPERWAY_PLACE_ALIGN=1` tries small legal moves to align the pads of two-terminal signal nets |
| power | `COPPERWAY_PLACE_POWER_ANCHORS=1` tries small legal moves toward declared supply outputs or fixed connector fallback pins |

The [follow-up experiment](trials/README.md) checks changed poses and full KiCad errors, then routes selected layouts under an equal search allowance.

## Results

The table gives auto wall time, excluding the separate strict check. Open items come from KiCad. The wirelength estimate is the placer’s half-perimeter wirelength (HPWL). A partial route's length cannot be compared with a complete route's length.

| Board | Variant | Auto s | HPWL mm | Open items | Strict | Routed mm | Vias | Run ID prefix |
|---|---|---:|---:|---:|---|---:|---:|---|
| PMW3360 | fixed | 77.96 | 223.4 | 0 | pass | 258.1 | 12 | d2831b819438 |
| PMW3360 | capacity | 70.14 | 223.4 | 0 | pass | 258.7 | 11 | f229e2a04b70 |
| PMW3360 | align | 109.39 | 223.4 | 0 | pass | 258.9 | 11 | 7bef9383ecec |
| PMW3360 | power | 87.70 | 223.4 | 0 | pass | 258.1 | 12 | 607da788b3c9 |
| Werkzeug | fixed | 99.68 | 984.5 | 73 | fail | — | — | c439b5b5b9f1 |
| Werkzeug | capacity | 123.84 | 981.5 | 68 | fail | — | — | d8f419342020 |

**PMW3360.** Capacity changed the estimated peak demand-to-capacity ratio from 0.65 to 20.91. This reflects a different denominator. It does not show that the board became more congested. All three variants left every footprint at its baseline pose. Alignment and power each recorded zero accepted moves in each of the four internal seeds (0, 1, 2, 3). Small differences in routed length and vias on identical placements show why this pilot cannot credit a placement switch for a routing gain.

**Werkzeug.** The baseline already fails the selected supplier check on nine input plated pads. The reported worst feature was U1 pad 57 on GND at (123.725, 123.725) mm. Its measured 0.15 mm ring is below the selected 0.18 mm floor. Count this as a failed strict result. Correct the input or confirm an appropriate process before using this case to judge whether placement alone can deliver a strict pass.

Capacity changed 33 footprint poses on Werkzeug. Its first placement hit the soft cutoff and took 65.0 s. The baseline took 45.3 s without hitting that cutoff. Both runs exceeded the total budget and neither finished routing. Five fewer unconnected items in this pair warrant a repeat with a frozen source tree and a longer budget. The time limit, different restart counts available and overlapping work prevent a causal conclusion.

Every reported job finished one attempt, preserved its frame and returned zero KiCad error-severity violations. Connectivity and fabrication checks account for the failed strict results. The run table excludes setup trials with host thread defaults and a different source revision. For the next experiment, sample several boards where the two refinement switches accept moves. Compare their selected footprint poses, then pair route outcomes under identical conditions.

## Reproduction

Start in a fresh directory for benchmark results. The fixed, capacity, align and power runs share one staged frame for each board. The following commands reproduce the matrix. They use the active Python environment for both placement and verification.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m copperway.bench.paired .work/corpus stage --boards pmw3360-breakout machdyne-werkzeug --budget 90s --timeout 180
python -m copperway.bench.suite stage/paired.yaml pmw-results --cases pmw3360-breakout --variants fixed capacity align power --seeds 0
python -m copperway.bench.suite stage/paired.yaml werkzeug-results --cases machdyne-werkzeug --variants fixed capacity --seeds 0
```

Inspect `results.jsonl` and the manifest of each job. The placement logs under `framed_s*/placed/placement.json` contain `experiments.enabled` and `moves_by_seed` for enabled experiments. Move counts apply to internal placement restarts, not separate route trials. Capacity changes the congestion map and does not use the move pass. Compare the final footprint positions on the selected board as well as these internal counts.
