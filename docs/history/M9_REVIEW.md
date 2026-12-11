# M9 review: placement and routing direction (2026-12-04)
Status: historical (review or brief, kept as a record; its recommendations were decided in V5_DECISION.md and may be done, changed or dropped).

The owner asked for a second opinion on direction ("in case you're chasing your tail"). Reviewer:
google/gemini-4-neon via OpenRouter. Packet: a brief with the aims, results and current experiments, the M9 report,
GAPS.md and the placer source (working tree); personal details scrubbed. 44.9k tokens in, 16.0k out, 158 s, $0.38.

Checked against the code before acting: the solve has no density field (pairwise overlap only), and `inflate`
caps the area ratio at 2.5, so an 0603 gains at most 0.31 mm whatever the `spread` cap (that A/B was stopped).

---

Here is a blunt assessment of where the project stands, ranked by impact, followed by direct answers to all seven questions.

---

# Executive Verdict

**Yes, you are starting to chase your tail—not because the overall goal is wrong, but because you are tuning weights and caps on top of three structural flaws in the placer while flying blind on why boards fail to route.**

The corpus pivot (43 human boards, same router) was the right call and already paid off (1509 → 751 unconnected). Going from 38/43 broken placements to 41/43 complete was solid engineering. **Stop tweaking weights now.** The gap from 751 to 110 (and 18/41 to 31/41 fully routed) will not be closed by nudging `W_BLOCK` or `spread` cap.

---

# Ranked Findings (by Impact)

## 1. [Critical] Your placer has no whitespace distribution—it actively builds an unroutable brick
`placer.py:Problem.solve` claims "DREAMPlace style", but it is missing the defining half of DREAMPlace: **a global density / spreading field**.
- In `Problem.solve`, `ov = (same * ox * oy).sum()` only exerts force when two courtyards literally overlap (plus `GAP = 0.2 mm`, `softplus(beta=4)`). Beyond ~0.5 mm, repulsion is zero.
- Wirelength pulls every free part toward the center of mass until they collide at `0.2 mm` spacing. Then `Problem.legalize` spirals them into the tightest `0.2 mm` packing (`0.0 mm` for satellites), and `Problem.refine` pulls them even tighter toward their weighted medians.
- **This is literally why the owner observed "we cluster everything centrally."** Unlike ASICs (where 10 metal layers sit above standard cells), PCB components sit *on* the routing layers (`F.Cu`/`B.Cu`). Packing 0402s/0603s wall-to-wall at `0.2 mm` creates a solid copper/pad wall on `F.Cu` and leaves zero escape corridors—catastrophic on 2-routing-layer boards like `cm4`.

## 2. [Critical] Your seed selection actively picks the most congested placement
In `placer.py:place`:
```python
best = min(best, cand, key=lambda c: c[:2])  # c[1] = pr.hpwl(weighted=True)
```
Among your 4 seeds, you select strictly on **minimum weighted HPWL**, completely ignoring congestion, pin density, or crossings. Minimum HPWL systematically favors the most tightly clumped, least routable seed.

## 3. [High] Your current experiments (`spread` cap 1 vs 2.5 mm, `W_BLOCK` HPWL) are mathematically broken
- **`spread` cap A/B is a near no-op on passives.** Look at `placer.py:Problem.inflate`:
  ```python
  w, h, k = 2 * hw, 2 * hh, min(r, 2.5)
  it.inflate = min(cap, (-(w + h) + math.sqrt((w + h) ** 2 + 4 * (k - 1) * w * h)) / 4)
  ```
  Plug in an 0402/0603 courtyard (`1.5 × 0.8 mm`) at `k = 2.5`: `m = 0.31 mm`. Even at `ratio = 10x`, `k` is capped at `2.5`, so small passives can **never** get more than ~0.3 mm of extra margin (~1 track pitch), whether `cap` is `1.0` or `2.5`. You are only inflating large parts (>3.5 mm).
- **`W_BLOCK` as a single HPWL net (`placer.py:Problem.__init__`) does almost nothing for real sheets.** A 25-part schematic sheet turned into one 25-pin HPWL net puts gradient **only on the 2–4 extreme parts** (min/max x/y). The interior 20 parts feel zero force, and even the extreme parts feel `0.5`—weaker than a single 2-pin signal net (`1.0`). That is why `ottercast` and `eurorack` barely moved even at `W = 2.0`.

## 4. [High] You haven't diagnosed *why* the 15 failing boards fail, and your benchmark is noisy and polluted
- **Dirty metric:** `buspirate` accounts for **113 of your 751 unconnected (15% of the entire remaining error)**, and `M9_REPORT.md` admits its outline grabbed the panel rails so parts spread across the panel! Leaving a known broken frame in your headline total distorts every experiment.
- **Noise:** `mushak` swung from `30` to `61` on an unrelated fix. Any 3-board, 1-seed A/B (like your `1x / 0.3x / 0.1x` test) is mostly noise.
- **No failure taxonomy:** You have not opened 5 failing boards (`am32`, `m2-pcie`, `mushak`, `RP2040_base`, `cm4`) side-by-side against the designer's layout to count *what kind of failure* is killing the router (walled-off F.Cu passives? bad IC rotation twisting a bus? macro on wrong side of the board? via starvation under dense clusters?). Tuning without a failure taxonomy is guessing.

## 5. [High] 5–45 minute placement runtime is crippling your iteration loop
`hw-pdnode` took **48 minutes** just to place. Why?
- `Problem.solve` computes $O(n^2)$ pairwise overlaps (`torch.triu_indices`) in `float64` on CPU for ~9,000 Adam steps across 4 seeds.
- `Problem.refine` rebuilds `others = [_occ(q) for k, q in enumerate(self.items) if k != i]` inside the inner loop for every movable part.
- Slow placement forces you to run 1 seed per board and 3-board A/Bs, which causes the noise problem above. Speed here is not "code style"—it is what unlocks 3-seed scientific experiments.

## 6. [Medium-High] Rotation and macro placement get locked in too late and too blindly
In `placer.py:place`:
- `solve` runs 1,500 iterations with every free part at `rot = 0`, ramping `lam` to `200`.
- Only *then* does `choose_rotations` run (optimizing pure `local_cost` with no awareness of crossings or congestion).
- Then the second `solve` starts at `lam0 = 5.0` and ramps to `500.0`, where overlap walls prevent parts from swapping sides of an IC or unwinding bus tangles.

---

# Direct Answers to Your 7 Questions

## 1. Direction: Is flat placement a dead end, or should you floorplan blocks first?
**Flat analytical placement is NOT a dead end.** Hard hierarchical floorplanning (packing schematic sheets as non-overlapping macro rectangles) is usually *worse* for PCBs:
- Many hobby/mid-size KiCad schematics are flat (1 sheet), or sheets are organized by schematic convenience ("Power", "Connectors", "MCU") where parts from one sheet physically belong distributed across the board (e.g., decoupling caps, pull-ups, ESD diodes).
- Hard macro boxes create artificial dead zones and poor pin-to-pin alignment across block boundaries.

**What IS a dead end is flat placement without global spreading and without macro/passive hierarchy.**

**What to build, in order, with the least code:**
1. **Grid density / whitespace spreading in `Problem.solve` (~40 lines):** Add a differentiable 2D bin-density penalty (smooth bell-shaped or bilinear-splat cell area onto a coarse grid, penalize bins exceeding `target_density = min(0.70, 1.25 * board_utilization)`). Keep pairwise overlap only at short range to prevent literal overlaps. This immediately stops central clumping and distributes whitespace into routing channels.
2. **Mid-solve IC rotation (~15 lines):** Run `choose_rotations` on ICs/multi-pin parts partway through the solve (e.g., at iter 400 and 800 while `lam` is still low and parts can still slide around each other), not just once at the end when frozen.
3. **Asymmetric passive-to-IC forces (~10 lines):** In `Problem.solve`, `.detach()` the owner IC's position in decoupling/satellite pair terms during the coarse solve (or weight them down on the IC side). Right now `placer.py:224` pulls the IC toward its 20 passives with the same force (`3.6` / `1.8` each) that pulls passives toward the IC, anchoring ICs to wherever their passives randomly landed.
4. **If blocks still matter *after* fixing spreading (~10 lines):** Replace the broken HPWL block net with a **star/centroid pull**: `sum_i ||p_i - mean(p_block)||` with a small weight (`0.1–0.3`), excluding parts already owned by an IC outside the sheet. Every part in the block actually feels a gentle pull toward its sheet's centroid.

*Uncertainty:* I have not seen the rendered placements of `cm4`, `RP2040_base`, or `mushak`. If visual inspection on Day 1 shows that whole functional blocks (e.g., an Ethernet PHY + magnetics, or a buck converter) are landing on the wrong side of the board due to global local minima, then a lightweight **macro-first pass** (solve ICs + connectors first with passives collapsed onto their owners, then release passives) is the right next step—still much simpler and cleaner than rectangle floorplanning.

## 2. Congestion: What is proven and cheap?
Do these three things, in order:

1. **Fix `Problem.congestion()` (`placer.py:451`) before trusting it:**
   - **Multi-pin net factor:** Multiply `(w + h)` by `1 + 0.3 * sqrt(max(0, n - 2))` (standard RUDY correction; a 15-pin net is not `w + h` mm of wire).
   - **Subtract pad/via blockage from capacity:** On a 2-routing-layer board (`cm4`), component pads and THT holes consume outer-layer routing capacity directly. Subtract `pad_area / bin_area` from the outer layers' capacity (clamped to a small floor like 0.1).
   - **Skip plane-covered power nets:** `run.py:routing_layers` rightly removes inner plane layers from capacity, **but `congestion()` still counts all `roles.power` nets as routed tracks!** If a power net has a zone covering >50% of an inner layer, exclude it from RUDY demand.
2. **Whitespace-budgeted iterative inflation (not capped at `k=2.5` or `1.0 mm`):**
   - Remove the `k = min(r, 2.5)` choke point.
   - Instead, scale inflation from `max(0, ratio - 0.8)` and normalize so total inflated courtyard area does not exceed ~85% of available board area (so it can never make the board unplaceable). Run 2 outer iterations of `inflate -> short re-solve`, and **keep the inflation margins active during `refine()`** (which you already do, good) or skip `refine()` in congested bins.
3. **Use your GPU router as a 5-second congestion oracle (highest-leverage EDA move):**
   - You already have a fast GPU PathFinder engine. Run **5–10 negotiation rounds** (or a coarse 0.2 mm grid global route, ~2–5 s) on each of your 4–8 placement seeds.
   - **Step 3a (trivial, ~30 lines):** Use the GPU global-route overflow (not HPWL!) to **pick the best seed**. This alone fixes Finding #2 and cuts variance dramatically.
   - **Step 3b (next):** Feed the real GPU congestion map (which already knows exact pad blockages, pin escapes, and keepouts) directly into `inflate()` in place of RUDY. This is the proven routability-driven placement loop (NTUplace4dr / DREAMPlace-Routability).

## 3. Measurement: Is the corpus test sound, and how to cut noise cheaply?
- **The corpus concept is sound.** Real human designs + same router + unconnected delta is the right north star.
- **Fix the hygiene:**
  - Exclude or fix broken frames (`buspirate` panel rails) immediately. Don't let 1 broken frame represent 15% of your score.
  - Report **two** headline numbers: (1) **boards fully routed (0 unconnected, 0 DRV)**—this matches your stated aim—and (2) **median / winsorized sum of `(ours - hand)` unconnected** so `cm4` doesn't drown out 20 small boards.
- **Cut noise cheaply (two-tier benchmark):**
  - **Tier 1 (dev loop):** Pick ~10–12 mid-size boards with real signal (`am32`, `m2-pcie`, `werkzeug`, `mushak`, `pico-ice`, `ottercast`, `RP2040_base`, `cm4`, `hw-pdnode`, `bitaxe`, `debugger`), **3 placement seeds each**, routed at a shorter budget (60–120 s). *Check first* on your existing logs whether 60 s or 120 s unconnected correlates strongly ($r > 0.9$) with 300 s—I expect it does, since you noted earlier that later rounds rarely change much, but verify before switching.
  - **Tier 2 (weekly gate):** Full ~38 clean small+mid boards at 300 s.
- **Placement-only proxies:** Compute `HPWL / hand_HPWL`, `fixed RUDY overflow`, and `ratsnest edge crossings` on your *existing* 41 placements and check correlation against the 41 routing outcomes you already have (zero compute cost). Use them as fast sanity checks, never as the sole target.
- **Is "unconnected after 300 s" the right target?** Yes, for 2–4 layer hobby/mid-size boards on a GPU router. If the designer's placement routes in 300 s and yours leaves 60 nets unrouted, giving the router 30 minutes is just hiding a bad placement.

## 4. Where are we chasing our tail?
Specific items in `M9_REPORT.md`, `GAPS.md`, `function.py`, and `placer.py`:
1. **`spread` cap 1 mm vs 2.5 mm A/B:** Broken by `k = min(r, 2.5)` in `placer.py:478` (doesn't meaningfully inflate small passives). Kill this experiment.
2. **`W_BLOCK` 0.5 vs 2.0 A/B:** Broken by representing a whole sheet as one HPWL net (`placer.py:130`). Kill this experiment.
3. **Single-seed 3-board A/Bs (`mushak`, `am32`, `buspirate`):** `mushak` has 2x run-to-run noise and `buspirate` has a broken outline. Stop drawing conclusions from <10 boards or 1 seed.
4. **Leftover `dual_smd` rules with zero measured routing benefit:**
   - `stack` (`function.py:107-121`, `placer.py:238`): 76.2 with vs 76.2 without (6-run A/B).
   - `escape_room` (`placer.py:528-544`): 76.2 with vs 75.5 without (6-run A/B).
   - `shunt` rule (`function.py:124-128`): *worsened* routing by +7 unrouted, tuned on 4 boards.
   - `buck` rule (`function.py:146-152`): 0 effect on routing, buck breaches went 5 → 7.
   - `run.py:345-349`: hard-coded `function._prefix(o) == "Q"` side-lock for pinned FET gate resistors—a pure `dual_smd` patch.
   *(Note: the `POW_GND` regex fix and crystal case-pin fix from `mushak` were legitimate general bug fixes, not per-board patches.)*

## 5. Audit of weights and constants
- **`W_DECOUPLE = 3.6, W_SATELLITE = 1.8, W_CRYSTAL = 3.0, W_STACK = 1.8`** (`function.py:19-21`): Much better than 12/6/10, but **risky while symmetric** because passives pull their owner IC (fix by detaching IC gradient in pair terms). Also, `function.py:72-89` assigns decoupling caps round-robin across all ICs on a rail (`load[c[0]]`), which forces equal caps onto a 5-pin LDO and a 64-pin MCU; weight by IC power-pin count or allow cap-to-pin reassignment after coarse solve.
- **`GAP = 0.2` mm** (`placer.py:23`): Fine as a **hard legality floor**, terrible as the **placement spacing target**. Separate `MIN_GAP = 0.2` from density spreading.
- **`EDGE_MARGIN = 0.5` mm** (`placer.py:24`): **Too strict for courtyards.** Courtyards already include 0.25–0.5 mm clearance around pads, so `courtyard + 0.5 mm` pushes copper ~0.75–1.0 mm off the edge (already broke `pocketmage` U1). Use `0.2 mm` on courtyards (or enforce `0.4 mm` on pads directly).
- **`SILK_REACH` (1 mm):** Reasonable defensive heuristic against sloppy footprints; low risk.
- **`0.3 mm overhang rule` (corpus harness):** Fine for framing connectors/antennas/faders, slightly risky if a designer placed a non-mechanical IC with a sloppy courtyard right at the edge. Log pinned non-connectors per board to catch false positives.
- **`< 50 % plane rule` (`run.py:routing_layers`):** Directionally right, **two bugs**: (1) divides by outline bounding-box area instead of polygon area (wrong on non-rectangular boards), and (2) removes plane layers from capacity without removing plane-covered power nets from RUDY demand (`placer.py:458`).
- **Hidden risky constant:** `lam0 = 0.05, lam1 = 200.0` (`placer.py:181`) is unnormalized to board size and net count; on large boards (`hw-pdnode`, `cm4`) the ratio of wirelength to overlap scales differently than on 20-part boards.

## 6. Routing side, briefly
**Pause all new router features** (diff pairs, length matching, blind vias, etc.)—placement is clearly the 6x larger bottleneck (751 vs 110).

Two narrow router exceptions that directly help placement:
1. **Expose a 5-second GPU global-route / negotiation congestion probe** so the placer can rank seeds and get real congestion maps (see Q2).
2. **Preferred layer directions (H/V)** (listed as open in `GAPS.md` M1): this is the single cheapest router change that makes a PathFinder router dramatically more tolerant of imperfect, slightly tangled auto-placements, because it stops F.Cu and B.Cu tracks from slicing across each other and starving corridors.

## 7. Concrete 2-Week Plan

### Days 1–2: Stop guessing — Diagnose & clean the benchmark
- **Visual failure taxonomy:** Open 5 failing boards (`am32`, `m2-pcie`, `mushak`, `RP2040_base`, `cm4`) in KiCad alongside the designer's board. Tally the root cause of unrouted nets (e.g., F.Cu passive wall, bad IC rotation/bus twist, wrong macro location, via starvation).
- **Clean the corpus:** Exclude/fix `buspirate` panel rails. Define your **10-board Tier-1 dev set** (3 seeds each). Check 60 s / 120 s vs 300 s correlation on existing logs.
- **Zero-cost proxy check:** Correlate HPWL ratio, fixed RUDY overflow, and ratsnest crossings against your existing 41-board routing results.

### Days 3–4: Make placement 10–20x faster
- Switch `Problem.solve` from `float64` to `float32`; replace global $O(n^2)$ pairwise overlap with a **coarse grid density term** + local/short-range overlap (or spatial hashing).
- Fix `Problem.refine` rebuilding `_occ` for all parts inside the inner loop.
- **Exit criterion:** `am32`/`mushak` place in <15 s; `hw-pdnode`/`cm4` in <2 min.

### Days 5–8: Fix the placer's core architecture
- **Whitespace spreading:** Tune grid density target (`min(0.70, 1.25 * util)`) in `Problem.solve` so parts spread naturally across the board instead of clumping at `0.2 mm`.
- **Mid-solve IC rotations + detached passive-to-IC forces** in `Problem.solve`.
- **Fix RUDY** (multi-pin scaling, outer-layer pad blockage, exclude plane-covered power nets) and replace `k = min(r, 2.5)` with whitespace-budgeted inflation.
- **Fix seed selection:** Replace minimum HPWL in `placer.py:place` with a routability score (first fixed RUDY overflow + HPWL; then, if feasible in 1–2 days, a 5-second GPU PathFinder congestion probe over 6–8 seeds).

### Days 9–10: Prune dead weight & run Tier-1 A/B
- Run the 10-board × 3-seed Tier-1 benchmark before/after the Days 5–8 changes.
- Only if the Day-1 taxonomy shows sheet fragmentation is still hurting routing *after* spreading is fixed, test the **star-net** block cohesion term (`~10 lines`).
- Clean out or disable the zero-effect `dual_smd` rules (`stack`, `buck`, `Q` side-lock) if they don't help on Tier-1.

### Days 11–14: Full corpus validation & next bottleneck
- Run the full clean ~38-board corpus at 300 s.
- **Target:** Small+mid unconnected from `638` (excluding `buspirate`) down to **< 250**, and fully routed from `18/40` to **≥ 26/40**.
- If `cm4` / `RP2040_base` / `ottercast` still fail due to macro-level tangles, use Days 13–14 to prototype a 2-phase macro-first solve (ICs first, then passives) or preferred H/V routing directions.
---

## Follow-up: failure taxonomy on five boards (2026-12-04, our placement, run 2)

KiCad DRC unconnected items on the routed boards; "crowding" = pads within 2 mm of the item's end, median, against
the board's median pad.

| board | unconnected | crowding at failures / board | end types (most) | note |
|---|---|---|---|---|
| am32 | 12 | 9 / 5 | R-track, U-U | |
| m2-pcie | 5 | 17 / 8 | J-J (all) | PCIe pairs between the two pinned connectors |
| mushak | 61 | 8 / 6 | R-U, C-R | many on ground / power nets with sheet-local names (GND_s, GND_1, +3V3_s) |
| RP2040_base | 64 | 11 / 4 | U-U (34) | our ICs packed into one 30 x 20 mm knot; the designer spread them over the same area. Our signal HPWL is lower (4204 vs 4620 mm) |
| cm4 | 220 | 15 / 9 | J-J, J-R, D-J, U-U; GND 32 | GND links that never reached the plane: no room for a via in the packed cluster |

Failures sit where pads are 1.5-3x denser than the board's median, and on two boards our wirelength is equal to or
below the designer's. The gap is distribution (whitespace), not wirelength, which backs the review's first finding.
Side finding: mushak's sheet-local ground names (GND_s, GND_1, GND_4) are not ground to us, so they get no plane
treatment.

## Follow-up review 4 (Gemini 4 Neon, 2026-12-04 evening, $0.33)

Asked again whether the work since the review is sound. Its points, with our check:
- **The post-solve steps undo the density spreading** (`macro_search` places ICs on pure weighted HPWL; `refine`
  pulls every free part to its weighted-median target down to GAP 0.2 mm). Plausible explanation for Tier-1
  603 -> 592; being measured per stage (RUDY p95, nearest-courtyard gap) before any fix.
- **Don't tune knobs on the RUDY proxy.** Seed 10 vs seed 0 of the same code: proxy 1.28 vs 1.31 (better), routed
  414 vs 377 (worse). The proxy (Spearman 0.47 as a ratio) is a coarse sanity check, not a target. INFLATE_AT /
  SEED_SLACK / INFLATE_MAX tuning stopped.
- inflate() runs before macro_search() moves the ICs; congestion() has no pad blockage; macro_search keeps each
  IC's rotation.
- Highest-leverage next step: pick seeds by a few seconds of real GPU negotiation (overflow), not by HPWL or RUDY.
- Measurement: pocketmage out of Tier-1 (39 unconnected on the designer's own layout); report boards at 0,
  sum of (ours - hand) without cm4, and cm4 separately; 2-3 seeds per board; check whether 90-120 s route
  budgets rank like 300 s.
- Wrong: it repeats the taxonomy note that mushak's sheet-local grounds (GND_s, GND_1) aren't ground. They are
  (`roles.ground` has them; checked).
- **Checked, and refuted for spacing:** per stage on mushak / ottercast / debugger, refine does tighten (debugger:
  parts within 0.3 mm of a neighbour 28 % -> 80 %), but the designers pack as tight or tighter (same metric on
  their layouts: mushak 82 %, ottercast 100 %, debugger 72 % with median gap 0.14 mm vs our 0.24 mm). Our RUDY is
  still 1.1-1.5x theirs at the same packing, so the gap is arrangement (which parts neighbour which, pin
  orientation), not whitespace. Whitespace spreading (density term, inflation) is the wrong lever; a seed / arrangement
  pick by real routability and rotation-aware moves are not.

## Third opinion (GPT-6.2 Astra, 2026-12-04 night, $0.51; brief in docs/history/M9_REVIEW5_BRIEF.md)

Verdict: keep the analytical placer, stop inflation tuning, and before building a selector or new algorithm,
measure whether the candidates we already generate include a much better one (failing to *recognise* vs to
*generate* a good arrangement). Gemini was right on routed benchmarks and discrete moves, over-confident on
whitespace and on a short GPU probe being the cure. Code findings, each checked against the source:
- Restarts are not independent: `solve(init=True)` re-randomises x/y but keeps the previous attempt's rotations
  and sides, so seed s depends on the seeds before it. **Confirmed.**
- `refine` swaps same-size parts with no legality check (origin offsets, pad extents, escape margins differ).
  **Confirmed.**
- `macro_search` takes the IC's current spot as the incumbent without checking it is legal, so an illegal home
  can beat every legal grid spot. **Confirmed.**
- If the first attempt fails, no other seeds are tried (`range(seed + 1, seed)`). **Confirmed** (by design for
  the grow loop, but it skips seeds that might fit).
- `rudy95` in the placer (p95 over positive bins, board-scaled bins) is not the proxy's statistic (1 mm bins under
  pads); congestion credits full density to partly covered bins.
Plan it proposes: (1) controls: restart isolation, legal swaps, a hand-coordinate replay through our own
schematic -> board path (does the reconstructed designer layout route like the original?), repeat-route one saved
board for router noise; (2) candidate headroom: route all four legal candidates per board, compare HPWL pick /
median / best; build a selector only if the gap is large, and judge it by within-board selection regret;
(3) longer routes on a few boards (time penalty vs unroutable); a single causal edit (rotate the implicated IC,
clear one exit) on a persistent failure; (4) then rotation-aware macro moves (joint position x quarter-turn,
owned passives transformed with the IC). Reporting: keep all 14 boards visible, paired wins/ties/losses, median
excess, cm4 separate, pocketmage in a labelled stratum rather than dropped.

## Review 6: both models on "what generates designer-like arrangements?" (2026-12-05, Neon $0.35, Astra $0.45)
Brief: docs/history/M9_REVIEW6_BRIEF.md. Both put the same item first:
- **Unpoured local supplies weighted as if poured.** `net_weight` gives any power / ground-named net 0.02-0.5 and
  `congestion` drops it, whether or not a zone carries it in the routed board (mushak's sensor sheets' +3V3_s /
  GND_s; mushak's frame has no pour at all). **Checked:** of 844 unconnected items over 32 routed seeds, 136 are on
  unpoured power / ground nets (mushak 79 of 140), 169 on poured ones, 539 on signals. Implemented the bounded test
  Astra proposed (<= 8 pads, no zone in the frame -> signal weight; big rails unchanged); A/B running.
- Gemini: ICs are locked at rot 0 because `local_cost` includes the IC's own follower pairs. **Partly confirmed:**
  our IC rotations skew to 0 (bitaxe 29 of 48 vs designer 5 of 12; debugger 11 of 16 vs 0 of 4), not locked.
  It also proposes an ablation (designer's ICs pinned, our placer for the rest) to split the gap into macro vs
  local placement; and outward pin-normal targets for owned passives, a freer post-macro re-solve.
- Astra: find the missing arrangement on saved routes before building (pin access, bank order inversions, follower
  side relative to its owner pin, block position behind connectors), then one counterfactual edit; second choice a
  pin-side-aware detailed-placement move after refine. Code: anchored / hold parts can be translated by
  macro_search (not exercised by the corpus frame, which has no anchors; matters for `hint` runs); the exact
  outline test misses a slot crossing a courtyard between samples; the side solve snapshots geometry from the start
  side. Our brief said "designer 35" for eight boards where the fair baseline sums to 43; corrected.
- Both: ~3.7x the fair baseline is a credible prototype result, not parity; expect much better on boards whose
  replay routes to 0; no published PCB auto-placer number to compare against.

## Review 7: both models on "IC position is the gap; how do we find it?" (2026-12-05, Neon $0.30, Astra $0.37)
Brief: H1 / H1p (designer IC positions pinned: 888 -> 159 / 172 with our rotations), our own weighted HPWL prefers
the designer's IC spots by 22-27 % on ottercast / mushak / debugger and barely separates them elsewhere.
- Both rank (a) search over IC arrangements first, a calibrated route probe or targeted IC objective next, learned
  position priors last ("chasing a dream" with ~100 boards, one label per design).
- Astra: **bug in our pending fallback** (finer grid when no grid spot is legal): the loop broke before the first
  grid pass whenever the current spot was legal, so legal ICs were never searched. **Confirmed**; the routing batch
  was stopped and discarded. Fixed (always the normal grid; the finer grid only if nothing was legal), with a test
  that a legal but costly IC still moves. The "bare part" last pass was dropped: both point out the legaliser
  re-applies inflate (it steps escape down but never inflate) and drags the part off again. **Confirmed** in code.
- Both: macro_search scores a move with only the IC's direct followers carried; other connected passives stay at
  coordinates solved round the old spot, so moving an IC towards its connector looks expensive. **Confirmed**
  (`g` takes direct owners only). Gemini: pin the best IC arrangement and re-run the full passive solve (what H1 does);
  Astra: generate several legal IC arrangements, place the passives round each, keep the lowest weighted HPWL.
- Astra's control: pin our own IC poses and re-place the rest (H0), to separate "IC positions" from "pin + fresh
  passive solve". Running. Gemini's confound: H1p also gives the designer's side. **Checked:** am32 and debugger
  have every IC on top in both layouts and still gain (42 -> 21, 38 -> 0); mushak we put 3-4 ICs on the bottom
  (designer none).
- Astra: the 888 baseline predates carry (the six boards' carry sum is 815); label cohorts. Noted.

## Review 8: top-down challenge of goals, approach and process (Astra only, 2026-12-05, $0.50)
Asked by the owner after a run of null placement A/Bs. Verdict: "Keep the router. Stop trying to automate the
floorplan." Main points:
- Goal: replace "autonomous schematic -> board" with "unattended completion of an approved floorplan" (user /
  expert places the key ICs, connectors and critical circuits; the tool places passives, routes, verifies). H1
  (designer ICs pinned: 888 -> 159) is the evidence that this division of labour works with what exists.
- Measure accepted boards (parity, DRC under real fab rules, reviewed intent) and hands-on time, not aggregate
  unconnected counts; the 43-board corpus becomes a regression set.
- Build vs buy: keep the KiCad workflow pieces (import / write-back, locks, ownership roles, verification,
  replay). Keep our router only if it beats Freerouting on identical placements (never compared fairly since the
  pilot). Park autonomous IC placement, plan search, LLM revision (5 wins in 58 rounds).
- Technique: HPWL + greedy legalisation is the wrong tool for floorplanning, not mis-tuned; routing must protect
  planes (pico-ice retry split +3V3).
- Process: one immutable worktree per job with a manifest (commit, inputs, host, seeds); boards not seeds are the
  independent cases; ablate before tuning; reviewers to falsify one claim, not to generate backlog (both promoted
  the poured rule; it lost).
- Plan: owner picks one real board and an experienced reviewer; ten untuned framed designs; hybrid workflow vs
  Freerouting on identical placements; go / no-go at 8 / 10 clean and the owner's board approved for fabrication.
- **Correction to our brief:** we told the reviewer the router had not been compared fairly with FreeRouting since
  the pilot. It had, on the 16 pilot boards with identical inputs and scoring (docs/history/M10_REVIEW.md, T1): FreeRouting
  produced no result on 8 boards in 300 s (4 still none at 1800 s), left more unconnected on 4 of the 8 it finished,
  and broke rules Specctra does not carry; ours 0 errors on 15 of 16. Router kept as the default.
- **Owner's decisions (2026-12-05):** aims are a mix of own use (maybe others), a general tool and learning; no
  target board yet; the user places the parts that carry design intent (connectors, edge parts, key ICs), the tool
  places the rest and routes; small / mid boards only. Autonomous placement of every part is dropped as a goal.
- **Retraction:** the H1 / H1p / H0 results that briefed reviews 7 and 8 were invalid: the pinned ICs were missing
  from the written boards (docs/history/M9_REPORT.md, "RETRACTION"). The owner's product decisions stand on their own
  (user-placed parts fixed; the tool does the rest), but nothing yet shows how well the tool does in that setup.
