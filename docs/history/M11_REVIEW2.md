# M11 second external review (2026-12-10): Gemini 4 Neon and GPT-6.2 Astra on commit edc2b6d

Cost $0.88 + $1.28. The answers below are unedited; treat their claims as unverified unless listed here.

## Checked
- `_room` keeps about 3x the needed margin (dilation by `extra_cost` plus erosion by `extra`). Experiment with the dilation
  removed (the 3070 machine, not applied here): narrow supply aioc 0.47 -> 0.27, otter 0.58 -> 0.26, veml7700 0.14 -> 0.09,
  adsbee 0.08 -> 0.06, pic 0.08 -> 0.02; 0 unrouted, no new DRC errors.
- Length-tuning bumps overlap their own legs (measured on aioc and otter pair nets): `_bump` leg spacing is 4 grid cells.
- `_pairs` matches HEATER+/-, SPK+/-, LED+/- (run).
- By reading the code: `_pull` and `_room` ignore a larger netclass clearance; pair jobs get `pad_ok` from the start;
  `write` removes locked tracks too; output directory = input directory overwrites the board; `via_ratio` compares routed
  vias with all of the designer's; no outer-layer preference when both sides have a pour; voltage spacing treats the other
  net as 0 V.
- Not checked: everything else.

## Work list (agreed 2026-12-10)
| # | Finding | Status |
|---|---|---|
| 1 | Widening demands about 3x the needed room (`_room`) | done: narrow supply share aioc 0.47 -> 0.27, otter 0.58 -> 0.26, veml7700 0.14 -> 0.09, adsbee 0.08 -> 0.06, pic 0.08 -> 0.03; 0 unrouted, no new DRC errors |
| 2 | `_pull` / `_room` ignore a larger netclass clearance | done: shared `_others` (same run as 1; the clearance case itself is checked by the test only) |
| 3 | Output directory = input directory overwrites the board | done (refused) |
| 4 | Locked tracks and vias are deleted | done (refused before routing; keeping locked copper not built) |
| 5 | Length-tuning bumps overlap their own legs | done: legs at least width + clearance apart, a bump keeps that from its net's other copper; overlapping pair segments aioc 2 -> 0, otter USB_N 2 -> 0 (three 0.1 mm stubs left on otter USB_P where two connections join: not bumps, also in the base) |
| 6 | `+/-` names (speaker, LED, heater) treated as signal pairs | done |
| 7 | Pair jobs may use vias in SMD pads from the start | done: last resort, in legalisation only; otter pair vias in SMD pads 1 -> 0 (board 9 -> 8), coupled 0.721 -> 0.703, aioc 0.72 unchanged; five boards 0 unrouted, no new DRC errors |
| 8 | `via_ratio` compares routed vias with all of the designer's | done |
| 9 | Ground return: no layer preference with pours on both sides; dropped stitching vias not replaced | step 1 (cost on one side) tried, not kept: mixed, numbers below; step 2 done: a collided stitching via moves instead of being dropped, numbers below |
| 10 | aioc pair length mismatch stays 1.54 mm although the router counts the pair as tuned (router and scorer measure differently) | done: both counted a net's whole copper (the router as path cells), side branches included (second connector pin, pull-up). Both now use `pair_lengths`: copper path between the parts both nets connect, pad centre to pad centre, pins of one part averaged (via barrels not counted). Same measure before -> after: aioc 1.72 -> 0.05 mm, otter 0.43 -> 0.02 mm (the old figure said 0.03); five boards 0 unrouted, no new DRC errors |
| 11 | Short overlapping stubs on otter USB_P near the connector (0.05-0.11 mm, not tuning bumps) | done for stacked segments: two connections running together were written twice (otter USB_P 0.05 and +3V3 0.87 mm, aioc USB-DP / USB-DN / GND); `drop_doubles` writes them once: none left on otter or aioc (but the added spoke of row 17), five boards 0 unrouted, no new DRC errors. Not done: two connections leaving pad J1 B6 side by side 0.08 mm apart (merged copper, would need a re-route) |
| 12 | "New" DRC errors were counts by type subtracted; a failed input DRC counted nothing; the CLI reported success with open connections or new errors | true, fixed: compared by type + items + position; failed input DRC counts every error (`input_checked`); `result` in report.json, a plain message, exit 2. On aioc this shows 1 introduced starved thermal the count hid (the 3070 machine) |
| 13 | Voltage spacing: +24 V against -24 V got the 24 V spacing | true, fixed: the larger of two opposite rails carries the sum (one clearance per net, so against every neighbour) |
| 14 | Non-scan `search` could return a path not starting in `src` | true (by reading; test forces it), fixed. The end in `dst` was already right |
| 15 | Any large pad on a 6+ pad footprint took vias (connector shields, module castellations) | true, fixed (`exposed_pads`): central pad or a tab larger than all other pads together. Left: a few card-socket / USB pads that sit centrally stay exempt. Of the five boards only adsbee's exemptions change (43 Pico module pads); its routing is identical |
| 16 | A collided design via on its own pad (near the end of a long one, free-standing to the circle test) could be moved off it | done: kept or dropped where it is; five boards 0 unrouted, no new DRC errors, routing unchanged; otter stitching 24 kept / 18 moved / 0 dropped -> 24 / 16 / 2 (vias in SMD pads 9 -> 8), other boards the same |
| 17 | aioc: our routing adds a starved thermal (U1 pad 2, so not ready to order) | done: only a one-spoke pocket of pour can reach that pad (the designer's board too); KiCad counts a track from the pad into the pour as a spoke, and ours stopped at a tee. `thermal_spokes` adds such a track for a newly starved pad, into pour that reaches another pad / via of the net, kept only if the DRC has fewer new errors: aioc new errors 1 -> 0 (16 -> 15), other four boards unchanged |
| 18 | Picture review: otter loses 2 of the designer's 6 vias inside the two large thermal pads (U3 1 of 2, U4 3 of 4) | done: two causes: a paste aperture over the pad counted as another net's pad (U3), and a design via with a track on it counted as routing (U4). Vias under exposed pads are now kept and routed around, and such a pad gets no fan-out of ours. otter: all of U2 / U3 / U4 design vias survive, 0 unrouted, no new DRC errors; vias 137 -> 140 (routed 97 -> 92), pair coupling 0.704 -> 0.702, narrow supply 0.257 -> 0.196, length 658 -> 672 mm, reference covered 0.889 -> 0.857; other four boards unchanged. Left: aioc U1.9 (0.6 x 1.2 mm thermal pad, not "exposed") still loses its via; keeping it gave narrow supply 0.27 -> 0.33, reference 0.57 -> 0.51 |
| 19 | Picture review: more vias in total than the designer (otter 137 vs 108, aioc 95 vs 88), some same-net rings overlapping (centres 0.55 mm apart, 0.6 mm vias) | done: mostly moved stitching vias packed 0.55 mm apart. A collided one with a via of its net within 1 mm is not moved, and a moved one keeps 1 mm; a ground (or non-supply) plane pad whose own via is within 1.2 mm of another goes to that one. otter 140 -> 124 (137 before row 18), aioc 95 -> 88; pairs of vias under 0.7 mm: otter 12 -> 1, aioc 6 -> 1 (otter counted on the old board). 0 unrouted, no new DRC errors, plane main islands slightly larger, other three boards unchanged. otter stays 16 above the designer |
| 20 | Picture review: square-cornered tuning bumps stand out (otter F.Cu lower left); long B.Cu diagonals cut the aioc pour (see 9) | bumps done (they were tuning bumps: two on otter USB_N, one on aioc USB-DN): corners cut at 45 degrees, leg spacing unchanged; square corners on pair nets otter 8 -> 0, aioc 4 -> 0, mismatch otter 0.03 -> 0.02 mm, aioc 0.04 -> 0.01 mm, other figures unchanged. The aioc diagonals: see 9 |
| 21 | Manufacturability: the router kept only the board's own rules (otter 0.075 mm to the edge; fab 0.2) and nothing measured the written board against the fab | done: `--fab` (default jlcpcb) raises the rules for our tracks / vias; `verify/fab.py` measures the written board; any violation, ours or the input design's, makes `result` NOT READY TO ORDER. Figures re-checked against both capability pages; hole-to-track, pad hole spacing and plated-pad ring added. Five boards on the 3070 machine, base = ecb2a21: 0 unrouted, no new DRC errors, violations from our copper 15 -> 0 (all otter: 14 tracks 0.125 mm and 1 via 0.118 mm from the edge). Cost, otter only: pair coupling 0.702 -> 0.523, narrow supply 0.19 -> 0.232, vias 124 -> 125, length 676 -> 666 mm; the other four unchanged. Left, from the input designs: aioc, otter, veml7700 and adsbee are NOT READY TO ORDER (pours 0-0.08 mm from the edge by their own rules; otter 4 pads 0.17 mm; aioc 7 plated pads with a 0.175 mm ring); pic is clean. Not measured: silk text size |
| 22 | JLCDFM: router-placed vias overlap SMD pads of their own net (no mask dam: solder runs down the hole) | done: vias keep 0.1 mm ring-to-pad (`VIA_PAD_GAP`); a connection with no other way takes hole-beside-pad, then in-pad, and is retried strict at the end. Router vias closer than 0.1 mm: aioc 32 -> 4, otter 62 -> 2, veml7700 9 -> 0, adsbee 3 -> 0, pic 0; 0 unrouted, no new DRC errors. Cost: length aioc 454 -> 471, otter 666 -> 690 mm; narrow supply share aioc 0.268 -> 0.345 (veml7700 0.086 -> 0.108); design stitching vias dropped aioc 10 -> 16, otter 10 -> 11, veml7700 0 -> 1 |

### Two claims from the picture review (checked 2026-12-10, otter)
- "A wide supply track ends in a single via, or turns thin for a long run": not a defect, nothing changed. The wide
  tracks into single vias are plane fan-outs (one via per pad) and +3V3 layer changes; +3V3 is 0.5 mm for 84 mm and
  0.15 mm for 32 mm, the designer's is 0.11-0.2 mm throughout (his VBUS stubs 0.11 mm). Per-branch current not computed.
- "Our tracks are closer to the board edge": true against the designer (nearest track 0.12 mm, his 0.23; aioc is fine,
  0.39 vs 0.23), not against the board's rule (0.075 mm). Tried a 0.2 mm floor on set edge rules (the jlcpcb figure in
  `constraints/standards.py`): otter pair coupling 0.70 -> 0.52, narrow supply 0.19 -> 0.23, other boards unchanged;
  not committed. Check the fab's routed-edge minimum before ordering otter.

Otter's pair coupling swings between about 0.5 and 0.8 with small changes elsewhere on the board (seen while doing rows
18 and the edge floor): one run per change says little about that figure.

### Item 9, step 1: return-side cost (tried 2026-12-10, code not committed)
Rule tried: 2-layer board with a large ground pour on both outer layers: the outer side with fewer SMD pads (tie: F.Cu,
so all through-hole boards route on the solder side) costs more per track cell. Five boards on the 3070 machine, base = 959e6b5.
Only aioc and veml7700 have both pours; adsbee and pic pour B.Cu only (the review is wrong about adsbee), otter has 4
layers: their figures did not change. All runs: no new DRC errors; 0 unrouted except aioc at 1.5.

| | designer | base | 1.5 | 2.0 | 2.5 |
|---|---|---|---|---|---|
| veml7700 reference covered | 0.789 | 0.448 | 0.592 | 0.737 | 0.674 |
| veml7700 vias / length mm | 32 / 144 | 31 / 140 | 29 / 140 | 29 / 143 | 27 / 134 |
| veml7700 narrow supply share | 0.149 | 0.086 | 0.084 | 0.076 | 0.228 |
| veml7700 filled pieces B.Cu, F.Cu | 1, 5 | 1, 3 | 1, 4 | 1, 6 | 1, 6 |
| aioc unrouted | 0 | 0 | 1 | 0 | 0 |
| aioc reference covered | 0.655 | 0.562 | 0.578 | 0.549 | 0.595 |
| aioc vias / length mm | 88 / 503 | 75 / 456 | 72 / 430 | 77 / 455 | 74 / 447 |
| aioc narrow supply share | 0.286 | 0.265 | 0.341 | 0.298 | 0.305 |
| aioc filled pieces B.Cu, F.Cu | 5, 19 | 5, 11 | 5, 14 | 4, 15 | 6, 14 |

Pair coupling unchanged. Why not kept: 2.0 is clearly good on veml7700 but aioc loses coverage; 2.5 gains coverage on
both but pinches more supply copper on both; 1.5 leaves an aioc connection unrouted. The routed side's pour is cut into
more pieces at every value. Coverage counts any other net's fill, not only ground. Designer figures are from a refilled
copy. Not looked at: why aioc narrows more, one run per value.

### Item 9, step 2: re-placing collided stitching vias (2026-12-10, done)
A free-standing stitching via that collides with the new routing moves to the nearest spot within 2.5 mm where the
router's via raster allows it, inside its net's pour on the layers it was in, clear of the new copper by both nets'
clearances, hole clearance, hole-to-hole and the via pair rules, and not into an SMD pad it was not in already.
`report.json` `stitching_vias` has kept / moved / dropped. The clearance check now counts the other net's class
clearance, hole clearance and the via/via rule (claim was true).

Five boards on the 3070 machine, base = 50321a6. 0 unrouted, no new DRC errors or warnings; routed tracks and vias unchanged.

| board | base kept / dropped | now kept / moved / dropped |
|---|---|---|
| aioc | 24 / 23 | 24 / 20 / 3 |
| otter | 24 / 18 | 24 / 18 / 0 |
| veml7700 | 19 / 2 | 19 / 2 / 0 |

Otter's inner-plane main islands are slightly smaller (GND 0.837 -> 0.831, VBUS 0.831 -> 0.827: the restored vias'
holes) and one more via is in an SMD pad (a design via of an exposed thermal pad, restored inside it). Moved GND vias
reach the refilled pour on the layers whose outline they are in (checked on aioc, otter, veml7700). Run again after rebasing onto abcd2df: same stitching figures, 0 unrouted; the one new
starved thermal on aioc is the one row 12 reports (error count unchanged from the base).

`board.py:_stitching_vias` pad test (claim true, half fixed): another net's pad is now measured by its shape, so a via
shorting the end of a long pad goes. The same fix for the own-net `in_pad` flag is **not committed**: the vias it
reclassifies become obstacles, and on otter pair coupling fell 0.703 -> 0.626, reference covered 0.889 -> 0.868,
length 660 -> 686 mm, vias in SMD pads 8 -> 10 (narrow supply share improved 0.256 -> 0.215; other boards unchanged).

---

# gemini-4-neon

Here is a critical engineering review of the current router, ranked by real-world impact on a beginner whose board needs to fabricate, assemble, and work.

First, one genuine bright spot to anchor the critique: on 4-layer boards with inner planes (`otter`), keeping signals off the plane layers (`on_plane_layers`: `0.284 -> 0.042`, `reference.covered`: `0.711 -> 0.891`, `plane_fill`: both planes improved) is a real electrical improvement. Most of the other new changes, however, contain concrete geometry or pipeline bugs that either hurt real boards or game your own metrics.

---

### Where the brief and the code disagree

1. **Brief:** *"SMD pads now block vias (exposed thermal pads excepted); a via in a pad is a last resort, and still allowed for pairs."*
   - **Code (`grid.py:Grid._raster`, `route.py:Router.__init__`, `_fanout`, `_run`) — certain:**
     - `Grid._raster` only blocks `d <= r.via_drill / 2`, not `r.via_d / 2` or the mask opening. A via’s annular ring can still overlap the SMD pad with its drill edge 0.01 mm from the pad edge.
     - The thermal-pad exemption (`min(p.w, p.h) >= 1.5 and n_pads[p.fp] >= 6`) also exempts large mechanical/shield/power pads on multi-pin connectors and modules.
     - For pairs, `Router.__init__` sets `pad_ok = True` unconditionally on every pair job from the start—not only at connector pads and not as a last resort.
     - `Router._fanout` falls back to `pad_ok = True` within `2.5 mm` *before* `Router.__init__` tries the `6.0 mm` reach fallback (`len(j["dst"])` is already non-zero once `pad_ok` triggers).
     - `Router._run` sets `j["pad_ok"] = True` during legalisation and never clears it for subsequent retries or post-passes.
   - *Confirm/refute:* Inspect `otter`’s 9 `vias_in_smd_pad` and measure minimum edge-to-edge distance from all routing vias to same-net SMD pads on all 5 boards.

2. **Brief:** *"The design's stitching and thermal vias are kept (in-pad ones are obstacles; free-standing ones dropped on collision)."*
   - **Code (`board.py:_stitching_vias`) — certain:** Uses an inscribed-circle test `math.dist((x, y), (p.x, p.y)) - min(p.w, p.h) / 2 <= 0` instead of `grid.pad_dist`. Thermal vias near the ends of rectangular thermal pads are misclassified as `in_pad = False`, routed over, and dropped; conversely, the other-net pad check underestimates elongated pads and can keep a shorting via.
   - *Confirm/refute:* Run `_stitching_vias` on a board with a 2 × 6 mm rectangular thermal pad containing a row of vias and check the `in_pad` flag.

3. **Brief:** *"Narrow supply connections are re-routed around the finished tracks where their full width fits."*
   - **Code (`route.py:Router._run`, `_fatten`, `_pull`, `_widen`, `_room`) — certain:** `_fatten` runs *before* `_pull` and `_widen`, so `_pull` can pull normal traces right back into the widening corridor `_fatten` just created (while power tracks still have normal-width footprints in `occ_t`). Worse, `_room` double-dilates obstacles to `1.5 * (w - r.track)` instead of `0.5 * (w - r.track)`, starving both `_fatten` and `_widen` of room.
   - *Confirm/refute:* Log how many cells of `_room` are lost between the end of `_fatten` and the start of `_widen`, and compare `_room` mask area with `d` vs `e`.

---

### 1. Biggest quality problems a beginner will actually suffer from (ranked)

#### Rank 1: Pinched power rails, thin unnamed high-current nets, and shrunk vias — **board overheats, browns out, or fails fab rules; DRC passes** *(certain)*
- **Pinched supplies:** `power_narrow_share` is **47.4% on `aioc`** and **57.8% on `otter`** (vs designer 28.6% / 36.4%). Even `+3V3` on `otter` lands in `narrower_than_designer`.
  - **Code:** `route.py:Router._room` dilates `others` by `d = ceil((w - r.track) / p)` (`extra_cost`) and *then* calls `self._wide_ok(..., e)` which erodes the result *again* by `e = ceil((w - r.track) / 2 / p)`. Since `others` already includes `r.track + ct`, `_room` demands `r.track + ct + 1.5*(w - r.track)` from normal tracks—and `w + ct + 1.5*(w - r.track)` from already-widened tracks! For a 1.0 mm track on a 0.25 mm board, that demands ~1.6–2.3 mm centre-to-centre spacing where 0.8–1.2 mm is legal, forcing power traces to pinch down to 0.20–0.25 mm whenever anything comes near.
  - Because `Router._widen` runs *after* `Router._pull`, normal signal traces pulled in `_pull` only see the power net's normal-width footprint and happily steal the widening room `_fatten` just found.
- **Unnamed high-current & switch-node nets:** On `otter` (a high-power USB-C soldering iron), `Net-(Q1-Pad3)` and `Net-(Q2-Pad4)` are in `narrower_than_designer`—power-stage MOSFET nets routed as thin signal tracks because `quality.py:_power` / `constraints/infer.py:is_power` only recognise rail names. `infer.py:_NOT` also explicitly excludes `SW` and `PHASE` (buck converter switch nodes carrying full inductor current). A beginner leaving nets unnamed between a FET, inductor, fuse, or connector gets a 0.20 mm trace carrying amps.
- **Silent via shrinking:** `board.py:_rules` shrinks Default vias > 0.6 mm down to **0.5 mm / 0.3 mm** (happened on 3 of 5 boards: `aioc`, `otter`, `adsbee`). That leaves only a **0.10 mm annular ring**—below PCBWay's standard **0.15 mm** floor in your own `constraints/standards.py:FABS["pcbway"]` (triggers fab hold or extra-cost tier)—and halves barrel copper on single-via power transitions (the router never parallels vias for power).
- *Confirm/refute:* Measure minimum trace width along the high-current path of `otter` (`VBUS` -> `Q1`/`Q2` -> heater) and calculate IPC-2221 temperature rise at 3 A; upload `aioc`/`otter` gerbers to PCBWay's standard quote checker to verify the 0.10 mm annular ring rejection.

#### Rank 2: Slashed 2-layer ground reference planes + dropped stitching vias — **EMC failure, noisy analog/RF, ground bounce** *(certain)*
- On all three 2-layer boards with ground pours on both sides (`aioc`, `veml7700`, `adsbee`), reference coverage dropped sharply:
  - `veml7700`: `0.789 -> 0.444`
  - `adsbee` (a 1090 MHz RF/comparator board where the designer put **zero** tracks on B.Cu!): `0.921 -> 0.789`
  - `aioc`: `0.655 -> 0.556`, **plus 23 of 47 stitching vias dropped** (`otter` dropped 13 of 42).
- **Code:**
  - `grid.py:Grid.__init__` only applies `OUTER_POUR_COST` when `len(poured) == 1`. Whenever a beginner (or tutorial) pours GND on *both* F.Cu and B.Cu, `len(poured) == 2`, so both layers cost `1.0` and the router sprays long traces across B.Cu, cutting slots in the return plane.
  - `board.py:planes` ignores outer layers, so `route.py:Router._repair_planes` never detects cut-up 2-layer ground pours.
  - `route.py:stitching_that_fits` drops any free-standing stitching via hit by our routes and never replaces it.
- *Confirm/refute:* Inspect filled `B.Cu` ground pours in KiCad on `adsbee`, `veml7700`, and `aioc` to measure return-path loop length across the blue B.Cu slots; re-run `veml7700` and `adsbee` with `layer_cost[B.Cu] = 2.0`.

#### Rank 3: Self-shorted / unmanufacturable differential-pair length meanders + ignored impedance rules — **high-speed links fail SI or fail fab spacing; DRC passes** *(certain)*
- **Code (`route.py:Router._bump`, `_bump_at`):** `along = 4` is hardcoded in **grid cells**, not mm. With `route.py:main` setting `pitch = min(0.1, max(0.025, round((track + clearance) / 8, 3)))`, typical `pitch` is `0.038–0.050 mm`, making `along * pitch = 0.15–0.20 mm` centre-to-centre!
  - When `track >= 0.15–0.20 mm`, the outgoing and returning legs of the meander **touch, overlap, or leave < 0.05 mm sliver** (below every fab's minimum spacing, and an acid trap / copper bridge).
  - You can literally see this stub sticking out to the right of the vertical red USB trace at top-center of `aioc: pcbroute`.
  - Electrically, a self-shorted meander adds **zero propagation delay** and creates a capacitive stub/impedance discontinuity—yet KiCad DRC ignores it because both legs share a net!
- **Code (`board.py:load`):** Discards `diff_pair_width` and `diff_pair_gap` from netclasses, while `route.py:Router._costs` couples at an arbitrary `PAIR_BAND = 2` cells outside the partner's footprint. For 480 Mbps USB HS / HDMI / MIPI, impedance will be off and meanders will corrupt the eye.
- *Confirm/refute:* Zoom into the meanders on `otter` (`USB_P`/`USB_N`) and `aioc` (`/USB-DP`/`/USB-DN`) in KiCad and measure edge-to-edge gap between adjacent meander legs.

#### Rank 4: Vias grazing SMD pads — **solder wicking, tombstoning, and assembly yield loss; DRC passes** *(certain)*
- **Code (`grid.py:Grid._raster`):** Blocks only `d <= r.via_drill / 2`. With a `0.5/0.3 mm` via, a via placed `0.16 mm` from a pad edge has its annular ring overlapping the pad by `0.09 mm` and its hole edge `0.01 mm` from the pad—inside the pad's solder mask expansion, with zero solder mask dam. Combined with `pad_ok = True` on all pairs and sticky `pad_ok` after legalisation, molten solder wicks down the via during reflow.
- *Confirm/refute:* Measure distance from every routing via drill edge to nearest same-net SMD pad mask opening on `otter` and `aioc` (check if `< mask_web`, typically 0.08–0.10 mm).

---

### 2. Bugs & unsafe shortcuts in the new passes (ranked by danger, especially DRC-invisible ones)

1. **`route.py:Router._bump` / `_bump_at` — Same-net shorted meanders & self-overlap (DRC-invisible)** *(certain)*
   - Hardcoded `along = 4` cells causes leg-to-leg overlap/slivers as shown above.
   - `_bump` calls `self._costs([j], 0.0, True)` which subtracts net `j["net"]`'s footprint, and `_bump_at` only checks `all_conflicts()` (inter-net conflicts). A second bump in `_tune_pair`'s 8-iteration loop can overlap an earlier bump or another segment of the same net, creating loops/blobs invisible to DRC.
   - Always emits four 90° corners per bump.
   - *Confirm/refute:* Check `otter` and `aioc` diff-pair tracks for overlapping segments or `< clearance` same-net leg gaps.

2. **`route.py:Router._pull` and `Router._room` — Missing netclass clearance dilation (can violate HV / high-clearance rules)** *(certain)*
   - In `Router._costs`, nets with clearance above `classes[0]` dilate `others_t` by `d = ceil((g.classes[ci] - g.classes[0]) / g.pitch)`.
   - Neither `Router._pull` nor `Router._room` does this dilation!
   - `_pull` tests `others > 0` against normal nets' *minimum-clearance* footprints, so it will pull a high-voltage or high-clearance net right into a clearance violation against a normal net. `_room` similarly lets `_widen` widen a high-clearance net into a clearance violation whenever `classes[ci] - classes[0] > 1.5 * (w - r.track)`.
   - *Confirm/refute:* Route any board with a netclass clearance of 1.0 mm alongside 0.2 mm Default nets and run DRC before vs after `_pull` and `_widen`.

3. **`route.py:Router._room` double-dilation + `_fatten -> _pull -> _widen` ordering bug** *(certain)*
   - `_room` dilates `others` by `d` (`w - track`) and then `_wide_ok` erodes by `e` (`(w - track)/2`), demanding `1.5*(w - track)` extra clearance (and `2.5*w - 1.5*track` between two wide nets).
   - `_pull` runs after `_fatten` and before `_widen`, pulling normal tracks into the buffer around power nets.
   - `_fatten` pins `src=P[:1], dst=P[-1:]` (cannot shift to an uncongested edge of a large power pad or move a `via_end` fanout via) and accepts any route with `narrow(p) < was` even if 95% of the choke point remains.
   - *Confirm/refute:* Replace `d` with `0` (keeping only `e` erosion in `_wide_ok` + `d_clr` dilation) and move `_pull` before `_fatten` (or respect wide corridors in `_pull`); measure `power_narrow_share` on `aioc` and `otter`.

4. **`route.py:stitching_that_fits`, `board.py:_stitching_vias`, and `grid.py:Grid._raster` — Broken clearance & thermal-via checks** *(certain)*
   - `stitching_that_fits` checks `cl = max(rules.clearance, rules.pair("track", "via"), rules.net_clr.get(n, 0.0))`—it ignores the *other* net's clearance (`rules.net_clr.get(other)`), ignores `rules.hole_clearance` against other-net tracks, and uses `pair("track", "via")` instead of `pair("via", "via")` for via-to-via checks.
   - `_stitching_vias` uses inscribed circle `min(p.w, p.h)/2` instead of `pad_dist`, misclassifying thermal vias on rectangular pads and risking keeping vias inside elongated other-net pads.
   - `Grid._raster` (kept thermal vias) omits `r.clr(net)` and `r.hole_clearance`.
   - *Confirm/refute:* Unit test `stitching_that_fits` with a GND stitching via next to a 1.0 mm-clearance HV track and a board with `hole_clearance > clearance + ring`.

5. **`route.py:Router._pull` / `_octile_clear` — Unchecked acute corners and same-net Y-joins** *(certain)*
   - `_octile_clear` only preserves endpoint direction when `turn[a]` or `turn[n]` is in `met` (touched by another job), ignoring the incoming/outgoing direction of adjacent segments on the *same* job—creating acute corners.
   - Because own-net footprints are subtracted from `others`, the pulled octilinear path can clip another branch of the same net at 45°, creating new Y-joins (explaining your observed Y-join increase).
   - *Confirm/refute:* Run `verify/geometry.py:geometry` immediately before and after `_pull` on all 5 boards.

6. **`route.py:main` — DRC error-diffing hides new errors and ignores warnings** *(certain)*
   - `new = Counter(v.get("type") for v in d.errors) - was` only counts `severity == "error"` (ignoring warning-level `isolated_copper`, `starved_thermal`, `solder_mask_bridge`, `silk_over_copper`) and subtracts totals by type—so if the input had 5 `starved_thermal` errors and we introduce 5 *different* ones (or swap 2 `hole_clearance` errors), `new_by_type` reports `{}` and `routing_errors: 0`.
   - *Confirm/refute:* Compare the exact `(type, item positions)` sets of all violations (errors + warnings) between input and output on `aioc`.

7. **`quality.py:_pairs` — False-positive diff-pair matching sabotages power/load nets** *(likely in the wild; code behaviour certain)*
   - `("+", "-")` matches any `*+`/`*-` net not in `NOT_PAIR`—e.g. `SPK+`/`SPK-`, `HEATER+`/`HEATER-`, `LED+`/`LED-`, `LOAD+`/`LOAD-`, `CH1+`/`CH1-`. Matched nets silently skip `_fatten`, `_improve`, `_unvia`, `_straighten`, `_pull`, get `pad_ok = True`, and get shorted length meanders.
   - *Confirm/refute:* Test `_pairs(["HEATER+", "HEATER-", "SPK+", "SPK-", "LED+", "LED-"])`.

8. **Dead/disconnected constraint pipeline (`constraints/engine.py` vs `router/board.py`) + `escape.py:plan` shortcut** *(certain)*
   - `constraints/prepare.py` + `engine.py` derive `diff_pair_width`, `diff_pair_gap`, `z0_ohm`, `length_groups`, and `keepaway` into `constraints_report.json`, giving a beginner confidence they are enforced—while `board.py` silently skips them (or only logs a terse `skipped_rules` line).
   - `escape.py:plan` only checks board edges, keepouts, and copper graphics at the escape's end cell, not along its 3 segments; a fine-pitch connector near a board edge or keepout can violate them.
   - *Confirm/refute:* Place a 0.4 mm-pitch connector 0.3 mm from `Edge.Cuts` and run `escape.plan`.

---

### 3. Are we optimising to our own scorer? Which numbers improved without the board getting better?

**Yes—several headline metrics are actively misleading right now:**

| Metric | What improved | Why the board didn't get better (or got worse) | Status |
|---|---|---|---|
| `pairs.mismatch_mm` | `otter`: `2.15 -> 0.02 mm` | Achieved by `_bump` creating self-shorted/zero-gap meanders (`along = 4` cells) that add **zero electrical delay** while `quality.py:score` blindly sums segment lengths. | **certain** |
| `via_ratio` (`report.json`) | `aioc: 0.58`, `otter: 0.90`, `veml7700: 0.38` | `route.py:main` divides our *routing-only* vias by the designer's *total* vias (routing + stitching!). Actual routing-via ratios are **1.28× (`aioc`), 1.54× (`otter`), 1.09× (`veml7700`)**—we used *more* routing vias while dropping 23 stitching vias on `aioc` and 13 on `otter` (which also artificially lowers `score.vias`). | **certain** |
| `vias_in_smd_pad` | `0` on 4 of 5 boards | `quality.py:_via_counts` only checks if the via *centre* is inside the pad (`pad_dist <= 0`), matching `Grid._raster`'s too-loose `d <= via_drill / 2`. Vias whose copper overlaps the pad and whose drill sits 0.01 mm from the pad edge score `0`. | **certain** |
| `power_width_ratio` | `aioc: 0.916`, `otter: 0.896` | Length-weighted average hides `47–58%` pinched supply length (`power_narrow_share`)—electrically, current capacity is set by the narrow choke point, not the average—and excludes unnamed high-current nets (`Q1`/`Q2` on `otter`). | **certain** |
| `shape.sharp_per_100mm` | `aioc: 0.65`, `otter: 0.15`, `veml7700: 0.0` | `quality.py:score` only counts degree-2 corners (`len(v) == 2`), completely ignoring Y-joins (`verify/geometry.py` reports `2.18`, `1.21`, `1.38`—3× to 8× higher). `_pull` improved `shape` while increasing Y-joins. | **certain** |
| `length_ratio` & `slack_median` | `0.88–1.00` and `0.98–1.04` (beating designer's `1.09–1.52`) | Shorter tracks were bought by slashing straight across `B.Cu` ground planes (`adsbee`, `veml7700`), cutting under module areas (`adsbee`), and scattering parallel buses (`otter`, `aioc`) instead of routing neatly around. | **certain** |
| `decoupling_mm` | Improved on `aioc`, `otter`, `adsbee`, `pic` | `quality.py:_decoupling` only measures supply-pad-to-IC distance; it ignores the GND return loop (hurt by dropped stitching vias), via count, width, and whether supply routes *through* the cap before the IC pin (dead Kruskal code in `route.py:_mst` suggests this was started and abandoned). | **certain** |

*Confirm/refute:* Compute routing-only `via_ratio` (`ours_routing / (designer_total - designer_lone)`), check `pad_dist <= via_d/2 + mask_exp` in `_via_counts`, and inspect `otter`'s `USB_P`/`USB_N` meanders.

---

### 4. What a human designer would object to in the 5 pictures (that no metric catches)

- **Beaded / "sausage" traces everywhere (`pic`, `aioc`, `veml7700`, `otter`):** Because `_widen` toggles width cell-by-cell (`lv` switching `2 -> 1 -> 2`), straight runs repeatedly balloon and pinch. Look at the far-right vertical column of pins on `pic: pcbroute`—a trace turns into a dashed/beaded chain between every single pin pair, blowing segment count from **370 to 632** (`short_share` is **2×–3× worse than the designer on every single board**: `0.30–0.58` vs `0.09–0.37`).
- **Destroying single-sided / clean-bottom ground planes (`adsbee`, `veml7700`, `aioc`):** On `adsbee`, the designer put **100% of tracks on F.Cu** (zero blue tracks) for a clean ground plane under an RF/comparator circuit; ours drops multiple long blue traces straight down the middle. On `veml7700`, the designer kept B.Cu nearly empty; ours slashes fat blue traces in a big X/V across the center.
- **Scattering parallel buses (`otter`, `aioc`, `adsbee`, `veml7700`):** Look at the clean 6-line horizontal red bus in the center-right of `otter: designer`, the 4-line top-left blue bus on `aioc: designer`, the parallel bottom bus on `adsbee: designer`, and the paired I2C tracks on `veml7700: designer`. In ours, every member takes a different greedy diagonal/layer path, crossing over its neighbours with extra vias.
- **Cutting across component/module zones (`adsbee`, `otter`, `pic`):** On `adsbee`, the designer kept the central area between the two long headers clean (under the plug-in module); ours fires a thick red trace straight across the middle and a long diagonal across the bottom-left. On `otter`, traces and vias cut diagonally through the middle of IC bodies. On `pic` (a through-hole board), the designer kept almost all copper on B.Cu (solder side) for inspectability and rework under DIP sockets; ours flipped almost everything to F.Cu (component side).
- **Ugly meander stub & cluttered plane-fanout pills (`aioc`, `otter`):** Top-center of `aioc: pcbroute` has a narrow pinched meander finger sticking out into empty space; the left half of `otter: pcbroute` is littered with short fat red/blue fanout stubs whose vias sit jammed against SMD pad edges.

---

### 5. Next three things to build or fix (cheapest first) — and what to stop doing

#### Fix 1 (~1–2 days): Repair the geometry & clearance bugs in the new passes
1. **Fix `route.py:Router._room` and `_pull`:**
   - Add the missing netclass clearance dilation `d_clr = ceil((g.classes[ci] - g.classes[0]) / g.pitch)` in both `_room` and `_pull`.
   - Remove the redundant `d` (`extra_cost`) dilation from `_room` (keep only `e` erosion in `_wide_ok` on top of `d_clr`, since already-widened wider nets already carry `w + ct` in `occ_t`).
   - Run `_pull` *before* `_fatten` (or lock wide corridors before `_pull`), and add angle + same-net collision checks in `_octile_clear` so `_pull` never creates acute corners or Y-joins.
   - Add simple hysteresis/minimum-run-length smoothing in `items()` / `_widen` so a trace doesn't puff out for 0.3 mm between two tight pins (eliminates the `pic` beaded-chain artifact and halves `short_share`).
2. **Fix or disable `route.py:Router._bump`:** Compute `along` in **mm** (`max(3 * track, track + 2 * clearance)`), chamfer corners at 45°, check clearance against the *same* net's other segments, and stop matching `("+", "-")` indiscriminately in `quality.py:_pairs`. If you can't do that cleanly right away, **disable `_bump` by default**—a 1 mm length mismatch on 12 Mbps USB is harmless, whereas a shorted stub is a defect.
3. **Fix SMD via clearance & stitching via geometry:**
   - In `grid.py:Grid._raster`, block `d <= r.via_d / 2 + max(r.mask_exp + r.mask_web, 0.05)` around SMD pads (and update `quality.py:_via_counts` to flag `d <= r.via_d / 2`, not `<= 0`). Only allow `pad_ok = True` as a true last resort (not unconditionally on pairs), and reset `pad_ok` after retries.
   - Fix `board.py:_stitching_vias` to use `pad_dist`, and fix `route.py:stitching_that_fits` + `Grid._raster` to check both nets' clearances, `hole_clearance`, and `pair("via", "via")`.

#### Fix 2 (~2–3 days): Preserve the reference plane on 2-layer boards & re-place dropped stitching vias
1. **In `grid.py:Grid.__init__`:** On 2-layer boards where *both* sides have ground pours (`len(poured) == 2`), still apply `OUTER_POUR_COST` (bump to ~`1.8–2.5`) to the **non-component side** (the side with fewer SMD pads—usually `B.Cu`; for all-THT boards like `pic`, prefer `B.Cu` by penalising `F.Cu`). This single change will dramatically improve `veml7700`, `adsbee`, and `aioc` both electrically (`reference.covered`) and visually.
2. **In `route.py:stitching_that_fits` / post-route:** Instead of silently dropping collided stitching vias, search a small radius (2–3 mm) for the nearest legal spot inside the same pour and re-place them—and report any unplaced stitching vias + isolated copper islands loudly.

#### Fix 3 (~3–5 days): Safe beginner defaults for power, vias, and DRC verification
1. **Stop shrinking vias to 0.10 mm annular ring:** In `board.py:_rules`, floor automatic via shrinking at `0.6 / 0.3 mm` (0.15 mm annular ring, safe at both JLCPCB and PCBWay), or derive the floor from the active fab profile in `constraints/standards.py`.
2. **Route power/wide-class nets wide during negotiation (or add explicit current-bottleneck checks):** Don't rely on post-hoc widening alone to rescue 0.25 mm power tracks. At minimum, emit a loud beginner-facing warning (in `report.json` and stdout) whenever:
   - any power net has a bottleneck narrower than its target width for `> 1 mm`,
   - any unnamed 2-pin net connects high-current parts (FETs, inductors, diodes, power connectors) at signal width, or
   - a power rail transitions layers through a single small via.
3. **Fix the referee (`route.py:main`):** Diff DRC violations (both errors *and* routing-relevant warnings like `isolated_copper`, `starved_thermal`, `solder_mask_bridge`) by `(type, position)` instead of subtracting type totals, and separate `routing_vias` from `stitching_vias` in `via_ratio`.

#### What to STOP doing
1. **Stop tuning post-passes (`_pull`, `_straighten`, `_bump`, `_unvia`) to beat the designer on `length_ratio`, `slack_median`, `mismatch_mm`, and `sharp_per_100mm`.** Beating a human on raw wirelength by 10% is an anti-goal when it comes from violating layer discipline and cutting across component/plane zones.
2. **Stop developing and scoring on the same 5 boards.** Freeze a held-out test suite of 15–20 diverse boards (2-layer mixed-signal/RF, high-current buck/motor with unnamed FET nets, high-voltage > 50 V with custom clearances, 4-layer USB-HS/Ethernet, dense QFN) and stop adding board-specific heuristics (`FOLLOW_CAP = 2.0`, `0.5 mm` via shrinkage) tuned to the dev set.
3. **Stop adding constraint derivations in `constraints/engine.py` that `router/board.py` ignores.** For a beginner, silently ignoring derived diff-pair impedance, length groups, or fab annular-ring floors is worse than refusing to run or printing a clear blocking warning.
---

# gpt-6.2-astra

**My first electrical sign-off question would be “where does the current return?”, not “how many bends are left?” My first software fix would be to stop presenting a completed route as a board ready to order.** Those are different priorities: the second is cheap and protects beginners while you work on the first.

**Certain — what the five runs establish:** all five report zero unconnected items after KiCad refill and DRC. That is a meaningful result. Only adsbee and pic report zero error-severity violations; aioc, otter and veml7700 report 16, 8 and 2 respectively. None of the reports establishes an assembly failure, a hot trace, a bad USB link or an EMC failure. The evidence below is from the submitted `router/route.py` entry point and its dependencies; an outer application might impose additional release gates.

## 1. Biggest physical risk: a connected net is not a good current path

**Likely — highest-value routing defect on these boards: loss of the local return path.** A signal can be shorter and its ground pins perfectly connected, yet its return current has to go around a slot in the ground pour or find a distant connection at a layer change. The consequences can be noise at a sensitive input, cable common-mode current or intermittent operation, none of which needs a DRC violation.

The mechanism is **certain**. `router/grid.py:Grid.__init__` charges 1.5× for using the sole outer layer with a sufficiently large ground pour, but gives neither side that preference when both have such pours. Recognized inner planes are routable at 2× cost. That is a *layer price*, not a test of the reference under a particular trace. `router/route.py:Router._islands` and `Router._repair_planes` try to connect plane pads to large islands; they do not follow a signal's return to its source. `stitching_that_fits` and `main` can delete an original return via without providing an alternative.

**Evidence for, and limits of, that ranking:** on veml7700 essentially the same track length, 143.8 vs 144.4 mm, buys a drop in reported adjacent-pour coverage from 78.9% to 44.4%. On adsbee it falls from 92.1% to 78.9%; on aioc from 65.5% to 55.6%, with 23 of 47 recognized stitches lost. Conversely, otter and pic *improve* on coverage. I would not declare any of these boards an EMC failure from those percentages. **Deciding test:** highlight the fastest-edge and most sensitive nets, overlay the actual refilled reference copper, mark the longest unsupported run and the return transfer at each signal via. A continuous, nearby return on the important nets would substantially lower my concern even with a poor board average.

**Likely — on a load-carrying board, a supply bottleneck takes first place instead.** `router/route.py:Router.__init__` guesses a supply width from the name and base width if there is no wider class; `_fatten` accepts fewer narrow *cells*, up to 1.3× old length-plus-via cost, and `_widen` widens where there is room. None establishes the resistance or current capacity from source to load, including the via barrel and pour neck. Otter has `neck_share=0.002` yet `power_narrow_share=0.578`; they are not contradictory. The first compares tracks to the **base track**, the second compares supply tracks to **that net's own maximum** (`Router.quality`; `router/quality.py:score`). Neither is an ampacity result. **Deciding test:** identify the loaded branches, copper thickness, vias and parallel pour paths; check worst load-point drop and temperature at rated load. A short pad escape on a lightly loaded branch is not equivalent to the same width in the common feed.

## 2. Bugs and unsafe shortcuts, in release-blocking order

| Priority | Finding | Test that would settle impact |
|---|---|---|
| 1 | **Certain — the supplied CLI fails open on reported board defects.** `router/route.py:main` writes the board and returns 0 after reporting errors or unconnected items; it does not gate on `verify/drc_kicad.py:DrcResult.clean`. “New” is subtraction of **counts by type**, supplemented by items whose description starts with `Track` or `Via`. Fix one old pad/zone error and introduce another of the same type elsewhere and the subtraction can be empty. Failure to check the input also sets `new` to an empty counter. `by_type` includes all severities, not just errors. | Use two different starved thermals of the same severity/type, one removed and one introduced. Inspect item identities/positions, output status and exit code. Check the actual beginner-facing application, not just the JSON. |
| 2 | **Certain — existing routing intent can be destroyed without an electrical DRC error.** `router/route.py:write` removes top-level segments, arcs, vias other than the selected ones, and `generated` objects, with no locked-item exception. `board.py:load` admits nets by pad count; `route.py:Router.__init__` builds ordinary multi-pad jobs from a pad MST. A locked RF feed can become an ordinary track; a one-pad net with an intentional copper stub need not get a job at all. Replacing the shape can preserve all pad connectivity. Also, `main` has no guard against `dst` resolving to the input before `write`. | Round-trip a board with a locked controlled-width feed and a one-pad printed stub. Diff the copper, not the ratsnest. Test a same-directory output **on a disposable copy**. |
| 3 | **Certain — the SMD exception is not an exposed-pad detector, and “last resort” is not a process limit.** `router/grid.py:Grid._raster` exempts *any* undrilled pad with short side ≥1.5 mm on a footprint with ≥6 pads. For the rest it blocks drill overlap, not a fab-specific mask-web distance. `Router.__init__` sets `pad_ok` on every recognized pair job before the first search; `_costs` then uses the relaxed map throughout that job. `_fanout` can relax in its short window before trying a longer off-pad escape. **Likely consequence:** solder loss on an ordinary land despite legal copper. Otter's nine counted in-pad vias are inspection candidates, not nine proven defects: `quality.py:_via_counts` doesn't distinguish original thermal vias, filled/capped vias or new open holes. | Use a six-pin connector with large lands and a pair that can escape by dogbone. Intersect the **finished drill and mask** with the lands; report original/new, pad number and assembly process. |
| 4 | **Certain — “keep the design's stitches” only applies to a heuristic subset.** `router/board.py:_stitching_vias` rejects a via near any same-net track endpoint, tests pad membership using a circle of radius half the short side, and tests zone *outlines*, not fill. `router/route.py:stitching_that_fits` checks free stitches after routing; its `cl` does not take the other net's class clearance or the via–via pair rule for the copper-to-via test. `main` can delete a free stitch named in an unconnected-items report and rerun DRC. Loss of a needed shield/return connection can be DRC-silent; an actual clearance violation should be referred to KiCad. | Fixture: a grounded connector fence, an elongated thermal land, and a high-clearance neighboring net. Account for **every input via by identity and function**, including those never admitted to `kept_vias`. Inspect the resulting gap in the fence. |
| 5 | **Certain — specified electrical geometry is often only advisory.** `router/board.py:_rules` can shrink the Default via; `load` reports but doesn't implement class-specific via sizes or class differential width/gap, and only puts non-Default widths **above** `rules.track` in `net_width`. Thus a deliberately *narrower* impedance class can be missed too. `route.py:Router.items` applies a tuning-profile width as a **ceiling**, not a target. `constraints/engine.py:derive` can compute targets, but `router/route.py:main` does not itself call `constraints/prepare.py:prepare`; check which working copy actually reaches it. KiCad interactive defaults are not necessarily DRC minima. | Give two nets different via sizes, one an impedance width below Default and a specified pair gap. Measure the final file against the requested per-layer geometry through the actual UI workflow. |
| 6 | **Certain — the late geometry passes don't preserve all search invariants.** In `router/route.py`, `_costs` expands other-net occupancy for a higher-clearance searching class; `_pull` subtracts its own footprint and uses `others > 0` without the equivalent class expansion. `_octile_clear` checks counts below width levels, not where or for how many millimetres the constriction lies. `_pull` fixes known endpoints but does not forbid a shortcut landing on other same-net copper along its new interior. That can create a new Y, overlap or loop without a short. `_run` also calls `_repair_planes` **before** final `_widen`: widening can close the last pour neck after repair. | A/B the saved geometry immediately before/after each pass on a high-clearance net beside a lower-class track, a branched same-net tree, and a narrow pour bridge. Run exact clearance and connectivity checks **after refill**. DRC should catch a real clearance error/open; it need not catch a worse branch or return path. |

Two small regression cases deserve inclusion even if you change no routing policy:

- **Certain — `router/grid.py:search` has inconsistent completion checks.** The scan branch requires `at_src`; the non-scan branch can stop on the decreasing-distance guard or loop limit and return a path based on the original finite-target `ok` alone. Test a bounded/early-stopped non-scan search and assert that *every* returned path begins in `src` and ends in `dst`. This is a false internal “routed” risk, not evidence that the five KiCad connectivity results are wrong.
- **Certain — voltage-to-ground is not net-to-net voltage.** `constraints/engine.py:derive` looks up spacing from each net's absolute voltage. For +24 V and −24 V the inter-net difference is 48 V; `constraints/standards.py:ipc2221b_b2` itself gives a different result at 48 than at 24. DRC can pass the wrong derived rule. Test opposite rails and explicitly exclude safety-isolation sign-off from beginner mode; ordinary board clearance is not an insulation specification.

## 3. Which wins are real, and which are accounting?

**Certain — the headline via ratio compares different populations.** `router/route.py:main` and `Router.quality` use newly routed vias in the numerator and `design_stats(input)` uses **all** original vias in the denominator. `router/quality.py:score` recounts vias on the written board. For a beginner buying the board, the relevant counts are:

| Board | Headline ours/designer | Actual output/designer |
|---|---:|---:|
| aioc | 51/88 | **75/88** |
| otter | 97/108 | **126/108** — direction reverses |
| veml7700 | 12/32 | **30/32** |
| adsbee | 9/6 | **9/6** |
| pic | 1/6 | **1/6** |

Pic really does have fewer separate vias, but is 106.5 mm longer. `Router._vias` does not count a layer transition through an existing plated pad as a new via, correctly for drill count, not as a measure of signal transitions. Verify both populations directly from the finished drill/copper files. Don't award points for deleting ground stitches.

**Certain — pair matching is not pair quality.** Otter's mismatch improvement, 2.15 to 0.02 mm, is real under the reported ruler. Coupled share barely changes, 0.712 to 0.721. `router/quality.py:score` credits a P sample for *any* nearby N segment on the same layer within `max(0.3 mm, 2.5 × clearance)` edge distance: no direction, target-gap tolerance or reciprocal N coverage required. `router/route.py:Router._tune_pair` matches sums over planar job paths; `_bump_at` adds a rectangular excursion to one member, and `_widen` can change the final gap. The top-level `coupled` is a pass counter, not a count of electrically qualified pairs (`_follow` can increment even for an unchanged accepted path). Aioc's measured mismatch actually gets worse, 0.87 to 1.54 mm. **Check instead:** connector-pin to receiver-pin paths, worst continuous uncoupled length, gap/width distribution, paired transitions and reference on the real stackup.

**Certain — three other proxies are useful diagnostics, not wins by themselves:**

- `router/quality.py:score` credits **any different-net adjacent fill** as reference. A floating island or unrelated rail can score like ground. `route.py:main` scores the designer's file as stored but saves a fresh refill of ours. Refill *copies of both* identically and test continuity to the intended reference.
- `quality.py:_decoupling`, `decoupling_pairs` and `_net_graph` measure only the supply side to a nearby pin on an 8+-pad footprint. Pour edges are straight distances between nodes in a polygon, potentially across a slot; unreachable cases drop out. Aioc's median even compares **11 vs 12** observations. Compare the same identified capacitor–IC pin pairs, including the ground leg and vias, and list misses.
- `quality.py:score` counts sharp corners at degree two; `verify/geometry.py:corners` separately counts acute multi-arm joins. Thus aioc can score **0.65** sharp/100 mm in one report and **2.18** in the other. All five outputs have a larger short-segment share than their designer. Some short segments are just width changes (`Router.items` splits there), not physical jogs. Likewise, a uniformly undersized rail can have **zero** `power_narrow_share`. Inspect the geometry and the worst loaded branch rather than optimizing either count.

**Likely — you are tuning to the development set.** The comments on `FOLLOW_CAP`, `_couple`, `_unvia` and `_run` in `router/route.py` give board-specific reasons for thresholds. Those are useful regression cases. These reports compare *designer vs current*, not *old router vs new router*; they cannot assign a gain or an increase in Ys to `_pull`. Freeze the settings, log before/after each pass (`_run` computes `fattened` and `pulled` but doesn't return them), and run blind boards with the same placements, rules, budget and KiCad version.

## What a human would mark on the plots

These are **guesses for review**, not net identifications from color. Pads, filled zones and inner copper are needed to confirm them.

- **aioc:** the designer's upper-left blue tracks leave as an ordered bundle. Ours threads several independent diagonals and layer changes through the central escape area. I'd ask which neighboring nets those are and whether a pin can still be rerouted without dismantling the bundle.
- **otter:** there are short, thick local pieces among long thin runs. I'd follow the supply from connector to load and inspect the *transition* between them, not admire the wide pieces. I'd also locate the 13 missing stitches relative to connectors and signal transitions.
- **veml7700:** the designer uses mostly short blue excursions. Ours spends a long blue diagonal and cross-board blue runs on a small board for essentially no length saving. Show the bottom pour underneath the top signals; this is the clearest visual candidate for a return-path regression.
- **adsbee:** the right-hand cluster changes from predominantly red routing to a blue corridor through several red runs. Highlight `/COMP_SIG`, `/COMP_REF` and their neighbors before accepting that trade. The objection is potential coupling into a sensitive circuit, not the color change itself.
- **pic:** the predominantly blue design has become predominantly red, with long perimeter runs and many width transitions. Ask whether the original side choice was for socket access, probing or solder-side repair. One via is not an answer to that manufacturing or service question.

## 4. Next three changes, cheapest first

1. **Ship a fail-closed release status.** Keep the editable output, but distinguish **routed**, **KiCad checked**, and **requires review**. Block an order-ready status for unconnected items, unwaived errors, unverified DRC, or unsupported critical constraints. Show item locations and suggested actions, not just type deltas. Guard the input path; report final-board counts. Acceptance test: the first three reports here cannot silently appear clean.
2. **Make “standard assembly; preserve existing intent” the default.** No new ordinary via-in-pad, no size-based thermal exemption, no implicit via shrink, no deletion of locked copper or designated return/thermal vias. Where support is missing, refusing to reroute that net is cheaper and safer than pretending to preserve it. Offer dogbone escape, a placement change, or an explicit fab-approved exception. Acceptance test: diff protected items and check actual drills against lands after export.
3. **Build one return-aware routing feature before another shape pass.** Start on two-layer boards: let the user designate the reference, preserve a return corridor for selected fast/sensitive nets, and flag a signal transition with no nearby return transfer. Evaluate against **KiCad's final fill**; feed the worst break back into rip-up. Validate on held-out boards by worst unsupported length, human review of the loop, and a bench comparison on a representative design. For a controlled-impedance pair you cannot yet route to width/gap/reference, report it as unsupported rather than length-tuning it into a pass.

**Stop trading protected copper, assembly process or reference continuity for 100% completion.** Keep shortening and straightening as tie-breakers *after* those conditions hold. For a beginner, “move this part or route this net manually, here is why” is a better output than a polished board with an undisclosed exception.