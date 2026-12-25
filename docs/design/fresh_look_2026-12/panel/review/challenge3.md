# Challenge by reviewer 3

**In short.** The draft leads with time. The newer facts point to pads: about 70 % of the open connections stop within 1 mm of a pad
(91 % of the 45 % that are blocked, 97 % of the 30 % with no way). Only 21 % stop because time ended. Move route 3 to the top, change
routes 1 and 2, and take placement off the list.

## What the newer facts change

1. **"25 % cannot be reached by any search" must go.** The designer's copper reached those pads. One trap: *complete* does not mean
   *legal*. If that copper breaks the rules, the connection is impossible for us. KiCad's check on the shipped board settles it.
2. **Route 1 is not "a cap".** One exists, at 80 %. `zynq` stays at 200 to 255 in conflict from round 18 to 51; `cynthion` is stuck for
   300 of 485 rounds; `ottercast` still falls. A 50 % cap would hurt `ottercast`. Stop when conflicts stop falling. I estimate
   that this frees about 145 s on each of the first two.
3. **Route 2 has the wrong decider.** "1.5 times the rounds" is worth nothing on a plateau.
4. **Placement has no case here.** A person has routed these placements, so no open connection proves that a part must move.

## What is weak in the draft

- **InstantGR does not support route 2 as written.** I checked: tens of thousands of batches do become hundreds. But there each net
  may only use its own small routing graph, so the check covers all that the net *can* use. Route 2 compares *last* paths, and a maze
  search then goes elsewhere. Also, connections reroute because their last paths collide, so the rule separates the
  pairs that matter.
- **SPRoute** is quoted correctly, but it ran on a 28-core processor, and 7 % more overflow is what we cannot afford.
- **The FCCM link** has the cure but not the 6.4 %, which is in the paper's abstract.
- **The pass rule is inside the noise.** If all five boards vary like 18, 5, 20, the standard error of the difference is 21 % of the
  total; if half do, 15 %. With three caps to choose from, a 15 % bar can pass by luck. Take the real noise from the 48
  existing runs and set the bar at two standard errors.
- **"Near a pad" needs a base rate.** On a dense board most of the area may be within 1 mm of a pad. This objection also applies
  to my own argument.

## Routes: my order and probabilities

| # | Route | Draft | Mine |
|---|---|---|---|
| 1 | Compare "no way" pads with the designer's copper | 30 % | **45 %** |
| 2 | Stop the negotiation on a plateau | 35 % | **35 %** |
| 3 | Smallest legal via from the start (was a measurement) | - | **25 %** |
| 4 | Do not lock in other pads (new) | - | **20 %** |
| 5 | Poured supply nets out of the negotiation | 25 % | **20 %** |
| 6 | Pack more into each batch | 35 % | **15 %** |
| - | Better trees: a running trial, not a route | 20 % | 15 % |
| - | Placement portfolio: remove | 15 % | under 5 % |

**1. "No way" pads.** A smaller clearance opens all 69 cases on `luxdmx` and all 75 on `hw-pdnode-600-pro`. One cause for a whole
board looks like a rule that is read or modelled wrongly. Copper that KiCad accepts and our model refuses is a *bug*: fix it
whatever the count, and drop the "40 cases" threshold. Copper that KiCad also rejects leaves the score. *Decides:* under 20 % model
errors, stop.

**2. Plateau stop.** Test from a **saved state**: at the plateau, one copy continues and one goes to the finisher. The shared history
removes much of the noise. *Decides:* fewer open connections at 300 s in 7 of 9 pairs (three boards, three orders), then the confirmation boards.

**3. Smallest via.** It opens 56 of 126 cases on `ebaz4205`, but that trial halved the value, which may not be legal. Use the board's own
minimum. About 4 GPU hours for 15 boards.

**4. Lock-out check.** When a path is made legal, check that nearby pads still have a way out; if not, reject it or raise its price.
[PARR](https://www.cerc.utexas.edu/utda/publications/C178.pdf), a chip router, defers nets that cut off other pins and reports better
routability, on a very different grid. Against it: a separate escape stage failed here. *Measure first:* if under 30 % of the blocked
connections lost their last way out to a late net, drop it.

**5. Supply.** In the toys, 22 boards fell to 12 when pads were really joined. Ask for 40 % at the upper limit, not 25 %.

**6. Batches.** There is room: at most 227 batches a round on `zynq`, for 200 to 255 connections in conflict. But freed time is worth
only what route 2 shows. Wait for it.

**Measurement 1** should give the extra time to the finisher. More rounds only repeat the plateau.

## What I concede

- **Seeds:** built and measured, 8 %. I withdraw my first place.
- **Net separation, portfolio, price moves:** discard. Reopen only if the owner wants boards *without* a designer's placement, and
  test on those.
- **Trunk, exact flow, gap graph, damping, shove:** discard, as in the draft.
