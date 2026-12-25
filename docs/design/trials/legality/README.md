# Placement legality rerun

13 December 2026

**Keep capacity, pad alignment and power anchors opt-in.** Improved placement legality removed the OtterCast J1/R72 short. No automatic placement in the nine diagnostic routing runs passed strict verification.

## Placement results

The [measurements](placements.csv) cover 14 development boards with four placements each. Only 51 of the 56 combinations had a result in the pilot. Blank before counts mark the five missing observations. Each finding counts once per run, so persistent defects on the same board can appear four times.

| Matched result | Original | Rerun |
|---|---:|---:|
| KiCad error-severity findings across 51 placements | 1,352 | 511 |
| Shorting findings across those placements | 299 | 12 |
| Fixed baselines with zero KiCad errors out of 14 | 3 | 4 |

All remaining shorts occurred on PocketMage, three per variant involving only frame items. On the M.2 fixed baseline the count of KiCad errors fell from four to zero. OtterCast capacity still has 11 errors despite the short disappearing. The totals reflect several geometry and connectivity corrections together. They cannot isolate the effect of a single change.

Across all 56 placements, 480 errors involved only frame items and 56 involved a single movable reference. None met the blocking rule. Sixteen placements had no KiCad errors. The only missing footprint assignments were H1 and H2 on Eurorack in all four variants. Those four placements cannot proceed even though none of their KiCad errors require a move. All frame checks passed.

| Switch | Boards with changed poses | Changed references across boards |
|---|---:|---:|
| Capacity | 13 | 1,467 |
| Pad alignment | 10 | 59 |
| Power anchors | 7 | 35 |

`footprints` counts written footprint objects. `unique_refs` counts distinct reference labels. Shared labels can collapse multiple objects in the pose comparison, which uses references. `frame_only` means all reported items map to the frame. `within_movable` means they map to a single movable reference. `blocking` counts position-sensitive errors a move could address. Open connections are tracked separately from violations.

We discarded an incomplete CM4 alignment export missing 17 references. We reran it separately and compared the exported netlists across variants for both boards run with independent exports, CM4 and Bitaxe. They matched after excluding export timestamps. On each other board the variants shared a source netlist.

## Does the schematic workflow reach routing?

We ran `auto` on the two schematics using the staged designer replay frames, which lock every footprint. Each got a 120 s budget, the GPU router, JLCPCB settings, its donor board and no agent. Both returned exit 2 after routing. The time budget includes work outside the search and is not a hard process timeout.

| Replay | KiCad errors retained before routing | Blocking | Remaining opens |
|---|---|---:|---:|
| Mushak Micromouse | 16 footprint type mismatches, 16 copper-to-edge errors, 7 courtyard overlaps | 0 | 158 |
| Pico Ice rev3 | 2 footprint type mismatches, 2 starved thermals | 0 | 160 |

The earlier 19 Mushak copper-to-edge errors came from a different placement run. Here KiCad reported 16 and all 16 remain visible. The seven overlapping courtyards in the replay involve locked parts. This test checks whether routing starts. The strict checks on the output still matter.

## Routing evidence

The [nine diagnostic routes](routes.csv) used the placed boards directly, with seed 0 and a 20 s search allowance, followed by separate strict verification. All nine preserved their frames. **None passed strict verification.** Stereo HAT lacked an engine result on both runs and failed fabrication checks. Werkzeug and Mushak also failed fabrication checks. M.2 passed fabrication checks with no KiCad errors and still had opens.

| Board | Fixed opens | Capacity | Alignment | Power anchors |
|---|---:|---:|---:|---:|
| Stereo HAT | 54 | 67 | — | — |
| Werkzeug | 94 | 93 | — | — |
| M.2 PCIe adapter | 27 | 26 | 28 | — |
| Mushak | 140 | — | — | 150 |

M.2 fixed and alignment had identical poses. A one-open difference appeared even with the same placement, so the one-open gains elsewhere are inconclusive. These are timed searches under varying load. The [PMW3360 C1 probe](nudge.json) moved C1 by +0.25 mm along X. Both passed with 13 vias. Length fell from 267.5 to 267.1 mm, reversing the direction seen in the pilot. There is no reproducible advantage yet.

## Router controls

Both routers passed strict verification on the same two small PCBench controls with zero vias. Each had a 60 s allowance. FreeRouting 2.1.0 used a ten-pass limit. The projects ignored 14 checks. This is limited evidence on two easy boards.

| PCBench board | Copperway length (mm) | FreeRouting length (mm) |
|---|---:|---:|
| 0004 S1G Mod JST Adapter | 53.544 | 61.342 |
| 0005 AVR Playground hello world | 123.245 | 135.594 |

## Reproduction and limits

Follow the [pilot instructions](../README.md) with the [screen driver](../screen.py) and the placement fixes following `3f895d5`. Use the recorded revisions, KiCad 10.0.6, Intel XPU and JLCPCB. Run all four arms to completion. Each uses one restart, 400 iterations and seed 0. The fixed arm pins a subset of components and places the rest. It differs from the fully pinned replay above.

We repeated affected cases as geometry and net class changes landed. We checked saved placement summaries against KiCad JSON and applied the final blocking rule to the saved error items across all arms. Timings include concurrent jobs. For diagnostic routes we allowed 260 s for the process and 240 s for verification, increasing the process limit to 360 s for the C1 probe. Only the search budgets should be compared with the pilot.

A missing footprint or unplaced part also stops routing. A zero blocking count alone does not establish a clean board. The placer uses project net classes and conservative geometry for some shapes. KiCad remains necessary for custom rules and interactions with existing copper. Before enabling a switch, repeat on clean boards with multiple seeds, identical-placement controls and alternating route order. Compare strict passes first, then vias and length on pairs that both pass.
