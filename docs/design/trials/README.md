# Placement experiments and router comparison

See the [placement legality rerun](legality/README.md) for corrected geometry, net class spacing and the new routing decision. The results below describe the original pilot.

13 December 2026 · source `3f895d560093efe516b31f393263127b20550348` · KiCad 10.0.6 · Intel XPU · JLCPCB profile

**Keep the three placement switches off by default.** No changed automatic placement in the routed sample passed strict verification. The strongest result is a failure that a wirelength score misses. On OtterCast Audio V2 the capacity option reduced estimated wirelength by 0.1 mm while introducing a KiCad short between J1 pad 1 (GND) and R72 pad 1 (+3V3). The fixed, alignment and power placements each had zero shorting violations. They still had other errors.

## Priorities

1. **Check placement legality before spending time on routing.** [The placement summary](../../../pcbroute/place/run.py) counts selected violation types. It omitted the OtterCast short, which appeared in the full KiCad DRC JSON. Preserve error counts and the involved references, distinguish violations inherited from fixed parts from newly introduced ones, and reject new pad shorts before selecting a placement. Add the J1/R72 case as a regression test. A successful frame check only establishes that the frame constraints were preserved.
2. **Measure how often each change helps on clean inputs.** Separate fixed-frame and importer problems from movable-part errors. Confirm required footprints and check the input against the supplier profile. Repeat the same placement as a control and rotate routing order across multiple seeds. Count strict passes first, then compare copper length and vias on pairs that both pass.
3. **Defer combined switches.** None demonstrated a repeatable strict-pass gain individually. Keep the single-component probe available to test specific hypotheses. A power-anchor move also needs an electrical check of the affected supply and return paths.

## Placement screen

The 30-minute screen completed 51 of 56 placements. All 14 fixed baselines finished, including CM4 (461 s) and RP2040 Base (547 s). The remaining cases at the cutoff were capacity on CM4 and both refinements on CM4 and RP2040 Base. These five missing measurements are excluded from paired denominators. The cutoff was chosen during the run to bound exploration. The missing cases are among the largest boards.

| Switch | Completed pairs | Boards with changes | Footprints moved | Changed boards with error-free baseline |
|---|---:|---:|---:|---:|
| Capacity | 13 | 11 | 947 | 2 |
| Pad alignment | 12 | 8 | 25 | 0 |
| Power anchors | 12 | 6 | 25 | 0 |

Only Stereo HAT, Werkzeug and PMW3360 had zero error-severity violations on their fixed placements. Both refinements left all three unchanged. Their routing value on clean inputs is unresolved. All completed placements preserved the frame and reported zero unplaced parts. On PocketMage, capacity reduced estimated wirelength by 7.1 mm while the short count rose from 56 to 62. On RP2040 Base it fell from 24 to 20, with five more hole clearance errors. These counts describe the generated placements, not the original designers’ boards.

The [placement data](placements.csv) record board revisions, footprint counts, changed poses relative to the fixed variant, half-perimeter wirelength (HPWL) in mm, elapsed placement time, frame check, unplaced parts, missing footprint references, relaxed preferences and error-severity DRC counts. An empty errors field means KiCad reported no error-severity violations in the placement report. Open connections are expected at this stage. These historical development boards were used for exploration and do not form a blind test set.

A separate comparison counted the full multiset of footprint references and library identifiers, including repeated names, and compared location, rotation and side. AM32 fell back after relaxing congestion spacing. Its capacity placement took 336.58 s versus 35.66 s for fixed and produced the same positions. Pico ICE also relaxed congestion spacing. Eurorack reported missing H1 and H2 in every variant.

## Paired route results

The numbers below are KiCad unconnected items after routing. A lower number is better. Each row used one fixed placement as its control. Blank cells were not run. The [route data](routes.csv) preserve verification status, timing and error counts. All nine outputs preserved their respective input frames. None passed strict verification.

| Board | Fixed | Capacity | Pad alignment | Power anchors | Other findings |
|---|---:|---:|---:|---:|---|
| Stereo HAT | 73 | 67 | | | Both failed fab. The optional engine could not parse either board. |
| Werkzeug | 91 | 95 | | | Both failed fab. The direction reversed from the [earlier pilot](../PLACEMENT_TRIALS.md). |
| M.2 PCIe adapter | 29 | 32 | 30 | | Fab passed. Fixed and alignment had four courtyard errors, capacity had three. Alignment moved R4. |
| Mushak Micromouse | 153 | | | 150 | Both failed fab and retained 35 KiCad errors. Power moved R19, C28, A1 and FB1. |

These were short diagnostic runs selected because placements changed. A single timed run can vary with host load. Placement workers ran concurrently, GPU routing jobs ran serially and verification took additional time. The optional engine returned a parser error on Stereo HAT (verify exit 1). The remaining seven runs returned verification failures (exit 2). The independent KiCad reports provide open counts in both cases. Partial track lengths do not measure the cost of a complete route.

### Local move

On a disposable PMW3360 fixed placement, the [trial probe](../../../pcbroute/bench/trial_move.py) moved C1 by +0.25 mm on X with a 1 mm assembly gap. Both [runs](nudge.json) passed strict checks with nine vias. Routed length increased from 258.0 to 258.4 mm. The earlier pilot saw a 0.8 mm spread on identical placements under a different budget. This single pair gives no reason to apply the move. Mechanical and electrical approval for a real design remains separate.

### Independent router comparison

Two consecutive PCBench cases following the [Grove pilot](../BENCHMARK_PROTOCOL.md) were tested with the original unrouted KiCad boards for pcbroute and matching DSNs for FreeRouting 2.1.0. The existing runner (`pcbroute/bench/freerouting_runner.py`, removed on 2026-12-22, see the git tag `legacy-router-final`) used ten passes and imported each SES into the corresponding board. Both routers had a 60 s allowance. The timers cover different operations, so this comparison makes no speed claim.

| PCBench ID | pcbroute mm | FreeRouting mm | pcbroute reduction |
|---|---:|---:|---:|
| 0004_S1G-Mod_JST_Adapter | 53.544 | 68.341 | 21.7% |
| 0005_AVR-Playground_hello_world | 123.245 | 135.576 | 9.1% |

All four outputs passed the project’s strict KiCad, engine and fab checks with zero vias. Lengths come from the same verifier’s engine field. A separate direct engine read of the KiCad 10 JST output failed on file version, so use the verifier’s compatibility path consistently. The projects report 14 ignored KiCad checks each, and schematic parity was not requested. These two small examples support interoperability and show shorter routes on these inputs only.

## Reproduction

Start with the source revision above, the [screen driver](screen.py) from this directory, the matching local corpus revisions and a fresh working directory. Use the project Python environment. The driver reproduces the reduced experiment with one initial 400-iteration solve per arm, one restart, seed 0, the usual fallback logic, no agent, and the same upgraded frame and netlist for all variants. It overrides the restart count only in the worker process. The 90 s value belongs to the staged suite configuration. The separate screen has no solver deadline.

```bash
export PYTHONPATH=/path/to/frozen/source
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m pcbroute.bench.paired "$PYTHONPATH/.work/corpus" stage --budget 90s --timeout 210
python /path/to/trials/screen.py
python -m pcbroute.bench.trial_move screen/pmw3360-breakout/fixed/*.kicad_pcb \
  --frame stage/pmw3360-breakout_fixed.kicad_pcb --ref C1 --dx 0.25 --budget 20
```

The driver runs to completion unless stopped externally. The recorded screen used a separate 30-minute cutoff. A fresh PMW3360 run with this driver reproduced the original HPWL, pose counts, changed counts, switch logs and frame checks for all four arms.

For each row of routes.csv, set CASE and ARM to the first two fields. Use a fresh output directory per run. The suite wrapper used a 120 s external auto timeout and a 90 s verify timeout. Run verification even on partial outputs. The 20 s search allowance excludes some setup and reporting work.

```bash
python -m pcbroute.cli auto screen/"$CASE"/"$ARM"/*.kicad_pcb --seed 0 --budget 20s \
  --fab jlcpcb --rip-existing -o "routed/$CASE/$ARM"
python -m pcbroute.cli verify routed/"$CASE"/"$ARM"/best/*.kicad_pcb --strict --fab jlcpcb
```

For the PCBench rows, use `processed_v9_guide_v3_unrouted.kicad_pcb` under each ID in `.work/data/pcbench/exacad_sorted_dsn`, omit `--rip-existing` and set `--budget 60s`. Use `freerouting_runner._one((board_id, output_directory, 60, 10))` for the DSN arm and verify both outputs as above.
