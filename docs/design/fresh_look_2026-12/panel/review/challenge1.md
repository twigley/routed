# Challenge by reviewer 1

**Main objection.** The draft is built on "speed now matters". The newer facts do not support that. They say that most open
connections fail *at a pad*, and the draft has no route for the largest group of them.

## 1. What the newer facts change

- **Time is the smallest of the three main causes.** Other nets in the way 45 %, no way 30 %, time ended 21 %.
- **On two of three logged boards, more rounds bought nothing.** `zynq` stays at 200 to 255 in conflict from round 18 to
  51. `cynthion` stays at 9 for 300 rounds. Only `ottercast` still falls (295 to 114). Stalled boards support stopping
  early (route 1), not doing the same rounds faster (route 2).
- **About 70 % of open connections stop within 1 mm of a pad:** 41 % blocked by other nets, 29 % with no way.
  *Caution:* on a dense board, most free area may lie that close to some pad. Measure that base rate before anyone builds on it.
- **The facts conflict once:** "most of the others are on three boards that run out of time" against "time ended 21 %". Ask the
  maintainer. My reading: a stalled board also runs out of time.

## 2. What is wrong in the draft

1. **Route 1 misdescribes the router.** Negotiation already ends at 80 %. A cap of 75 % is nearly that, so drop the arm. A cap of 50 %
   could hurt `ottercast`. Use a stall trigger: stop when the best conflict count has not fallen by 5 % in 10 rounds.
2. **Route 2's evidence does not transfer.** The InstantGR batch counts are quoted correctly. But that router limits each net to a
   small graph of allowed paths, so it knows what a net will occupy *before* routing. A free search on fine cells does not,
   and last round's path is a guess. SPRoute lost 7 % exactly on hard cases. Search is 63 to 80 % of the time, so 1.5
   times the rounds needs 1.7 to 2.1 times less search time, and fuller batches run longer.
3. **Route 3 cannot pass the draft's own rule,** which counts only *searchable* connections. Its stop condition is also gone: no parts were moved.
4. **Route 6 is not a route.** It is closed. Move it to "Discarded", with its condition.
5. **The pass rule has no noise check.** One board gave 18, 5 and 20. Use existing runs to see how often old against old "gains"
   15 %. If that is more than 1 time in 20, raise the bar or add boards.
6. **Route 5 reads better than it is.** 135 to 130 is 4 %; the rule needs 15 %. The other ten got worse in total (72 to 78). The added EcoCloud link is
   sound on the method, but gives no numbers and claims no extra routed circuits.

The added PCBWorld figure (292 large boards) is right.

## 3. The list I would sign

| Rank | Route | Mine | Draft |
|---|---|---|---|
| 1 | Compare "no way" cases with the designer's copper | 45 % | 30 % |
| 2 | Stop the negotiation when it stalls | 30 % | 35 % |
| 3 | **New:** keep the last exits of each pad free | 25 % | none |
| 4 | Poured supply nets out of the negotiation | 20 % | 25 % |
| 5 | Better trees | 15 % | 20 % |
| off | Pack more into each batch | 12 % | 35 % |
| off | Placement portfolio | 10 % | 15 % |

**Rank 1.** One weaker clearance opens all 69 cases on `luxdmx` and all 75 on `hw-pdnode-600-pro`. That
suggests one misread or missing rule for each board, but the halved value is only a hint.
- *First test:* run KiCad's rule check on the designer's copper. Measure its real clearance and via size at each case.
- *Decides:* if it is legal in 40 or more cases, copy that rule. Then 30 % of the "no way" cases must close, with no new violations.
- *If the designer broke the rule:* no router can win those cases. Take them out of the score.

**Rank 3.** From the first round, charge other nets extra for cells and via sites that are the only one or two ways out of a
pad. Nothing is frozen, so it is not the escape stage that failed.
- *Evidence:* the pad figures above. Chip routers plan pin access first
  ([Tao of PAO](https://vlsicad.ucsd.edu/Publications/Conferences/377/c377.pdf)); I read only its slides, which give no
  before-and-after figure.
- *First test, no GPU:* for each blocked connection, find the exit that the designer used, and what fills it in our result.
- *Decides:* build it if, in 30 % of these cases, the exit holds a net that had another way. Then 8 boards, three orders, the
  pass rule.
- *Stops it:* those nets have no other way either, or over 80 % of the free area is within 1 mm of a pad.

**Packing** returns only if 900 s removes 15 % or more on the boards that time out.

## 4. One measurement to add

On `zynq`, log *which* connections conflict at rounds 20 and 50. If 70 % or more are the same, the stall is structural: stop
early. If under 40 %, nets are swapping places: repair the price schedule first.

## 5. What I concede

- **Placement stays closed.** I ranked it highest. These boards fail on the designer's own placement, which is known to route, so
  placement is not why they fail.
- **Restarts are finished** (8 % for three times the time), **and shove stays out**, with the draft's condition.
- **The 15 % bar with the best board removed** beats my 30 % on ten boards, once the noise is known.
- **The net-separation term stays out.** I side with reviewer 2 against reviewer 3.
- **Smallest legal via from the start** replaces my via-size sweep. A smaller via opens 56 of 126 cases on `ebaz4205`.
