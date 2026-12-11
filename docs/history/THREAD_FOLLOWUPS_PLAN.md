# Plan: what to take from the r/PCB WeaveEngine thread

Status: plan, partly done as of 2026-12-06 (see "Progress" at the end). Open: spreading, return paths, merging
collinear segments on write, saving on interrupt, per-net-class via sizes.

Source: the r/PCB post "I made an open-source super efficient PCB autorouter that routes boards using topology!"
(WeaveEngine, Nov 2026, 165 comments) and the repo `c28ba/WeaveEngine`. The thread rejected a router that finished
boards with zero DRC errors, because of how it routed, not whether. Each point below: what was said, where pcbroute
stands today (checked in the code), how to find out if we have the problem, what to change if we do, and when it is done.
Measure first, change second: no fix without a number that says we need it.

The measuring tool for most points is one **routed-board quality report** (point 1), run on our result and the designer's
routing of the same board, so every number has a human baseline.

## 1. "It looks like a ratsnest": make looks measurable
- **Said:** the top comment (213 points) couldn't tell the traces from airwires; "ugliest PCB boards I've ever seen";
  "Looks very messy and unorganized". First impressions decided the thread.
- **We have:** 45°-only tracks and a straightening pass (`router/route.py` `_straighten`), so we don't look like that. But
  we only measure total length and via count (1113 mm / 83 vias vs the designer's 945 / 41 on WERKZEUG).
- **Investigate:** turn the scratch geometry checks from the comparison (`docs/history/WEAVE_COMPARISON_PLAN.md`) into
  `pcbroute/verify/geometry.py`: acute corners, Y joins, pad-entry angle, slack per connection, segments per track,
  length at minimum clearance, parallel run length between nets. Run on the designer's boards across the corpus to get
  normal ranges.
- **Done when:** `report.json` carries these numbers for every routed board, next to the designer's, with tests.
- **Priority 1.** Everything below uses it.

## 2. Slack: traces not pulled tight
- **Said:** the 7-segment screenshot: loops under the first digit, a sagging bundle, a trace that goes sideways then
  back. "The routing needs an additional tugging pass."
- **We have:** our version is a detour left by rip-up rounds; `_straighten` removes some. Our extra 18 % length over the
  designer on WERKZEUG is unexplained.
- **Investigate:** per connection, routed length / shortest legal 45° path on the final board (everything else in
  place). List the worst 10 on WERKZEUG and look at them.
- **Change if confirmed:** a final pass that re-routes each high-slack connection alone with everything else fixed and
  keeps it only if shorter and clean (the deadline still applies).
- **Done when:** worst-connection slack and total length move toward the designer's with no new DRC errors or unrouted.

## 3. Acid traps, Y joins, shallow pad entries
- **Said:** "3 way junctions ... leading to some acid traps"; "traces going in a Y shape, it should be T"; "I am not a
  fan of the way traces enter pads at a shallow angle".
- **We have:** no check. A 45° grid can still form 45° wedges at branches and enter a pad diagonally.
- **Investigate:** counts from point 1 on our boards vs the designer's.
- **Change if confirmed:** snap branch points to T (the branch leaves at 90°, or joins at a pad); make the last cell into a
  pad run along the pad's long axis (cost on a diagonal final step).
- **Done when:** acute corners and Y joins at or below the designer's count.

## 4. Crowding: everything in the tight spots, open space left empty
- **Said:** "you crammed everything into the areas that shouldn't be and left all of the wide open spaces ... wide
  open"; bundles that pinch to a point and spread again; "traces spread for the most space" is on WeaveEngine's roadmap.
- **We have:** routing at the minimum clearance wherever it is shortest; no spreading.
- **Investigate:** share of track length at minimum clearance, ours vs the designer's; a heat map of copper density.
- **Change if confirmed:** a final spreading pass: cost on cells right at clearance where a free neighbour exists, or
  push tracks apart to clearance + margin where room allows. Better for manufacture and hand edits too.
- **Done when:** the at-minimum-clearance share drops toward the designer's with length and vias no worse than +5 %.

## 5. Return paths and cutting planes
- **Said:** "implement a way for the auto router to consider return paths" (the most constructive comment); "Ground
  planes, impedance control, isolation"; a user's run cut an inner plane into 26 pieces; "any modern microcontroller ...
  needs some amount of high frequency design".
- **We have:** a flat 1.5x cost on an outer layer that carries a big ground pour (`router/grid.py` `OUTER_POUR_COST`);
  plane islands repaired after routing (`route.py` `_repair_planes`). Nothing stops a signal from slicing a ground pour
  into a long slot, or running over a gap in its reference plane.
- **Investigate:** on 2-layer corpus boards with a bottom ground pour: pour area lost, number of islands, and the longest
  slot (a cut a return current must go round), ours vs the designer's. Flag signals whose route crosses a slot.
- **Change if confirmed:** a cost for track cells that lengthen a slot in a ground pour (cheap version: cost by
  distance to existing cuts so cuts stay short and apart); for named fast nets (clocks, USB), keep their reference
  layer under them.
- **Done when:** slot length and island count no worse than the designer's on the 2-layer boards.

## 6. Power: track width for current
- **Said:** "high amperage switching current"; "thin traces ... is this manufacturable"; WeaveEngine uses net class
  widths as given.
- **We have (corrected by `docs/design/DRU_AUDIT.md`):** the GPU router does NOT use the IPC-2221 code in `constraints/` (that
  feeds the older PNS path). It gives supply/ground nets by name 2x the track width, 0.5–1 mm (`route.py` ~146), a
  wider net class width where set, and caps the Default width at 0.25 mm. Clearance per net class.
- **Investigate:** on WERKZEUG and two more boards, list power nets: our width vs the designer's vs the class. Check
  that power nets aren't necked down far from tight pins.
- **Done when:** a table shows our power widths are at least the designer's, or we know why not.

## 7. Signal integrity: diff pairs, impedance, length, crosstalk
- **Said:** "Add Diff Pairs, Impedance Tracks and Length tuning"; "crosstalk and characteristic impedance".
- **We have:** pairs routed side by side and length-tuned (`route.py` `_couple`, `_tune_pair`); impedance check on outer
  layers only (`verify/si_rules.py`, marked shortcut). No crosstalk measure.
- **Investigate:** on a board with USB (WERKZEUG has one): pair coupling share, skew, impedance check result. Parallel run
  length between unrelated nets (from point 1).
- **Done when:** the results are in the report; a limits section says what we don't do (inner-layer impedance, crosstalk
  control, RF).

## 8. Rules coverage
- **Said:** (a user's review of WeaveEngine) rule areas ignored, one via size for the whole board, `.kicad_dru` not read,
  locked tracks not counted, no run cap.
- **We have:** rule areas for tracks, vias and pours (`router/board.py`), `.kicad_dru` only partly read (clearance / hole / edge rules; conditions scanned for names, not evaluated;
  everything else skipped silently: `docs/design/DRU_AUDIT.md`), a deadline. **One via size
  per board, like them** (`board.py` `via_d`).
- **Investigate:** list which `.kicad_dru` conditions and constraints we honour vs skip (an audit table); check locked
  tracks are kept and count as connections.
- **Change:** per-net-class via sizes; anything the audit finds silently dropped gets either support or a warning.
- **Done when:** the audit table is in docs and every skipped rule is reported at run time.

## 9. Easy to fix by hand
- **Said:** "almost always need touch up"; WeaveEngine's arcs came into KiCad as many tiny segments, "horrible to edit";
  requests for arcs and a 45° mode.
- **We have:** 45° output; unknown how many segments per straight run we write.
- **Investigate:** segments per track and collinear runs that weren't merged.
- **Change if needed:** merge collinear segments on write.
- **Done when:** no two collinear touching segments of one net in our output.

## 10. Run control
- **Said:** "a 2-layer run went 3 hours and saved nothing"; wanted a time limit and saving after each pass.
- **We have:** a deadline. We write the board at the end only.
- **Change:** write the best result so far on interrupt (Ctrl+C / timeout signal).
- **Priority 3:** small, user-facing.

## 11. How we present it
- **Said:** "Outperforms? ... Order the PCB and see if it performs"; "there is more to autorouter performance than just
  compute time"; the RF demo board backfired; "Claude made" replies despite honest disclosure.
- **Do:**
  - a **Known limitations** section in the README, modelled on WeaveEngine's (it is the best part of their repo);
  - compare against the **designer's routing first**, other tools second; speed last;
  - pick showcase boards that fit the scope (small/mid, slow digital, USB at most); no RF or power-switching boards;
  - claims only with the quality report beside them;
  - disclose AI use plainly, and point at what builds trust: tests, CI, KiCad DRC on every result, a benchmark anyone
    can rerun.
- **Priority 1:** cheap, and it decides the reception.

## 12. Real boards
- **Said:** "Order the PCB and see if it performs"; "design a board you want or need ... ask an AI to brutally tear it
  apart".
- **Do:** when the owner has a real small board, route it with pcbroute, fix by hand what needs fixing, log every fix
  (that list is the best to-do list we can get), and have it made. Owner's call on when.

## What the WeaveEngine head-to-head showed (2026-12-06, two boards, `out/compare_weave/RESULTS.md`)
- pcbroute: 100 % routed, 0 routing errors on both; 0 acute corners; slack median 1.03–1.09 (designer 1.16–1.17).
- WeaveEngine (teardrops off): 23 open + 68 clearance errors on werkzeug; tighter slack (1.01–1.04); far fewer vias
  (33 vs our 77 vs designer 41 on werkzeug); 2–3x faster.
- So: slack and joins (points 2, 3) are already at or better than the designer's; **vias are our clear weak spot**.

## Order of work (revised after the head-to-head)
1. Point 1 (quality report: make score.py's geometry checks permanent) and point 11 (README limits).
2. **New: via reduction.** Why 77 vs 41 on werkzeug: per-via cause (layer change forced by a crossing, plane fan-out,
   escape), then a pass that re-routes each via'd connection one layer only with everything else fixed and keeps it if
   clean and not much longer; raise the via cost if negotiation is the cause. Done when vias are within ~1.2x the
   designer's on the corpus with no completion loss.
3. Points 4 and 5 (spreading, return paths), measured first.
4. Points 2 and 3 only where the report shows outliers.
5. Points 6–10: audits and small fixes. Point 12 when a real board exists.

## Progress (2026-12-06)
- Done: point 1 (geometry in report.json, 6fc68dc), point 11 (README Known limitations, 743f236), point 8 partly
  (`docs/design/DRU_AUDIT.md`; skipped rules named at run time, 989aeec), point 6 (`docs/design/POWER_WIDTHS.md`: ours >= the
  designer's except short necks at pins; supply names widened, 59c7f67 / c735ace).
- Vias: raising VIA_COST globally (16, 24) cut vias 4 % and lost ~15 connections: rejected. Clean-up pass after
  routing (db95945, 18f7771): moves the hop, or up to 2 connections in its way; never loses a connection. 14 boards,
  300 s: vias -3.5 % (13 boards; cm4 had no time left), werkzeug 72 -> 63 (designer 41). The 300 s is a bench limit
  only: judge the pass on big boards with long runs. The rest of the gap is structural (designer: long runs on the
  bottom; ours: many short layer changes) -> layer direction preference is the candidate if vias are revisited.
- Open: points 4 (spreading), 5 (return paths), 9 (merge collinear segments on write), 10 (save on interrupt),
  per-net-class via sizes.
