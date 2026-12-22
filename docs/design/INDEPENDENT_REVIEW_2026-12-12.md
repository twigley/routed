# pcbroute independent review · 12 December 2026

Reviewed [2c2592c](https://github.com/twigley/routed/tree/2c2592cfb5fbc095e1c93232ea04872242e57214) from a clean Git archive. The installed WSL environment and KiCad 10.0.6 were reused. Local source edits, fixture changes and prior output folders were excluded. This is a software and workflow review. No customer process, applicable standard edition or electrical test plan was supplied.

## Follow-up on 13 December

The findings and measurements below describe the original commit. For changes since the review, see the
[verification and outline options](../REFERENCE.md), [supplier and critical signal checks](SUPPLIER_ELECTRICAL.md),
[paired benchmark and local move protocol](BENCHMARK_PROTOCOL.md) and [placement pilots](PLACEMENT_TRIALS.md).
The pilots do not establish a general routing improvement. The experimental placement options remain off by default.

## Decision

**Keep the existing router. Make fixed-placement routing the reference workflow, and measure how much manual finishing the assisted placer saves.** The strongest evidence supports routing smaller boards where the designer has already settled the important geometry. The largest product risk is that a user can get a reassuring result while an important process limit or mechanical requirement remains unverified.

The [v5 decision](V5_DECISION.md) makes the user-approved frame central. It also excludes fully autonomous placement, universal competitor claims and sign-off without human review. Those boundaries still make sense. The [README](../../README.md) promises routing of all nets and broadly mentions USB. Replace that with the demonstrated workflow, expected failure modes, and explicit limits on electrical performance. A user should know how to find the remaining connections, whether the outline changed and which checks actually ran.

The handoff's seven steps on pages 2–3 are a useful review structure. Its page 8 boundary matters here. Supplier limits, project constraints, vendor guidance and scoring heuristics each need their own evidence. None of the reviewed papers establishes a governing product class.

## Fresh measurements

I ran the archived code with the GPU backend on Intel XPU, JLCPCB selected, one thread each for OpenMP, MKL and OpenBLAS, and stock Windows KiCad demo copies. I used one trial per condition. Wall time includes CLI startup and output checks, excluding the second, independent invocation of `verify --strict`. Some jobs overlapped. This is a diagnostic sample, with no speed ranking or population success estimate.

### Fixed placements, 30-second search budget

| Demo | Wall / reported total, s | KiCad open / errors | Output / original length, mm | Output / original vias | Strict recheck |
|---|---:|---:|---:|---:|---|
| ECC83 | 13.12 / 4.5 | 0 / 0 | 254.7 / 211.0 | 0 / 0 | Pass |
| PIC programmer | 38.25 / 28.4 | 0 / 0 | 1850.1 / 1745.7 | 1 / 6 | Pass |
| StickHub | 42.75 / 32.4 | 18 / 0 | 519.0 / 742.7 | 75 / 87 | Fail |

The two completed routes used about 21% and 6% more track respectively. PIC used five fewer vias. StickHub's shorter length has no comparable quality meaning because connections are missing. The raw search reported 25 unfinished jobs while KiCad and the optional engine both reported 18 unconnected items. These count different things. Use the final KiCad result for board acceptance. StickHub also had pad and pour edge findings attributed to input geometry. The original DRC comparison could not run in the read-only input directories. All three reports recorded `input_checked=false`. Attribution to an original design therefore warrants caution. Output checks did run.

Passing strict verification still allowed warnings. ECC83 had two silk-edge and 15 library-footprint messages. PIC had five library-footprint messages. The separate strict runs agreed with the auto verdict on all three boards.

### Schematic and frame runs

| Input and mode | Budget, s | Wall, s | Outcome |
|---|---:|---:|---|
| ECC83, hint | 30 | 34.04 | All parts placed, no route started |
| PIC programmer, hint | 30 | 38.50 | All parts placed, no route started |
| StickHub, hint | 30 | 83.97 | 30 unplaced, no route started |
| ECC83, fixed frame | 90 | 24.02 | Strict pass, 254.7 mm, zero vias |
| ECC83, hint | 90 | 40.47 | Strict pass, 267.7 mm, zero vias |

These use writable temporary copies. Two additional attempts on read-only ECC83 and StickHub copies failed while rewriting an upgraded frame. PIC also ran on the original copied permissions and exhausted its budget in 43.50 s. The 30-second tests deliberately stress a short budget. The normal default is 30 minutes. The fixed ECC83 frame uses an already populated layout, so success says little about placing a pile of loose parts. Hint mode can move more parts than the normal frame path. The 90-second hint result used 13 mm more copper than the fixed result. This does not establish a general placement penalty.

### Historical evidence and its limits

- The [M9 v5 trial](../history/M9_REPORT.md#v5-baseline-2026-12-06-user-floorplan-stand-in-14-tier-1-boards-x-4-seeds-with-replay) got 11 connected results in 56 runs. All successes came from three of 14 boards. Two succeeded at every seed. Designer replay connected six of 14, with two whole-board clean. Four seeds measure variability within a board. They do not supply 56 independent boards.
- The [M10 record](../history/M10_REPORT.md) lists ten fully routed clean boards in the earlier 25-board held-out evaluation. A later development set reached 32 connected boards out of 43. Different boards, revisions and endpoints prevent interpreting that difference as a gain. Neither is a current strict pass rate.
- The kernel benchmarks (`pcbroute/bench/RESULTS.md`, removed on 2026-12-22, see the git tag `legacy-router-final`) cover older isolated operations. They do not establish a whole-route GPU speedup. No current paired CPU, CUDA or FreeRouting timing was measured here. The existing PCBWorld harness (`pcbroute/bench/pcbworld_bench.py`, removed on 2026-12-22, see the git tag `legacy-router-final`) uses the executor path. Its scores cannot be assigned to the default GPU path.

## Priority findings and tests

### P0 · Supplier profile can miss two published limits

**High confidence.** [standards.py](../../pcbroute/constraints/standards.py#L54) adjusts JLCPCB track width and spacing by copper thickness. The plated component hole table takes layer count alone. [fab.py](../../pcbroute/verify/fab.py) also applies generic copper clearance to different-net SMD pad pairs. Two isolated geometry probes reproduced the discrepancy. They exercised the fab checker directly, without claiming a full KiCad pass for synthetic fragments.

| Probe | Profile and control | Published condition |
|---|---|---|
| Two 1 mm square SMD pads, different nets, front copper, 1 oz, 0.12 mm gap | No finding. A 0.08 mm control failed at 0.10 mm. | [JLCPCB capabilities](https://jlcpcb.com/capabilities/pcb-capabilities/) list 0.15 mm for different-net SMD pads. |
| Two layers, 0.07 mm outer copper, 0.8 mm plated component drill, 1.2 mm circular pad | 0.20 mm ring passed. A 0.16 mm control failed at 0.18 mm. | [JLCPCB PTH table](https://jlcpcb.com/capabilities/pcb-capabilities/) lists 0.254 mm or above for 2 oz. |

Use feature-specific limits and a versioned supplier selection. Distinguish a mandatory minimum, a recommendation and an unknown process. Check both sides of each threshold with a tolerance-aware test. An unmodelled process should remain visible in strict output. A profile hash establishes reproducibility, whereas a dated source and process selection establish applicability.

The earlier review identified missing solder-mask data in the built-in profiles. External data exists. [JLCPCB](https://jlcpcb.com/capabilities/pcb-capabilities/) distinguishes pad spacing by colour and copper weight. [PCBWay](https://www.pcbway.com/capabilities.html) distinguishes mask bridge limits by capability tier and copper weight. Model the actual openings and process options before enabling a blocking check. Pad gap and remaining mask web are different measurements.

### P0 · Make mechanical changes explicit

**High confidence from source.** [CLI attempts](../../pcbroute/cli.py#L182) append 10% and 20% growth candidates under `--hint`. [grow_frame](../../pcbroute/place/run.py#L90) can extend eligible rectangular outlines and associated zones. The next attempt can run after a routing failure as well as a placement failure. The [user guide](https://github.com/twigley/routed/blob/2c2592cfb5fbc095e1c93232ea04872242e57214/docs/USER_GUIDE.md#L130) describes part movement. A designer may reasonably expect the case outline to stay fixed. None of the measured successes needed growth.

Give outline changes their own opt-in flag. Reject unapproved differences in the final Edge.Cuts geometry, including internal cutouts. Show dimension deltas before selection. Test an incomplete first route where a larger board could win, a locked connector and a board with a slot.

### P1 · Fix evidence collection before tuning

**Reproduced.** [suite.py](../../pcbroute/bench/suite.py#L46) reads board `clean_pass` and schematic `best.clean`. [The CLI](../../pcbroute/cli.py#L324) treats routing and fab status separately. On a copy of the ECC83 summary I injected a failed fab result while retaining clean routing. The board scorer returned `clean=True`. A separate mixed error and success group raised `KeyError('clean')`. Resume keys omit the revision, inputs, flags and budget. The harness can reuse a stale result across experiments.

Record process exit, setup failure, timeout, unplaced count, KiCad connectivity, routing DRC, board DRC, selected fab, strict result and wall time independently. Key resume data by a manifest hash. Make missing results explicit failures in the main denominator. Test identical evidence through both report shapes, one missing output and a changed budget. The [PCBWorld preprint](https://arxiv.org/html/2607.05915v1) separates single-run and best-of-five protocols. Publish both where relevant and charge the full retry budget.

### P1 · Correct the meaning of enforced rules

**Reproduced in the GPU parser.** A global 0.9 mm clearance with `severity ignore` raised the search clearance to 0.9 mm and was labelled enforced. Two unconditional minima of 0.6 then 0.3 mm yielded 0.6 mm. [KiCad 10](https://docs.kicad.org/10.0/en/pcbnew/pcbnew.html) evaluates matches in reverse order and retains override semantics for ignored rules. [The GPU reader](../../pcbroute/router/board.py#L307) combines minima conservatively. This can remove valid channels. Conditions missed entirely can also admit invalid routes.

Represent the search approximation separately from the KiCad requirement. Preserve severity, order, matched items and unresolved scope. Test a pair of reversed priorities, ignored overrides, pad exceptions and a layer filter against actual KiCad DRC on copied fixtures. Until equivalent, label these cases approximate.

### P1 · Preserve verification context and return useful failures

- [DRC invocation](../../pcbroute/verify/drc_kicad.py) creates its temporary folder beside the input. All three read-only control directories blocked baseline DRC. [Frame upgrade](../../pcbroute/place/run.py#L18) copies permissions and does not check the upgrade return code. Stage writable copies with all companion rules, validate the upgraded format, and preserve source hashes. Require valid JSON and an actionable diagnostic after any setup error.
- The strict path checks the supplied board. It does not independently establish correspondence with the intended schematic. Zone refill depends on the environment. [KiCad CLI](https://docs.kicad.org/10.0/en/cli/cli.html) exposes parity and refill independently. Record whether they ran. When a schematic is supplied, compare against the correct project on a copy. Use the same refilled snapshot for DRC, fab and reference checks. Test a stale fill and a deliberately mismatched netlist.
- [Schematic attempts](../../pcbroute/cli.py#L208) can spend the whole budget before routing. Report both timeout and unplaced parts. [Router timing](../../pcbroute/router/route.py) records `total_s` before final DRC and quality checks. Add full wall time plus separate placement, setup, search, repair, verification and publication times. Reserve a minimum routing window, then compare completion and elapsed time at 30, 90 and 300 seconds.

### P1 experiment · Optimise for usable routing capacity

[The placer](../../pcbroute/place/placer.py#L831) spreads signal demand over bounding boxes. It omits blocked pad area from capacity and assumes supply nets use pours. [Pin access](../../pcbroute/place/pin_access.py) checks local exits independently. A legal exit can still compete for the same channel or via site as another pin.

Test a capacity map using actual blocked grid cells, escape demand and plane reservations per layer. Compare a small legal move or rotation of an unfixed neighbour against the unchanged layout using a bounded trial route. Keep the option disabled until it wins on unseen boards. [Cypress](https://github.com/NVlabs/Cypress) offers a placement baseline. [Modern Automatic PCB Placement With Complex Constraints](https://scholars.lib.ntu.edu.tw/entities/publication/0793e75a-6b1c-4ab8-b794-2451abb8ae9c) suggests testing pad alignment and power-flow anchors independently. Its reported gains cannot be transferred to this corpus.

### P2 · Make electrical limitations specific

[Quality scoring](../../pcbroute/router/quality.py#L121) credits any other-net adjacent pour. [The named reference check](../../pcbroute/verify/critical.py) is stronger, but centreline samples cannot establish connected return copper or a path through a layer transition. On the incomplete StickHub result, eight inferred pairs had mean coupling of 24.9% and a worst mismatch of 12.88 mm. This is a diagnostic on partial routes, with no confirmed USB class or applicable skew limit.

Use explicit signal identity, reference net, layer pair, impedance target and allowed skew. Mark incomplete pairs ineligible for quality scoring. Test a slit, disconnected same-net islands and a reference transition. [TI SLLA414A, sections 3.4–3.5](https://www.ti.com/lit/an/slla414a/slla414a.pdf) explains the electrical motivation. A performance claim still needs appropriate analysis or measurement.

Defer new HDI via types and yield claims. [Cauwe et al.](https://imapsjmep.org/article/40199-high-density-interconnect-technology-assessment-of-printed-circuit-boards-for-space-applications.pdf) found process-specific qualification differences at two pitches. [Korobkov et al.](https://www.mdpi.com/2411-5134/8/3/77) model via and pad reliability using manufacturing precision. Neither establishes production yield for these boards.

## How to decide the next investment

1. **Release checks.** Close both supplier probes and test mechanical invariants. Run mixed-success and missing-data cases through the benchmark before trusting any new performance headline.
2. **Freeze a benchmark.** Recreate the 14-board development baseline with explicit fixed references, then reserve a fresh unseen set. Pair designer replay, fixed user frames with loose parts, and opt-in hints. Include dead ends and setup failures. Stratify by pad count, pitch, copper layers and density. Use four seeds for stochastic placement and one run for deterministic replay. Record both first attempt and best within the same wall budget.
3. **Use a primary outcome a user can interpret.** Report the fraction of boards with preserved geometry, all required parts, connectivity, zero whole-board errors and a passing declared fab profile. Separately report completion conditional on a clean input and performance on inherited defects. For partial results report unresolved nets, remaining endpoints and measured manual finishing time. Compare length, vias and pair quality only on matched complete routes. Report per-board differences and variability across boards.
4. **Choose the next algorithm by failure stage.** If designer replay fails, investigate routing and plane fragmentation. If replay passes but placement fails, test shared escape capacity. If both pass, optimise copper quality and time. Compare FreeRouting under identical starting copper, rules, zone handling and validation before making a competitive claim.

## Reproduction notes

Use a clean archive of the commit above and ensure Python imports that archive. Use copies of the KiCad 10 demos, not private project files. The commands below show the measured modes. Replace the paths and use separate output folders for each run.

```bash
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m pcbroute.cli auto BOARD.kicad_pcb --rip-existing --router gpu --fab jlcpcb --budget 30s --json -o run-board
python -m pcbroute.cli auto BOARD.kicad_sch --frame BOARD.kicad_pcb --hint --seed 0 --router gpu --fab jlcpcb --budget 30s --json -o run-hint
python -m pcbroute.cli verify run-board/best/BOARD.kicad_pcb --strict
```

For the ECC83 retries use 90s and compare with a second run omitting `--hint`. Use the fixed-board SHA-256 values below to distinguish demo revisions.

| Board | SHA-256 |
|---|---|
| ecc83/ecc83-pp | `dec4d97c6c0e4551e0d42dfa99e27d3cb64979f9d70a3ee0d44c2101881dfceb` |
| pic_programmer/pic_programmer | `aba03b4359e8bf162fe00b27b0d3394f2141acfbd3d43d9cf8e05bf0845d9bd5` |
| stickhub/StickHub | `db314ccb436b237e9c53fdc7bb6f7182914f3ad4b2b90e7358d4b5343172ff86` |
