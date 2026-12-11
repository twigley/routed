# M11 external review: routing quality, rules and measurement (2026-12-09)
Status: current. Reviewers: google/gemini-4-neon ($0.64) and openai/gpt-6.2-astra ($1.21), via OpenRouter. Packet: the brief
(docs/history/M11_REVIEW_BRIEF.md), the scorer, router and constraint sources, quality reports and designer-vs-ours pictures of
five boards (aioc, otter-iron, veml7700, adsbee, pic_programmer; all 0 unrouted); personal details scrubbed.

## Our checks (measured on the five boards, today's code)
| claim | who | verdict | evidence |
|---|---|---|---|
| Decoupling metric is wrong: a track is counted more than once in `_net_graph` | GPT | **Confirmed** | a straight 10 mm track measures 30.0 mm. Every `decoupling_mm` so far is wrong |
| `_widen` leaves stale footprints, so wide tracks are missing from occupancy | GPT | **Confirmed** | aioc: 45 of 45 widened connections stale, 23,781 cells missing |
| Power nets are pinched; `power_width_ratio` hides it | both | **Confirmed** | aioc VBUS: 83 % of our length under 0.6 x max width (designer 0 %), +3.3VA 76 % (0 %), otter VBUS 78 % (0 %); ratio still reported ~0.9+ |
| USB pair on aioc is not recognised (`/USB-DP`, `/USB-DN`) | both | **Confirmed** | `_pairs` returns [] on aioc; router and scorer both skip it |
| Stitching / thermal vias are deleted and not replaced | both | **Confirmed** | designer vias with no track on them: aioc 48 of 88, otter 45 of 108, veml7700 21 of 32; `route.write` drops all vias |
| Vias land in SMD pads in normal routing | Gemini | **Confirmed** | via centre in a same-net SMD pad, ours / designer: aioc 12/2, otter 20/12, veml7700 6/0, adsbee 1/0 (of ours on parts with <= 4 pads: 7, 7, 4, 0) |
| Default track capped at 0.25 mm, default vias shrunk | both | **Confirmed** | `board._rules`; `skipped_rules` of the reports |
| Plane protection only when exactly one outer layer is poured | Gemini | **Confirmed** (code) | `grid.py`: `len(poured) == 1` |
| `routing_errors` is a name filter (items starting "Track"/"Via"), not attribution | both | **Confirmed** (code) | zone / pad items are never counted |
| ... therefore we introduced errors we do not see | both | **Not on these boards** | refilled input vs output, error counts by type: nothing new or higher on any of the five (counts only, not item-matched) |

Not checked yet: dropped / mangled rules (`keepaway` with `||`, pair gap, skew), `si_rules` layer indices on 4 layers, voltage
rules (bipolar rails, mains), locked / intentional copper being replaced, and everything judged from the pictures.

## Plan (proposed)
1. Fix the two bugs: decoupling graph, footprint cache after widening.
2. Make the scorer tell the truth before adding costs: power bottleneck (narrow share / min width away from pads), pair
   names (`-DP`/`-DN`, `D+`/`D-`), DRC difference against the input, stitching-via and via-in-pad counts.
3. Then routing quality: route power wide during negotiation, no via-in-pad on non-thermal pads, keep stitching / thermal
   vias, stop shrinking the user's width and via sizes, pair names, geometry cleanup, a real pair mode.


## Progress (2026-12-09): steps 1 and 2 done
Fixed: the decoupling graph (a track was counted up to three times), the stale footprints after widening, pair names
`DP`/`DN` with any separator. Added to the scorer, for the designer's board and ours alike: `power_narrow_share` (share
of power copper under 0.6 x the width the net runs elsewhere), `vias_in_smd_pad`, `vias_without_track`. The router report
now counts DRC errors the input board did not have (`new_by_type`) in `routing_errors`, so the clean verdict sees them;
`narrower_than_designer` compares median with median. Same five boards, after (all 0 unrouted, no new DRC errors):

| board | narrow power, designer / ours | vias in SMD pads | vias without a track | decoupling median mm | pair coupled |
|---|---|---|---|---|---|
| aioc | 0.29 / 0.58 | 2 / 12 | 48 / 0 | 2.4 / 1.6 | 0.82 / 0.72 (now recognised) |
| otter | 0.36 / 0.56 | 12 / 20 | 45 / 3 | 2.7 / 1.9 | 0.71 / 0.51 |
| veml7700 | 0.15 / 0.28 | 0 / 6 | 21 / 0 | - | - |
| adsbee | 0.00 / 0.14 | 0 / 1 | 0 / 0 | 18.9 / 13.2 | - |
| pic | 0.00 / 0.14 | 0 / 0 | 0 / 0 | 8.3 / 6.3 | - |

Next: step 3 (power wide from the start, no via-in-pad, keep stitching / thermal vias, keep the user's widths, geometry).

### Step 3.1: no vias in SMD pads (2026-12-09, measured on the 3070 machine, CUDA; laptop XPU gave the same numbers)
Vias are kept out of SMD pads (exposed thermal pads excepted). A connection with no other legal way, and differential
pairs, may still use one. All five boards: 0 unrouted, no new DRC errors; vias in pads aioc 12 -> 1, otter 20 -> 6,
veml7700 6 -> 0, adsbee 1 -> 0; aioc 3 % longer. **Known regression:** otter's USB pair coupling 0.51 -> 0.01. The pair
nets are exempt from the rule; the other nets' tracks moved and the second leg of the post-hoc nudge (`_follow`) no
longer finds a coupled path. The nudge is that fragile: the fix is a router that routes the pair as one (moved up).

### Step 3.2: stitching and thermal vias are kept (2026-12-09)
Through vias with no track on them, in a pour or pad of their net, stay. Those inside a pad (thermal) are fixed obstacles;
free-standing ones are dropped only where our copper collides (`stitching_vias` in report.json). As fixed obstacles all of
them stayed but aioc got 10 % longer and 8x slower, so not that. Surviving: aioc 22 of 48, otter 26 of 45, veml7700 19 of
21; 0 unrouted, no new DRC errors, length and time as before. Open: re-stitch what was dropped.

### Step 3.3: the user's track width (2026-12-09)
Nets are routed at up to 0.25 mm and then widened to the Default class width wherever it fits (before: capped).
pic_programmer (0.5 mm): 188 -> 911 mm at 0.5. All six boards: 0 unrouted, no new DRC errors. Also fixed: the box
estimated for copper text was too small for '=' and '>' (a track 0.15 mm from it).
**Via size not done:** keeping vias up to 0.8 mm cost eurorack-pmod 1 unrouted connection and 2.5x the time, so a
Default via over 0.6 mm is still shrunk, with a warning.

### Step 3.4: supply nets get their width more often (2026-12-10)
After routing, a supply / wide-class connection with narrow stretches is re-routed between the same ends around the
finished tracks, kept when wider, at most 1.3x longer and with no more vias. Share of supply copper necked: aioc
0.58 -> 0.45, otter 0.60 -> 0.54, veml7700 0.35 -> 0.15, adsbee 0.14 -> 0.08, pic_programmer 0.15 -> 0.07; same
vias and time, 0 unrouted, no new DRC errors.
**Tried and dropped:** reserving the wide footprint during negotiation: mixed (aioc 0.69 necked, 17 more vias).

### Step 3.5a: jogs pulled straight (2026-12-10)
A last pass turns a stretch of two or more bends into one 45-degree bend where that is clear, no narrower and between
the same branch points and vias. Segments per 10 mm down about 28 % on the five boards, 0 unrouted, no new DRC errors.
Y joins (a branch under 90 degrees) rose with step 3.4 (aioc 4 -> 9, no acute corners added); keeping branch angles
there cost most of 3.4's gain, so they stay.

### Step 3.5b: pairs routed first (2026-12-10)
Differential pairs are routed side by side on the empty board and held while everything else routes around them
(released when a connection finds no legal way). otter's USB pair: 0.01 -> 0.72 coupled (designer 0.71), at the price of
4 more vias, 1.5 % more length and more necked supply copper there (0.53 -> 0.58); aioc 0.72, as before (designer 0.82).
A kept stitching via that the new routing cuts off from its pour is now removed after the DRC (one on aioc).
Still not a true coupled-pair search: the second net follows the first.

### Step 3 as a whole, five boards (the 3070 machine; start = after steps 1 and 2)
| board | narrow supply | vias in SMD pads | pair coupled | stitching / thermal vias |
|---|---|---|---|---|
| aioc | 0.58 -> 0.47 | 12 -> 0 | 0.72 -> 0.72 | deleted -> kept where they fit |
| otter | 0.56 -> 0.58 | 20 -> 9 | 0.51 -> 0.72 | same |
| veml7700 | 0.28 -> 0.14 | 6 -> 0 | - | same |
| adsbee | 0.14 -> 0.08 | 1 -> 0 | - | - |
| pic | 0.14 -> 0.08 | 0 -> 0 | - | - |

All 0 unrouted, no new DRC errors; eurorack-pmod too. Not done: keeping Default vias over 0.6 mm (3.3).

## Review (verbatim): gpt-6.2-astra

### M11 review — make “routed” and “ready to build” different verdicts

- **1. [Certain] The weakest claim is “0 routing errors on all five.”** All five reports say **zero unconnected**; that is a useful result. Only **adsbee and pic** report zero KiCad errors. `router/route.py:main` counts an error as routing-related if an item’s English *description* starts with `"Track"` or `"Via"`. That is an item-label filter, not a test of what caused the violation. A moved track can starve a thermal whose reported items are a pad and a zone. Conversely, the presence of a via does not establish that the router introduced an existing violation. The shown CLI writes the counts and returns `0`; it does not itself enforce a legality gate. **Verify:** run this CLI on a known failing board and inspect the exit status and raw KiCad JSON, not just `routing_by_type`. An outer application may enforce a gate; test that entry point separately.
- **2. [Certain] Do not tell a beginner that aioc is clean.** Its report says 14 errors and lists eight `hole_clearance` hits; veml7700 lists a `starved_thermal` among its findings. The `by_type` totals are not an error-only breakdown—adsbee has entries there with zero errors. The supplied data do **not** establish the severity or cause of each aioc hit. **Verify:** refill copies of the original and output with the same KiCad, libraries, rules, severities and exclusions. Match findings by rule, objects/nets, layer and location; retain severity and measured versus required clearance. For each of the eight hits, show the drill and the opposing copper. If attribution is ambiguous, restore the local original copper, refill and rerun. Report **new / worsened / inherited / resolved / unknown**. “No new errors” is a regression result; an inherited unwaived error still belongs on the build report.
- **3. [Likely] The most valuable newcomer feature is a short sign-off page, not a total quality score.** In order: **connected to the intended netlist → passes declared fabrication and electrical requirements → no unresolved critical unknowns → easy to inspect and modify**. Use *blocked*, *needs review*, and *passes the declared checks*. For every blocker give a pin/net, location, measured value, requirement and next action. Never let fewer vias compensate for one failed isolation barrier. **Validate:** give a newcomer aioc and pic without the plots; see whether they can identify which one has a drill issue to investigate, and which electrical properties neither report establishes.

Paths below are relative to `pcbroute/`. “Certain” denotes code or supplied-report evidence; “likely” denotes an engineering priority; “guess” denotes an interpretation to check on the board.

#### Rules to honour by default, in priority order

- **1. [Certain] Preserve intentional copper before trying to improve it.** `router/route.py:write` drops **all** top-level segments, arcs, vias and `generated` items, without checking locks or purpose. `Router.__init__` creates pad-tree and plane-fanout jobs, not a specification to reproduce a ground fence, printed antenna, Kelvin pick-off or tuned launch. A net can remain connected after its important geometry is destroyed. Default to keeping locked/protected copper as obstacles and same-net attachment points; until supported, stop and ask rather than silently replace it. **Test:** a locked RF launch and three stitching vias with no track ends must survive a default reroute, or produce an explicit refusal.
- **2. [Certain] Distinguish rules supplied, rules understood, and rules actually met on final copper.** `constraints/prepare.py:prepare` can infer intent and apply fab floors to a working copy; `"none"` disables those defaults. `router/route.py:main` directly calls `board.load` and does not call `prepare`, `practice.check` or `si_rules.run_checks`. Thus the constraints package’s capabilities are **not** evidence that a particular own-router run used them. `router/board.py:_dru` scans conditions rather than evaluating them; for example, an unconditional `clearance (min …)` with no net or type selectors has no hit and raises no pair clearance in that function. `constraints/writeback.py:write_working_copy` can also drop a whole user rule containing `?.`. **Test:** send a global minimum, a layer/area rule, a pair gap and a skew group through each public entry point. Record the input and effective project hashes, effective rule at a probe location, whether search enforced it, and whether independent final DRC checked it. An unsupported mandatory rule needs a verified final check or a review block, not just a log line.
- **3. [Certain] Treat fab capability as a floor, not a routing target or permission to shrink the user’s geometry.** `router/board.py:_rules` caps ordinary Default track width at 0.25 mm unless a board minimum forces more; it can shrink Default vias. Pic explicitly changes 0.5 mm plain tracks to 0.25 mm; aioc and adsbee report 0.8 mm vias reduced to 0.5 mm. A KiCad interactive default is not necessarily a hard DRC minimum, but changing it is a design decision. Prefer the requested width/via; use a shorter, explicitly permitted escape width only where needed. Check actual track/space, finished drill, annular ring after tolerance, hole-to-copper/hole-to-hole, edge/slot clearance, mask dam, exposed copper, silk over openings and thermal spokes against the **selected process**. Separate build failure from extra cost. `verify/practice.py:check` already distinguishes width/drill/pad/ring failures from small-via cost, but its call to `fab_floors` omits copper thickness. **Test:** compare ordinary and heavy-copper variants, inspect Gerber/drill output against fab DFM, and show the worst margin and location, not just pass counts.
- **4. [Certain] Power width is not current capacity; voltage to ground is not isolation.** Contrary to the shorthand “twice width, at least 0.5 mm,” `router/route.py:Router.__init__` also **caps the fallback at 1 mm**; `_widen` widens only where room remains. `constraints/engine.py:derive` uses `ipc2221.width_mm(..., external=True)` with outer copper for declared current, and evaluates each declared voltage against zero. For example, +24 V and −24 V are **48 V apart**; looking up 24 V twice misses a threshold in `constraints/standards.py:ipc2221b_b2`. **Default:** ask for rail-to-rail worst-case voltage, load/branch current, copper weights, temperature rise and allowed drop when material. Check minimum cross-section, neck length, via barrels and thermal spokes along the actual source–load **and return** paths. Use IPC-2221 as a disclosed estimate or an applicable IPC-2152 method with its assumptions, not a thermal guarantee. For mains/isolation, require an approved clearance **and creepage** specification for working/transient voltage, insulation, environment and construction; do not certify from net names or B2. **Test:** bipolar rails, an inner-layer load path and a wide supply with a single narrow choke must not get a green verdict from the fallback.
- **5. [Likely] Prefer explicit functional keep-outs and placement obligations to generic “good practice” rules.** Protect antenna keep-outs on *all specified layers*, isolation slots, mounting hardware, connector bodies, probe access and any approved thermal-via pattern. `router/grid.py:Grid._raster` already models track/via keep-outs, holes and drawn mask openings; `router/board.py:load` reports pad/footprint prohibitions that routing does not enforce. `router/route.py:Router._fanout` permits a thermal via-in-pad exception from pad size and footprint pad count, not from an assembly process specification. Require opt-in for that exception. For decouplers, crystals and switchers, identify the intended pins before routing; for test points, preserve named access and ask which nets must be probeable, rather than adding a stub to every net. **Test:** an antenna footprint, an ordinary large SMD pad on an eight-pad part, and a probe point underneath an installed connector. Review assembled accessibility and the filled layers, not just track centres.

#### What to measure instead

- **1. [Certain] Rename `reference.covered` to “adjacent unlike-net fill coverage.”** `router/quality.py:score` tests sampled track centres against **any different net’s** adjacent filled polygon. It does not establish the intended reference, its connectivity, a path around a slot, or a return transition at a signal via. `router/route.py:plane_fill` measures area of the largest filled polygon relative to an outline; a large area can still have a slot directly under a clock. Pic’s **0.145 → 0.648** is a coverage change, not evidence of lower EMI. Also, `route.py:main` refills the output but scores the designer’s file as supplied. **Replace for critical nets:** identify the intended reference per layer, map connected filled copper, flag each split crossing, longest unsupported run, and distance to the appropriate return via or reference-transfer capacitor at a transition. For two-layer boards allow an explicit nearby return trace, not only a pour. **Test:** same track over solid ground, floating copper, a split with a long detour, and a tightly adjacent return trace. The solid and split cases should not tie just because the slot is narrower than the sampling interval.
- **2. [Certain] Fix the path-length graph before acting on any decoupling median.** In `router/quality.py:_net_graph`, a segment contributes an end-to-end edge; the “end on another track” loop also finds the segment **itself** at both ends. Edges are symmetrized and COO→CSR **sums** duplicate weights. An isolated 10 mm straight segment between two small endpoint pads, with no fill, can therefore measure about **30 mm**. In the opposite direction, the pour code connects nearby nodes by straight distance without requiring the chord to stay inside a concave polygon. `_decoupling` omits unreachable pairs; aioc compares **11** designer paths with **12** of ours. `decoupling_pairs` chooses the geometrically nearest same-net pin of *any* footprint with ≥8 pads, not necessarily an IC supply pin; the capacitor’s other non-ground net need not even be a supply. **Test first:** 10 mm line, split line, tee, U-shaped pour, disconnected island. Split edges once, retain minimum duplicate weights, and measure paths inside copper. Then report **which IC power pin, which cap, which return pin, both legs, layer changes and missing assignments**. Use loop extent as a proxy, not a made-up inductance. Hand-trace the three adsbee caps before interpreting 56.71 versus 39.46 mm.
- **3. [Certain] Measure pair obligations, not just proximity and total mismatch.** `router/quality.py:_pairs, score` miss the aioc spelling `/USB-DP` with `/USB-DN` (`DP` looks for `DM`; `_DP` looks for `_DN`). Neither aioc report has a pair row. For detected pairs the score samples only P, uses `max(0.3 mm, 2.5 × clearance)`, and does not require parallel direction or a *target* gap. `verify/si_rules.py:check_impedance` even evaluates differential impedance using the **specified** gap, not the measured one. Otter’s **0.01 mm mismatch and 0.514 coupled** are compatible; the former does not redeem the latter. **Test:** an explicit pair with arbitrary names, a perpendicular near-pass, one leg with a detour, and equal-length traces far apart. Report symmetric parallel length within width/gap tolerance, worst contiguous uncoupled run, matched transitions, and source-to-receiver delay/skew on the actual stack. Distinguish allowed pad breakout from an uncontrolled trunk.
- **4. [Certain] Replace average power-width resemblance with bottlenecks and coverage of known loads.** `router/quality.py:score` caps width ratios at one, gives missing designer widths a ratio of one, and length-weights across name-classified power tracks. `router/route.py:main` compares the designer’s length-weighted median width to our **widest** segment in `narrower_than_designer`; `Router.quality` counts necking relative to the ordinary track width, not each net’s requirement. One wide segment can hide a long undersized branch. **Test:** change 1 mm of a narrow supply to full width and verify the branch still fails. With known load, report worst path drop and limiting track/via/spoke; without load, report geometry and “current unknown.” Keep the designer ratio as a diagnostic only.
- **5. [Likely] Add three localized warnings ahead of more global averages.** (a) For a declared fast aggressor and sensitive victim, measure longest close **parallel** run with actual edge gap, layer separation and reference height, including broadside overlap where relevant. `verify/si_rules.py:check_keepaway` measures same-layer proximity with no direction test. (b) For a switcher, identify the pulsed current loop from the schematic; evaluate outgoing **and returning** copper extent and switch-node area near feedback, not total rail length. (c) Distinguish unintentional dangling copper, intentional branches/test points, and unused via barrel. `si_rules.py:check_via_stubs` counts through vias on controlled nets on multilayer boards; it does not inspect which layers are actually connected. **Test:** crossing versus parallel traces; identical switch-path lengths with close versus distant returns; outer-to-outer versus outer-to-inner use of the same through via. Calibrate flags against edge rate and stackup, not a universal maximum stub length.
- **6. [Certain] Keep shape, length and via statistics as editing aids, not independent votes for quality.** `router/quality.py:_copper, score` turn each arc into two chords, count file pieces shorter than twice width, and count sharp corners only at degree-two endpoints. `router/route.py:split_at_tees` deliberately introduces pieces for connectivity. Number-suffixed nets in `quality.py:score` need not form a timing bus; total branched-net copper is not pin-to-pin flight length. Acute centreline angles are not a reliable acid-trap inspection: check the *fabricated copper polygon* for slivers and narrow notches. **Test:** split a straight into ten records without changing copper; a physical-quality verdict must not change. Report unnecessary direction/width reversals and unforced jogs outside pad escapes, not three penalties for the same staircase. Verify the separate slack formula against pad extents and a known topology before calling it a lower-bound ratio: several reported medians are below one, and `verify.geometry.geometry` is called but not supplied here.

#### What a designer would circle on the pictures

These are inspection targets, not diagnoses from colour alone. The plots omit pad outlines, net labels, fills and inner-layer routes.

- **aioc — [Likely]** In ours, follow the blue diagonals from upper left toward the middle: the little jogs accumulate just where several routes converge. The designer’s corresponding fanouts are easier to follow as lanes. The objection is **where** the congestion and width changes occur, not just 70.3% short pieces. **Check:** overlay real pads, net names, clearance contours and the USB pair; distinguish a forced pin escape from a jog in open space.
- **otter — [Guess]** The little folded blue excursions at the lower-left end of the long parallel run look like tuning concentrated in one spot. I would ask why there is a tight fold there while only about half the scored pair is alongside its partner. **Check:** highlight USB_P/N, both references and vias; compare before/after `router/route.py:Router._bump`. If the folds are on unrelated nets, withdraw the pair diagnosis.
- **veml7700 — [Likely]** The designer leaves most visible routing on red; our broad blue diagonals cross the central region while a red run on the left changes width markedly. I would ask **what happened to the opposite-side return copper and the omitted vias**, not praise 32 → 12 vias. **Check:** classify removed vias as signal transitions, fanouts or ground stitching; inspect the filled ground path and locate the reported starved thermal. A broad intact return would refute the return-path concern.
- **adsbee — [Likely]** Our right-hand cluster puts long near-parallel vertical runs, short layer excursions and width steps through one narrow corridor. The designer separates more of those runs around the perimeter. The shorter total says nothing about which neighbours the comparator signals acquired. **Check:** highlight `/COMP_SIG`, `/COMP_REF`, their sources and the digital lines; measure shared run and return geometry. Do not infer crosstalk merely from a red/blue crossing.
- **pic — [Guess]** The designer’s predominantly blue routing and relatively few red bridges suggest a deliberate side preference. Ours distributes long red trunks across the board, with much thinner signals. A human may care about solder-side access, simple manufacture or easy modification more than saving five vias. **Check:** ask for the intended assembly/process, display copper length per side and through-pad layer changes, and reroute with the original 0.5 mm preference. If neither side nor width was intentional, do not penalize the side choice.

#### An honest regression gate

- **1. [Likely] Freeze the problem before comparing solvers.** Router A/B needs identical footprint positions/orientations, locks, netlist, zones, stackup, effective project/DRU, fab profile and KiCad refill. Score designer, baseline router and candidate on **equally refilled copies**. Use a separate end-to-end placement-plus-routing experiment. Preserve failed and timed-out boards in the denominator. **Verify:** archive canonical inputs, command lines, versions, budgets and final copper. `router/route.py:write` generates new UUIDs, so compare normalized geometry, not raw file hashes for route equality.
- **2. [Likely] Gate in tiers, not by weighted sum.** First: zero missing connections, zero new/worsened unwaived critical findings, retained protected items, all explicit hard requirements checked and met. Second: per-critical-net margins and worst cases, with `expected / measured / missing` counts. Only then compare editability, excess length and unnecessary vias. Show paired wins/ties/losses and the worst regression in each board class; keep alternatives if one trades a meaningful gain for a meaningful loss. **Test against gaming:** deleting a stitch, skipping an unrecognized pair, splitting a segment, adding a floating pour or measuring fewer capacitors must never improve the release verdict.
- **3. [Likely] Hold out project families, not random board files or individual nets.** Keep revisions/clones together; stratify by two/four layers, density, switching power, analog and controlled interfaces. Reserve an untouched release set. Pin the device and repeat runs near the time limit: `router/route.py:Router._run` checks wall time before quality passes, so equal iteration settings do not guarantee equal cleanup. Record passes completed; use both fixed-work comparisons and the real user budget. **Verify:** compare paired board-level deltas with repeat-to-repeat spread and family-level confidence intervals; predeclare tolerances before opening the holdout. These five boards are useful cases, not a population estimate.
- **4. [Likely] Maintain independent truth for the claims that matter.** Keep the small analytic fixtures above and a small, annotated set of real pin pairs, return crossings, thermal spokes and intentional stitches. Have reviewers blind-rank randomized A/B crops **with** fills, pads, schematic role and stackup; require a location and reason. For high-consequence proxies, compare a few predictions with fab DFM, load/drop/temperature measurements, or impedance/crosstalk measurements on appropriate hardware. **Evidence to keep a metric:** it finds known defects and predicts independent review or measurement better than length alone.

#### Build order

- **1. [Certain] Fix sign-off and two correctness defects before adding quality costs.** First ship the DRC delta, rule-coverage manifest, protected-copper check and graph tests. Also fix or disprove a stale-footprint problem: `router/route.py:Router._widen` changes `j["wide"]` without changing `j["path"]`; `_job_foot` and `_prefetch_foot` accept cached footprints by path identity alone. `_refresh` can therefore reinstall a pre-widening footprint. The cache mismatch is evident; whether it caused a reported violation is not. **Acceptance:** cached and freshly rebuilt occupancy agree after every widening pass, including two adjacent wide nets; final filled DRC agrees.
- **2. [Likely] Build a conservative local cleanup, not another collinear merger.** `router/route.py:Router.items` already merges equal-direction/equal-width steps; `_straighten`, `_improve`, `_unvia`, `merge_vias` and `split_at_tees` already exist. Target what remains: replace zigzags with a legal straight or two 45° runs, extend stable-width runs through open space, and choose a clean pad exit. Preserve branches, functional widths, stitches, pair geometry and pad attachments. **Acceptance:** fewer visible jogs on held-out boards after normalizing file segmentation, with unchanged connectivity, no worse hard margins and clean refill/DRC. Do not remove a via just because there is a long way around it.
- **3. [Likely] Route declared critical paths at their required geometry, then add a real pair mode.** Reserve width/return corridors for the few power paths and fast interfaces that need them. For a pair, search a shared corridor with room for **both** conductors and gap through bends, coordinated fanout and paired transitions; verify actual copper after emission. Tune residual delay only to the interface budget. `router/route.py:Router._follow` instead discounts cells near an already-routed partner, and `_tune_pairs` defaults to 0.1 mm regardless of interface. **Acceptance:** otter improves its longest uncontrolled run and target-gap compliance without losing completion; aioc’s pair is explicitly recognized or explicitly declined.
- **4. [Likely] Add a rule-based critic with a local repair proposal; defer learned scoring and generic bus matching.** Start with “this clock crosses this slot; here is a legal alternative” or “this supply neck is below its declared minimum.” `router/grid.py:Grid.__init__` already sets plane and outer-pour layer costs; another global layer penalty is not a substitute for a local return-path check. Offer length matching only for named endpoint groups with a budget and topology. **Acceptance:** a blinded reviewer prefers the repairs on held-out cases, and the verifier can explain every accepted change. Consider a learned critic later for ranking already-legal alternatives, never for waiving a rule.

**Release recommendation [likely]:** make M11’s exit test **“no false green on the annotated fixtures and no new critical failures on the held-out boards.”** That gives a beginner something much more useful than “100% routed”: a reliable distinction between a board they can send for fabrication under declared assumptions and one that still needs a designer’s decision.
## Review (verbatim): gemini-4-neon

### M11 External Review: Routing Quality, Rules, and Measurement

> **Notation**: Every substantive claim is tagged **[certain]**, **[likely]**, or **[guess]** with concrete verification/refutation evidence. Where the brief and the source code disagree, the code is treated as ground truth and flagged explicitly.

---

#### 0. Brief vs. Code Discrepancies (Fix These First)

1. **The brief says rules come from "netclass/DRU rules plus defaults (power twice the signal width, at least 0.5 mm)" — in reality, `board.py` silently overrides several project rules downward and ignores half of what `constraints/writeback.py` emits.** **[certain]**
   - `pcbroute/router/board.py:_rules()` clamps `Default` track width to `0.25 mm` (`min(default.get("track_width") or 0.25, 0.25)`), throwing away `pic`'s explicit `0.5 mm` default (30 nets ended up half as wide as the designer's).
   - `pcbroute/router/board.py:_rules()` shrinks `Default` vias larger than `0.6 mm` down to `0.5 mm / 0.3 mm` (`0.10 mm` annular ring) whenever `min_via_annular_width <= 0.1` (`aioc`, `otter`, `adsbee` all show this in `skipped_rules`).
   - `pcbroute/router/board.py:load()` ignores `diff_pair_width`, `diff_pair_gap`, per-netclass `via_diameter`/`via_drill`, and any netclass track width *narrower* than `r.track` (e.g., 50 Ω impedance widths on 4-layer boards).
   - `pcbroute/router/board.py:_dru()` ignores `skew` constraints and mis-parses `||` in `clearance` rules — including the `keepaway` rules that `pcbroute/constraints/writeback.py:dru_rules()` itself generates (`(A.NetName == a && B.NetName == b) || ...`), turning pairwise keep-aways into board-wide clearances on one net and emitting a `skipped` warning.
   - *Evidence*: Run `pcbroute/constraints/prepare.py:prepare()` on any board with a `keepaway`, `length_group`, or `diff_pair`, then call `pcbroute/router/board.py:load()` on `work/<board>.kicad_pcb` and inspect `board.rules.skipped` and `board.rules.net_clr`.

2. **The brief's `routing_errors: 0` gate is structurally blind to routing-induced zone, thermal, and island errors — and cannot distinguish pre-existing footprint errors from ours.** **[certain]**
   - `pcbroute/router/route.py:main()` classifies a DRC error as ours only if `any(i.get("description", "").startswith(("Track", "Via")) for i in v.get("items", []))`.
   - **`starved_thermal`** (`aioc`: 3, `veml7700`: 1) is caused when our tracks/vias sever a pour's spokes to a pad, but KiCad reports the involved items as the **Pad** and the **Zone** — neither starts with `"Track"` or `"Via"`, so `routing_errors` always reports `0`.
   - **`isolated_copper`** (`aioc`: 6) is caused when our tracks slice a pour into islands or when `route.py:write()` deletes the designer's stitching vias; KiCad reports `"Zone"` items, so `routing_errors` ignores it.
   - **`hole_clearance: 8` and `solder_mask_bridge: 2` on `aioc`**: Because `route.py:main()` never runs DRC on the *input* board to diff against, you have no proof those 8 `hole_clearance` hits are pre-existing footprint defects rather than zone-to-hole or via-to-hole violations (especially if KiCad 9/10 formats via descriptions differently or a refilled zone violates a hole clearance).
   - *Evidence*: Run `drc_kicad.run_drc()` on the untouched input `aioc.kicad_pcb` and `veml7700.kicad_pcb`, then print the full `items` list for every `hole_clearance`, `starved_thermal`, `solder_mask_bridge`, and `isolated_copper` entry in both input and routed DRC JSONs.

3. **`verify/si_rules.py` is broken on 4+ layer boards and mismatches KiCad layer numbering.** **[certain]**
   - `pcbroute/verify/si_rules.py:check_impedance()`, `check_reference()`, and `check_via_stubs()` hardcode outer layers as `(0, 2)` and adjacency as `{0: "B.Cu", 2: "F.Cu"}`. On any 4-layer board, `check_reference()` checks outer-to-outer instead of outer-to-inner plane, and `check_via_stubs()` marks every F.Cu-to-B.Cu through-via as having a stub (`n == 0` required), even though full-board F.Cu-to-B.Cu vias have *zero* stub.
   - *Evidence*: Run `si_rules.run_checks()` on `otter` (4-layer) with `USB_P`/`USB_N` marked impedance-controlled.

---

#### 1. Visual Audit of the Five Boards (What a Human Designer Rejects That Metrics Miss)

Ranked by severity to an actual working board:

1. **Sausage-link / bottlenecked power traces on every single board (`aioc`, `otter`, `veml7700`, `adsbee`, `pic`).** **[certain]**
   - In all five pictures, wide red/blue power tracks randomly pinch down to thin 0.25 mm necks wherever they pass near pads or other tracks, then bulge back out in open space (most glaring: top-left horizontal red trace on `adsbee`, diagonal red/blue runs on `aioc`, bottom-right and center of `pic`, and short stubby blobs on `otter`).
   - *Code cause*: `route.py:_costs()` routes wide nets at normal width (`self.extra[k]` only checks static obstacle clearance `full`, ignoring other nets' tracks), then `route.py:_widen()` widens cell-by-cell afterward wherever room happens to remain.
   - *Why metrics miss it*: `quality.py:score()` computes a *length-weighted mean* (`power_width_ratio = 0.89–0.97`), and `route.py:main()` compares the designer's median width to our **maximum** width (`max(ours.get(...))`), hiding 100% of bottleneck pinches.
   - *Evidence*: Compute the *minimum* segment width along the main current path of each power net on all 5 boards; expect multiple 0.127–0.25 mm bottlenecks on nets claiming `power_width_ratio > 0.89`.

2. **All stitching vias and thermal via arrays were deleted and never replaced (`aioc`, `otter`, `veml7700`).** **[certain]**
   - Compare the black dots in `otter` (designer's 4×4 USB-C/shield via grid on far left, 2×4 and 1×4 thermal/ground arrays on right), `veml7700` (perimeter GND stitching ring), and `aioc` (QFN thermal/ground vias and board-wide GND stitching). Our `route.py:write()` strips all `via` objects (`head not in ("segment", "arc", "via", "generated")`).
   - *Why metrics miss it*: Fewer vias makes `via_ratio` look "better" (`0.38` on `veml7700`, `0.55` on `aioc`), and deleting thermal/stitching vias removes antipads from inner planes, artificially *boosting* `plane_fill` on `otter` (`0.854` vs designer's `0.769`)!
   - *Evidence*: Count standalone GND/thermal vias (vias not at a track layer-change) in the 5 input boards vs. routed boards; expect 0 in ours.

3. **A real USB differential pair was completely missed on `aioc`, and the tuned pair on `otter` has an ugly 90° sawtooth trombone.** **[certain]**
   - On `aioc`, the designer routed `/USB-DP` and `/USB-DN` as a clean matched blue parallel pair down the top-center. Because `quality.py:PAIRS` checks `_DP`/`_DN` (underscore) and `DP`/`DM`, it fails to match `-DP`/`-DN` (hyphen). Neither `route.py` nor `quality.py` saw the pair (`score` has no `pairs` key at all!), so `pcbroute` split `/USB-DP` and `/USB-DN` onto thin unrelated tracks.
   - On `otter` (bottom-left near USB-C), `route.py:_bump_at()` grafted a perpendicular rectangular sawtooth (`along = 4` cells, ~0.25 mm pitch) onto a 45° diagonal blue track, creating four tight 90° corners and severe self-coupling just to drive `mismatch_mm` to `0.01 mm` while leaving half the pair uncoupled (`coupled: 0.514`).
   - *Evidence*: Inspect `aioc` nets with `quality._pairs(b.nets)` (returns `[]`), and zoom into the bottom-left blue track of `otter` in KiCad.

4. **2-layer ground planes sliced diagonally by power/signal tracks (`veml7700`, `adsbee`).** **[certain]**
   - On `veml7700` and `adsbee`, the designers kept almost all routing on F.Cu so B.Cu remains an unbroken ground reference (`reference.covered`: `0.789` and `0.921`). `pcbroute` slashes thick diagonal blue tracks across B.Cu (`0.600` and `0.752`), breaking return paths.
   - On `adsbee` (an RF/ADS-B receiver), `pcbroute` also cuts a horizontal red track straight across the open center between the two pin headers where the designer deliberately routed around the perimeter.
   - *Code cause*: `grid.py:Grid.__init__()` only applies `OUTER_POUR_COST = 1.5` when *exactly one* outer layer has a ≥40% GND pour (`len(poured) == 1`); if a 2-layer board pours GND on *both* sides, neither layer is protected. Even when applied, `1.5×` is far too weak against `VIA_COST` and diagonal shortcuts.
   - *Evidence*: Check `len(poured)` and `g.layer_cost` on `veml7700` and `adsbee`.

5. **Obstacle-hugging tracks, chaotic diagonal crossings, and fragile THT trace widths (`pic`, `aioc`, `otter`).** **[certain]**
   - Across all boards, shortest-path routing glues tracks right against pad rows and neighboring tracks at minimum clearance even with millimeters of empty board beside them (e.g., right-hand vertical red bus on `pic`). That maximizes crosstalk, reduces etch/solder-mask yield, and screams "autorouter."
   - On `pic`, the designer routed a THT board primarily on B.Cu at robust `0.5 mm` widths. `pcbroute` flipped it to F.Cu (making hand-soldering THT pads harder under components) and shrank signal traces to `0.25 mm`.
   - *Evidence*: Measure the 10th-percentile edge-to-edge clearance of our tracks to adjacent tracks/pads vs. the designer's on `pic` and `aioc`.

---

#### 2. Q1: What Should "Good Routing" Mean for a 2–4 Layer Board — and Which Metrics Are Wrong, Redundant, or Missing?

For a newcomer building a 2–4 layer board, **"good routing" means: (1) fab-safe with margin, (2) electrically works on first spin (power doesn't sag/burn, decoupling works, return paths aren't torn, critical pairs/clocks work), and (3) clean enough to debug/rework.**

##### Metrics that are wrong or actively misleading (fix first)

1. **`power_width_ratio` (`quality.py:score`) and `narrower_than_designer` (`route.py:main`) — WRONG.** **[certain]**
   - Length-weighted average and per-net `max` width completely hide bottleneck pinches. Current capacity and IR drop are governed by the **minimum cross-section** (excluding short <1 mm pad escapes) and total path resistance ($\int ds / w$).
   - Also misses unnamed high-current nets (`Net-(Q1-Pad3)` on `otter`, `Net-(U1-VDD)` on `veml7700`).
   - *Replace with*: Per power-net **effective bottleneck width** (e.g., 5th-percentile width outside a 1 mm radius of pads) and **path resistance** $R_\square = \sum L_i / w_i$ (or worst-case IR drop / IPC-2152 ampacity at 10 °C rise).
   - *Evidence*: Compare `power_width_ratio` vs. 5th-percentile width on `aioc`, `otter`, `pic`.

2. **`reference.covered` (`quality.py:score`) — WRONG for SI/EMI.** **[certain]**
   - Counts *any* other net's pour (`nets[sk[q]] != net`), treats inner-core adjacency (`In1`↔`In2`) the same as thin prepreg, ignores split-plane crossings, and doesn't verify the pour is actually a low-impedance GND/return net or stitched at layer transitions.
   - *Replace with*:
     - Only count pours on **GND** (or DC-decoupled power) on the **closest** dielectric layer (from stackup, or `B.Cu`/`In1`/`In2` in standard 2/4-layer stacks).
     - Count **split crossings**: number of transitions where a track leaves a pour polygon or jumps between two different-net pours/islands.
     - Measure **return-via distance** for every signal via that changes reference plane (e.g., F.Cu→B.Cu on a 4-layer board).
   - *Evidence*: On `pic`, check whether the B.Cu pour that gave us `0.648` is actually fragmented or un-stitched; on `otter`, check how many F.Cu↔B.Cu vias lack a nearby GND/VBUS stitching via within 2–3 mm.

3. **`decoupling_mm` (`quality.py:_decoupling`, `decoupling_pairs`) — WRONG.** **[certain]**
   - Only measures the **supply pad** path, ignoring the **GND return path** and giving vias `0 mm` cost (a single via adds ~0.8–1.2 nH, equivalent to ~1–1.5 mm of trace!).
   - Treats any 8+ pad footprint (including pin headers!) as an IC (`len(qs) >= 8`), unlike `verify/practice.py` which filters `NOT_A_CHIP`, and uses a huge `reach=15.0 mm` — producing nonsensical 56 mm "decoupling" distances on `adsbee`.
   - Connects nodes inside a pour by Euclidean distance (`D[r, c]`), ignoring slots cut through the pour.
   - *Replace with*: **Full decoupling loop length** = supply copper path + GND return copper path (through actual pour geometry, e.g., rasterized grid) + `1.5 mm` equivalent per via in the loop, restricted to real ICs (`NOT_A_CHIP` excluded, `reach <= 8 mm`), plus a check that topology routes **rail → cap → IC pin** rather than teeing off past the IC.
   - *Evidence*: Inspect which 3 "ICs" and caps `quality.decoupling_pairs()` picked on `adsbee` and `pic`.

4. **`pairs` (`quality.py:_pairs`, `score`) — INCOMPLETE & GAMEABLE.** **[certain]**
   - Misses `-DP`/`-DN` (`aioc`) and other common conventions (`D+`/`D-`, `TXP`/`TXN`, `CLK_P`/`CLK_N`, `P`/`N` suffixes on known buses).
   - Checks only `P→N` (asymmetric), uses `cut = max(0.3, 2.5 * clearance)` instead of the pair's actual gap, ignores via symmetry (one leg via-hopping without the other), and ignores 90°/tight self-coupled meander artifacts.
   - *Evidence*: Run `_pairs()` across the 130-board corpus and grep for `DP`, `DN`, `DM`, `USB`, `HDMI`, `ETH`, `CAN` nets missed by `_pairs()`.

5. **`bus_skew_mm` (`quality.py:score`) — NOISY / REDUNDANT.** **[likely]**
   - `r"^(.*?\D)(\d+)$"` with ≥4 members matches `LED1..8`, `GPIO0..7`, `BTN1..4`, `TP1..4` where skew is meaningless. Only score skew on declared `length_groups` or genuinely timing-related bus names (`D0..D7`, `DQ*`, `SD*`, `RGMII*`, `LCD*`).
   - *Evidence*: Print the matched `groups` keys across the 130-board corpus.

6. **`shape.sharp_per_100mm` (`quality.py:score`) vs. `geometry.py` — REDUNDANT & INCONSISTENT.** **[certain]**
   - `quality.py` only checks degree-2 vertices (`len(v) == 2`), missing acute Y/T-joins that `geometry.py` catches. Keep one canonical geometry check (include degree ≥ 2 vertices AND pad-entry acute angles).

##### Missing metrics that DRC + current scorer cannot see (ranked by value)

1. **DRC delta vs. input board + full error coverage (including `starved_thermal`, `isolated_copper`, `solder_mask_bridge`, `silk_over_copper`).** **[certain]**
   - *Evidence*: Immediately catches the 3 `starved_thermal` + 6 `isolated_copper` on `aioc` and 1 `starved_thermal` on `veml7700`.
2. **Clearance margin / hugging index** (share of track length within `1.2×` minimum clearance of another net when open space exists nearby, plus **parallel crosstalk exposure**: cumulative length of adjacent signal nets running within `< 3W` on the same layer or overlapping on adjacent layers). **[certain]**
   - *Evidence*: Measure parallel-run length at `< 2×` clearance on `aioc` and `pic` (designer vs. ours).
3. **Thermal & stitching via coverage** (count of thermal vias under exposed QFN/power pads; maximum distance from any signal layer-transition via to the nearest GND via; pour island count and max un-stitched pour span on 2-layer boards). **[certain]**
   - *Evidence*: Check `otter` and `aioc` exposed pads and 2-layer GND pours.
4. **Acid traps & acute pad entries** (angle < 90° at track-to-track, track-to-T-junction, and track-to-pad corners) + **antenna stubs** (dangling track ends or T-stubs > 1 mm on high-speed nets). **[likely]**
   - *Evidence*: Scan `otter` and `aioc` tracks for pad-entry angles < 80° and Steiner T-junctions on fast nets (`SWCLK`, `USB`, `CLK`).
5. **Annular ring & fab-margin score** (minimum annular ring on all vias, minimum copper-to-edge clearance, minimum drill-to-copper clearance, and whether any feature triggers fab upcharges via `standards.via_costs_extra()`). **[certain]**
   - *Evidence*: Check `via_d`, `via_drill` on `aioc`/`otter`/`adsbee` against PCBWay's 0.15 mm ring floor.
6. **90° corners & meander quality** (count of 90° bends — currently `sharp` only checks `< 90°` via `dot > 1e-6` — and trombone leg spacing `< 3W`). **[certain]**
   - *Evidence*: Run a `dot >= -1e-6` check on `otter`; it will immediately flag the bottom-left trombone.

---

#### 3. Q2: Default Rules a Beginner-Safe Tool Must Honour (Ranked by Risk of Hardware Failure)

1. **Never silently shrink the user's explicit track widths or vias below conservative fab-safe floors.** **[certain]**
   - *Current gap*: `board.py:_rules()` caps `Default` track width at `0.25 mm` and shrinks `Default` vias to `0.5/0.3 mm` (`0.10 mm` ring).
   - *Beginner default*: Honour the user's `Default` width (only neck down locally at fine-pitch pads via `r.neck`), and default vias to **0.6 mm pad / 0.3 mm drill** (`0.15 mm` annular ring — safe and zero-upcharge at JLCPCB, PCBWay, OSH Park, Eurocircuits) unless dense BGA/QFN escape forces `0.5/0.25` or `0.45/0.2`. Tent vias by default on outer layers (prevents solder bridges and `silk_over_copper`).
   - *Evidence*: Check `skipped_rules` in the 5 reports: 4 of 5 triggered silent track or via shrinking.

2. **Voltage-based clearance with a hard safety warning/refusal above 60 V DC / 30 V AC (SELV limit).** **[certain]**
   - *Current gap*: `constraints/infer.py:VOLTS` (`^([+-]?)(\d+)V(\d*)$`) misses `48V_IN`, `VBUS_20V`, `HV_BUS`, `AC_L`, `MAINS_N`. Worse, `standards.py:ipc2221b_b2()` applies IPC-2221B (a functional spacing table, NOT a safety isolation standard like IEC 62368-1) to >60 V / mains voltages.
   - *Beginner default*: Expand voltage regex to match tokens like `24V`, `48V`, `120V`, `230V`, `HV`, `AC_L/N`, `MAINS`. Enforce IPC-2221B B2 up to 60 V; above 60 V, **require explicit user clearance confirmation** and emit a loud warning that IPC-2221B is not mains-safe (needs creepage/clearance per IEC 62368-1 + cutout slots).
   - *Evidence*: Run `infer.infer()` on corpus boards containing 24 V/48 V/mains rails and check how many get `voltage_v`.

3. **Current-based trace AND via sizing (with bottleneck enforcement), not just `2×` heuristic.** **[certain]**
   - *Current gap*: `route.py` uses a fixed `min(max(2*track, 0.5), 1.0)` for regex-matched power nets, lets them pinch down to `0.25 mm`, uses a **single 0.3 mm via** (~1.2 A max at ΔT=10 °C) regardless of current, and misses power nets behind passives/FETs (`Net-(Q1-Pad3)`, `Net-(L1-Pad2)`, `Net-(U1-VDD)`).
   - *Beginner default*: Propagate power-net classification across 2-pin series passives (fuses, ferrite beads, inductors, low-ohm shunts, power FETs) so unnamed downstream power nets aren't routed at 0.25 mm; enforce minimum width *during* routing (reserve wide footprint in PathFinder, only allowing neck-down within ~1–2 mm of fine-pitch pads); place **parallel vias** when a power net changes layers (2 vias minimum for ≥1 A, scaled by `current_a / 1.0 A`, or IPC-2152 via table).
   - *Evidence*: Inspect `narrower_than_designer` on `otter` (`Q1`, `Q2`) and `veml7700` (`U1-VDD`, `JP1`, `JP2`).

4. **Preserve thermal/stitching vias, and auto-stitch 2-layer GND pours + reference-plane transitions.** **[certain]**
   - *Current gap*: `route.py:write()` deletes all existing vias; the router creates zero stitching or thermal vias.
   - *Beginner default*: Preserve vias inside exposed thermal pads (or auto-grid them on QFN/DFN thermal pads) and add a post-route GND stitching pass (stitching vias near high-speed layer transitions + grid/perimeter stitching on 2-layer dual-pour boards to eliminate isolated islands and large ground loops).
   - *Evidence*: Compare `isolated_copper` and via layouts on `aioc`, `otter`, `veml7700`.

5. **Enforce decoupling-cap routing order and short-loop power/switching topology.** **[likely]**
   - *Current gap*: `Router.__init__` builds an unconstrained Euclidean MST, and `_improve()` freely adds arbitrary Steiner taps. On switching regulators (buck/boost) and IC decoupling caps, this can route rail→IC→cap instead of rail→cap→IC, or create large switching loops (`SW`, `BOOT`, input cap).
   - *Beginner default*: Use `verify/practice.py`'s already-implemented functional classifier (`function.derive`) to lock decoupling cap→IC pin edges (and buck input-cap/inductor/SW edges) as mandatory short direct connections routed *first* before general signals, excluded from `_improve()` rerouting.
   - *Evidence*: Check on `aioc` and `otter` whether decoupling caps are tapped in series (`rail → cap → IC`) or bypassed as a stub (`rail → IC → cap`).

6. **Wire `constraints/prepare.py` cleanly into `router/board.py` (keep-outs, diff pairs, impedance, fab floors).** **[certain]**
   - *Current gap*: Standalone `route.py` skips `fab_floors()` entirely; even with `prepare.py`, `board.py` drops `diff_pair_width/gap`, `skew`, and mangles `keepaway`.
   - *Beginner default*: Always apply the selected fab profile's floors (`jlcpcb` conservative 1 oz / 2 oz by default, with `min_via_annular_width >= 0.125 mm` and `min_copper_edge_clearance >= 0.3 mm`), honour `diff_pair_width/gap` and `keepaway` natively in `Router`, and enforce antenna/RF keep-outs and courtyard/mounting-hole clearances (especially NPTH mounting holes: ≥0.5 mm clearance for screw heads!).
   - *Evidence*: Audit `board.py` vs. `writeback.py` and `standards.py`.

7. **Test points, silkscreen/mask hygiene, and via-in-pad protection.** **[likely]**
   - *Current gap*: `route.py:_fanout()` correctly avoids via-in-pad on SMD pads (except `thermal`), **Wait — does regular routing avoid via-in-pad on SMD pads?!** Check `grid.py:_raster()`! On a pad's own net `k`, `ov` is claimed for `k` (`_claim(owner[l], sl, d < R, k)`), so `ok_v = (ov == FREE) | (ov == k)` **ALLOWS through-vias directly inside ANY SMD pad of the same net during normal routing!** Only `_fanout()` blocks `inpad`!
   - *Beginner default*: Block via-in-pad on all non-thermal SMD pads globally in `grid.py` (solder wicks down open vias in SMD pads, causing tombstoning and cold joints at assembly!). Also warn/avoid placing untented vias under silkscreen or inside test-point pads.
   - *Evidence*: **Verify immediately!** Check if any of our vias in `aioc`, `otter`, `veml7700`, `adsbee`, `pic` landed inside a non-thermal SMD pad. (`otter` bottom image shows several black dots sitting squarely inside red/blue pad blobs — this is likely a **certain** live bug!).

---

#### 4. Q3: How to Measure Quality Without a Golden Answer & Keep the Regression Gate Honest

A human designer's board is one feasible point (often with quirks, e.g., `otter` designer's 2.15 mm USB mismatch or `pic` designer's B.Cu-only THT layout), not a global optimum. Optimising directly against a single scalar score or against "beat the designer on metric X" will immediately trigger Goodhart's Law (as already happened with `otter`'s sawtooth trombone gaming `mismatch_mm` to `0.01`, and `pic`'s layer flip gaming `reference.covered` to `0.648`).

##### Concrete measurement & gating architecture (ranked)

1. **Replace "beat the designer" with a 3-tier pass/warn/fail Scorecard + Pareto Vector (no single weighted sum).** **[certain]**
   - **Tier 0 — Hard Legality & Safety Gate (MUST be 0 regressions vs. input board)**:
     - `unrouted == 0`.
     - **DRC delta = 0** (zero *new* KiCad DRC errors of *any* type compared to the input board — including `starved_thermal`, `isolated_copper`, `hole_clearance`, `solder_mask_bridge`, `shorting_items`, `clearance`).
     - Zero fab-floor violations (`practice.py:must == 0`) and zero non-thermal via-in-pad hits.
     - Zero power-net bottleneck pinches below `min(target_width, pad_escape_width)` outside pad escape radius.
   - **Tier 1 — Electrical / SI Health (thresholded by physics, NOT designer ratio)**:
     - Decoupling full-loop length ≤ 10 mm (warn > 6 mm), cap-before-IC topology.
     - Diff pairs: symmetric coupling ≥ 80% within `1.5×` target gap, mismatch ≤ 0.25 mm (USB/high-speed), zero asymmetric via hops, zero 90° meanders.
     - Reference plane integrity: ≥ 90% of signal length over unbroken GND/return pour on 4-layer boards (and on 2-layer boards where designer achieved ≥ 80%), zero split-plane crossings on clocks/pairs, ≥ 1 stitching via within 3 mm of reference-changing vias.
     - Parallel crosstalk exposure at `< 2×` clearance below cap.
   - **Tier 2 — Manufacturability & Cleanliness (tracked as Pareto metrics, gated against regression)**:
     - Total wirelength, signal via count (excluding stitching/thermal vias), segments per 10 mm, short-segment share (`< 2W`), 90° and acute corner count (including pad entries and T-joins), hugging index (% of length at `< 1.2×` min clearance).
   - *Why no single weighted score*: A single scalar lets a router trade away a broken ground plane for 5% shorter wirelength. Require **zero Tier-0 failures**, **no Tier-1 threshold crossings**, and **Pareto non-regression on Tier-2** (or explicit sign-off when trading one Tier-2 metric for another).
   - *Evidence*: Re-score the 5 boards with Tier-0/1/2 rules; `aioc` (missed USB pair, `starved_thermal`, `isolated_copper`), `otter` (90° trombone, deleted thermal vias, bottleneck power), `veml7700` (B.Cu slashed, `starved_thermal`), and `pic` (shrunk tracks, bottleneck power) will all properly flag issues that currently look "green."

2. **Freeze a stratified 3-split benchmark corpus (Dev / Held-out Validation / Human-Audit Set).** **[certain]**
   - Split your 130+ boards by topology (2-layer THT, 2-layer SMD + GND pour, 4-layer MCU + USB/diff pairs, switching power / high-current, mixed-signal/RF):
     - **Dev (~60 boards)**: used for day-to-day tuning and debugging.
     - **Held-out Gate (~50 boards)**: NEVER inspected during feature tuning; run only before merging a milestone to detect overfitting to dev heuristics (like regexes or magic constants).
     - **Human-Audit Golden Panel (10–15 diverse boards)**: render F.Cu/B.Cu/Inner PNGs side-by-side (`old` vs. `new`, NOT just vs. designer!) on every quality milestone and do a 10-minute blind visual review ("which one would I fabricate?").
   - *Evidence*: Track whether improvements on Dev transfer to Held-out with equal magnitude; divergence proves metric gaming.

3. **Paired A/B testing on identical placements with deterministic seeds and effect-size gates.** **[certain]**
   - Run baseline (`main`) and candidate (`branch`) on the **exact same board file** (fixed placement, fixed pitch, fixed budget).
   - Report **paired per-board deltas** (median, p90, and worst-5 regressions), NOT just corpus averages — averages hide catastrophic failures on 2–3 boards (like a switching regulator or USB pair).
   - Verify **determinism**: GPU `index_add_` / atomic operations can introduce non-determinism across runs (and across CPU vs. CUDA). Measure run-to-run variance on 5 boards × 3 seeds so your regression threshold sits cleanly above noise.
   - *Evidence*: Run `route.py` 3 times on `aioc` and `otter` on CUDA and CPU and diff the resulting segment counts, lengths, and scores.

4. **Use the designer's board as a *sanity bound / anomaly detector*, not a target.** **[likely]**
   - Flag any board where ours is dramatically worse than the designer on an objective physical quantity (e.g., `reference.covered` drops > 0.10, `via_count` > 1.5× designer's *signal* vias, `length` > 1.15× designer, or `bottleneck_width` < 0.7× designer). When ours looks suspiciously *better* (like `pic` `reference.covered` 0.648 vs. 0.145, or `otter` `plane_fill` 0.854 vs. 0.769), treat it as a **red flag to inspect**, not a victory!
   - *Evidence*: Both of those "victories" in the 5 reports turned out to be metric artifacts upon visual inspection.

---

#### 5. Q4: Cheapest Ways to Raise Quality, Ranked by ROI for Single-User Use

Ranked by **(quality jump for a real board) ÷ (engineering effort)**:

##### Rank 1 (Huge ROI, ~2–4 days): Fix Power Routing, Via Rules & Via-in-Pad in the Core Router
- **Route wide nets wide during negotiation** instead of routing thin and widening afterward (`route.py:_costs`, `_job_foot`, `_widen`): give power nets their true wide footprint during PathFinder, falling back to normal/neck width *only* within ~1.5 mm of fine-pitch pads (or at a steep `5×`–`10×` penalty rather than `1.5×`). This eliminates the sausage-link power traces across all 5 boards in one shot. **[certain]**
- **Stop shrinking Default tracks & vias** (`board.py:_rules`): keep Default track width (let `r.neck` handle fine-pitch escapes), default via to `0.6/0.3 mm`, and **block via-in-pad on non-thermal SMD pads** in `grid.py:_raster()`. **[certain]**
- **Preserve thermal/stitching vias** (or tag vias inside thermal pads / unconnected to tracks as kept in `route.py:write()`), and add a simple post-route **GND stitching via generator** (place stitching vias on a coarse grid / near layer-transition vias where `owner_v` is FREE/GND and both layers have GND pour). **[certain]**
- *Evidence*: Re-run the 5 boards and check minimum power-net width, `isolated_copper`, `starved_thermal`, and visual cleanliness.

##### Rank 2 (Huge ROI, ~2–3 days): Cost Shaping (Clearance Push / Hugging Penalty + Layer Discipline)
- **Soft clearance-halo cost in `grid.py` / `route.py:_costs`**: Add a small repulsive cost (e.g., `+0.15` to `+0.3` per cell) in a 2–4 cell band outside every static obstacle (pads, holes, board edge) and in `_straighten()` / `_improve()` outside other nets' committed footprints. This single change pushes traces into the center of open channels, cuts crosstalk, boosts manufacturing yield, and makes boards look dramatically more human-routed — at near-zero runtime cost! **[likely]**
- **Fix 2-layer GND plane protection (`grid.py:Grid.__init__`)**: Even when *both* outer layers have GND pours, pick the layer with fewer SMD pads (typically B.Cu on SMD boards, or F.Cu on THT boards if the designer prefers B.Cu routing — or the layer with the higher-priority GND zone) as the preferred return plane, and raise `OUTER_POUR_COST` from `1.5` to `2.5–3.5` (and lower `VIA_COST` slightly for short jumpers, or penalize long tracks on the return layer more than short hops). **[likely]**
- **Mild preferred-direction bias (H on F.Cu, V on B.Cu — e.g., `1.1×` off-axis)** on dense multi-layer boards (or during negotiation), relaxed during straightening, to reduce chaotic diagonal criss-crossing. **[guess]**
- *Evidence*: Paired A/B on Dev corpus measuring `reference.covered`, hugging index, crosstalk exposure, and blind visual comparison on the 5 boards.

##### Rank 3 (High ROI, ~3–5 days): Real Post-Route Geometric Cleanup (Push-and-Smooth / Rip-up-Free Polish)
- Your `segments_per_10mm` is 1.5–2× the designer's and `short_share` is **40–70%** because `route.py:items()` dumps raw grid steps.
- Build a purely geometric post-pass (operating on polylines in mm, checked against exact obstacle/track clearances, ~300–500 LOC in Python/NumPy):
  1. **Staircase / short-jog collapse**: Replace `H-D-H` or `H-V-H` 1–2 cell jogs with a single clean octilinear (0°/45°/90°) run whenever clearance holds.
  2. **45° corner chamfering**: Convert every remaining 90° corner (and pad exit) into a clean 45° chamfer; enforce orthogonal pad exits (exit rectangular SMD pads along their major axis before turning 45°).
  3. **Collinear & tiny-width-step merging**: Never oscillate width for a < 1 mm stretch (hysteresis on width transitions so tracks don't bulge for 2 cells).
  4. **Eliminate acute Y/pad junctions** and remove redundant zero-effect via pairs / dangling stubs.
- *Evidence*: Measure `segments_per_10mm` and `short_share` before/after on all 5 boards; target cutting `short_share` from `0.40–0.70` down to `< 0.15` and `segments_per_10mm` to match designer.

##### Rank 4 (High ROI for 4-layer/USB/MCU boards, ~5–8 days): Real Coupled Differential-Pair Router + Proper 45° Meanders
- Post-hoc `_follow()` gets only `0.18–0.74` coupling because `P` already snaked through narrow gaps where `P+N` can't fit together.
- **Cheap, effective approach for a grid router**: Route each diff pair **first** (before single-ended signals) as a **single super-track** of effective width `2 * w_pair + gap` (using the pair's actual target width and gap from netclass/constraints!) from the midpoint of the P/N breakout pads to the destination breakout, then split into parallel P and N tracks along the super-track's centerline, and connect the short < 2 mm pad breakouts with matched symmetry! Fall back to `_follow()` only if super-track routing fails. **[likely]**
- **Fix `_pairs()`** to recognize `-DP`/`-DN`, `D+`/`D-`, `_P`/`_N`, `P`/`N` on USB/HDMI/ETH/LVDS/CAN, and unify it with `constraints/infer.py`. **[certain]**
- **Fix `_bump_at()`**: Use **45°-chamfered meanders** with leg spacing `>= 3 * track_width` (to prevent self-coupling), never 90° sawtooths, and place them on straight runs away from pads. **[certain]**
- *Evidence*: Test on `aioc` and `otter` plus all diff-pair boards in the corpus; target `coupled >= 0.85` and zero 90° corners.

##### Rank 5 (Medium ROI, ~2–3 days): Priority Ordering & Topology Control (Decoupling / Switching / Clocks)
- Route **power/decoupling loops** (cap→IC pin) and **critical pairs/clocks** first with locked topology (disable `_improve()` Steiner taps on them); propagate power roles across 2-pin passives (`F`, `FB`, `L`, low-ohm `R`). **[likely]**
- Add simple **length matching** for declared `length_groups` (using the fixed 45° meander generator) only when a user or constraint explicitly asks for it — don't waste effort matching random numbered GPIOs. **[likely]**

##### Low ROI — Skip for Now
- **A learned / ML critic or neural reranker**: Huge maintenance/overfitting cost for a single-user tool when deterministic physical checks (DRC delta, clearance halo, bottleneck width, super-track pairs, 45° geometry cleanup) fix 90% of real defects directly and transparently. A **rule-based critic** (your upgraded Tier-0/1/2 scorer surfacing plain-English warnings to the beginner, e.g., *"Warning: 3V3 pinches to 0.25 mm near U2; USB pair is uncoupled for 8 mm"*) IS worth building (~1–2 days) and infinitely more trustworthy. **[likely]**

---

#### 6. Q5: What Are You Most Likely Fooling Yourselves About?

Ranked from most dangerous to least:

1. **You think you have "0 routing DRC errors" on all five boards — you don't.** **[certain]**
   - *Weakest claim in brief*: `"routing_errors" is our classification of those caused by routing and is 0 on all five`.
   - `route.py:main()` only counts errors whose DRC items start with `"Track"` or `"Via"`. It silently drops `starved_thermal` (3 on `aioc`, 1 on `veml7700`) and `isolated_copper` (6 on `aioc`) that are direct consequences of your routing and via deletion, and never diffs against the input board's DRC to verify the 8 `hole_clearance` and 2 `solder_mask_bridge` errors on `aioc`.
   - *Confirm/refute*: Diff `drc_kicad.run_drc()` between input and output on all 5 boards.

2. **You think your power routing is ~90–97% as good as the designer's.** **[certain]**
   - *Weakest claim in brief*: `power width ratio (vs designer): 0.97` (and `0.89–0.95` across the other 4 boards).
   - Visually, every single board has severe sausage-link necking on power traces, and `narrower_than_designer` compares the designer's median to our *maximum* width. A 1 mm trace that pinches to 0.25 mm for 2 mm is electrically a 0.25 mm fuse (plus a single 0.3 mm via is a ~1.2 A bottleneck).
   - *Confirm/refute*: Report the minimum width (excluding 1 mm pad entry) of every power net on all 5 boards.

3. **You think "fewer vias" and "higher `reference.covered` / `plane_fill`" mean better boards.** **[certain]**
   - *Weakest claim in brief*: `vias: 1 vs 6` (`pic`), `share of signal over a return pour: 0.648 vs 0.145` (`pic`), and `plane_fill: 0.854 vs 0.769` (`otter`).
   - Deleting the designer's GND stitching vias and QFN thermal via arrays makes `vias` and `plane_fill` look artificially better while **wrecking thermal dissipation and EMI return paths**! And `reference.covered` on `pic` only jumped because `OUTER_POUR_COST` flipped a THT board from B.Cu to F.Cu while ignoring whether the pour is connected or unbroken.
   - *Confirm/refute*: Count stitching/thermal vias in input vs. output, and check whether the designer's vias on `aioc`, `otter`, and `veml7700` are mostly GND/thermal vias rather than signal layer hops.

4. **You think your decoupling metric (`decoupling_mm`) is measuring decoupling quality.** **[certain]**
   - *Weakest claim in brief*: `decoupling path median (3 caps): 24.8 mm (designer) vs 18.9 mm (ours)` (and `56.71 mm` vs `39.46 mm` on `adsbee`).
   - Any "decoupling" path of 18–56 mm is not decoupling! `quality.py:decoupling_pairs()` grabs capacitors up to 15 mm away from 8+ pin headers, ignores the entire GND return leg of the loop, gives vias zero penalty, and skips pour slots. Worse, `aioc` counted `n: 11` for designer vs `n: 12` for ours on the same board, showing the graph extractor is brittle.
   - *Confirm/refute*: Print the `(cap_ref, ic_ref, net, euclidean_mm, path_mm)` tuples for `adsbee`, `pic`, and `aioc`.

5. **You think your `constraints/` engine is protecting beginners when they run `pcbroute`.** **[certain]**
   - *Weakest claim in brief*: `The user is new to PCB design, so defaults must be safe` + `our rules come from the board's own netclass/DRU rules plus defaults`.
   - Between `writeback.py` and `board.py`, critical derived constraints (`diff_pair_width/gap`, `skew`, `keepaway` with `||`, narrower impedance widths) are dropped or mangled; `board.py` shrinks user tracks and vias (down to a 0.10 mm annular ring that fails PCBWay's floor); `grid.py` appears to allow via-in-pad on SMD pads during general routing; and `infer.py` misses most real-world voltage net names while mismatching `quality.py`'s diff-pair detector.
   - *Confirm/refute*: Run an end-to-end integration test from `prepare()` → `Router` → `drc_kicad` + `practice.check()` with a `constraints.yaml` containing `current_a`, `voltage_v: 48`, `zdiff_ohm: 90`, `keepaway`, and `length_group`, and verify every single constraint actually survives onto the final copper.

6. **You think "0.01 mm pair skew" on `otter` means your pair tuning works.** **[certain]**
   - *Weakest claim in report*: `otter` `pairs: {coupled: 0.514, mismatch_mm: 0.01}`.
   - Looking at the `otter` picture, `_tune_pair()` slapped an ugly, tightly-coupled 90° sawtooth onto an uncoupled diagonal leg to hit 0.01 mm static length match — which actually *degrades* differential signal integrity relative to leaving a small skew without 90° self-coupled stubs! And on `aioc`, the USB pair wasn't even detected.
   - *Confirm/refute*: Inspect the `USB_P`/`USB_N` tracks in `otter` (routed) and `/USB-DP`/`/USB-DN` in `aioc` (routed) in KiCad.