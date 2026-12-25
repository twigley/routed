# Joint verdict of reviewers 1, 2 and 3

**In short.** Look at pads before speed. About 70 % of the open connections stop within 1 mm of a pad; 21 % stop
because time ended. So compare with the designer's copper first, then stop the negotiation when it stalls. Placement
stays closed: a person has routed these placements, so no open connection proves that a part must move.

Reviewer 2 wrote this after both challenges. The joint figures are reviewer 2's reading of the three, not a vote.

## 1. Likely routes, ranked

Chance of a clear gain on the real boards:

| # | Route | Rev. 1 | Rev. 2 | Rev. 3 | Joint |
|---|---|---|---|---|---|
| 1 | Learn from the designer's copper at "no way" pads | 45 % | 45 % | 45 % | **45 %** |
| 2 | Stop the negotiation when it stalls | 30 % | 35 % | 35 % | **33 %** |
| 3 | Smallest legal via from the start | no figure | 20 % | 25 % | **22 %** |
| 4 | Poured supply nets out of the negotiation | 20 % | 20 % | 20 % | **20 %** |
| 5 | Pack more into each batch | 12 % | 20 % | 15 % | **15 %** |
| 6 | Better trees (trial already running) | 15 % | 15 % | 15 % | **15 %** |

**Pass rule for a trial.** Three orders, old against new, 300 s. Open connections fall by 15 % or by two standard
errors, whichever is more, and still by 10 % without the best board. No new rule violations. Leave out only the cases
where the designer's own copper breaks the rules. Measure the noise first: if every board varied like 18, 5 and 20,
one standard error on five boards would be 21 %.

**1. Learn from the designer's copper.** The board was complete, so each "no way" pad was reached.
- *New here:* the comparison. One weaker clearance opens all 69 cases on `luxdmx` and all 75 on `hw-pdnode-600-pro`.
  That suggests one misread rule for each board, but halving a value is only a hint.
- *Test:* step 2, no GPU. Copper that KiCad accepts and our model refuses is a bug: fix it, whatever the count. If
  under 20 % of the cases are such bugs, this stops being a route.
- *Stops it:* the copper breaks the rules. Then those cases leave the score.

**2. Stop on a stall.** The negotiation ends at 80 % of the time, or after 100 rounds without a new best.
`zynq-som-pinguz` makes only 56 rounds and stays at 200 to 255 in conflict from round 18, so the stall rule never acts
there. `cynthion` sits at 9 for 300 rounds.
- *New here:* the trigger. Stop when the best count has not fallen by 5 % in 10 rounds. This frees about 120 to 140 s
  on those two (reviewer 2's estimate). `ottercast-audio-v2` still falls, so a fixed lower cap would hurt it.
- *Test:* from a saved state (step 4), then eight other large boards, about 4 GPU hours.
- *Decides:* fewer open connections at 300 s in 7 of 9 pairs, then the pass rule on the eight.
- *Stops it:* the finisher cannot repair 200 conflicts.

**3. Smallest legal via from the start.** Now it is used only at the end. Via size was the strongest effect in the
toys, and a smaller via opens 56 of 126 cases on `ebaz4205`, but that trial halved the size, which may not be legal.
- *Test:* first count the boards whose rules allow a smaller via than the one in use. Under 5 boards: stop. Then up to
  15 boards, about 4 GPU hours. The pass rule decides.
- *Stops it:* the owner does not want small vias where a normal one fits. Ask first.

**4. Poured supply nets out of the negotiation,** on boards without a supply plane. Route the signals, let KiCad fill
the pour, then join islands and stray pads.
- *Evidence:* weak. In the toys, 22 boards against 11 came from *deleting* the net. With its pads joined by vias to a
  plane: 12.
- *Test:* the upper limit. Remove the nets that the designer poured, 15 boards, about 4 GPU hours. Under 40 % fewer
  open *signal* connections, drop it. After building: the pass rule, with every unjoined supply pad counted.
- *Stops it:* the pour breaks into islands that no via reaches.

**5. Pack more into each batch.** Separate two connections only if their last paths touch, not if their search windows
do.
- *Room for it:* `zynq` runs at most about 227 batches a round for 200 to 255 connections in conflict, so about one
  each.
- *Test:* only if step 4 shows that extra time is worth something. Then replay logged paths: under 3 times fewer
  batches, stop.

**6. Better trees.** The own-copper price gives 135 to 130 so far, which is nothing yet. Finish it, by the pass rule.
If it fails, try once: a few branch orders for each net, keeping the smallest tree.

## 2. Discarded

- **Keep each pad's last exits free** (new from reviewers 1 and 3): their own bar was 30 %. The count, of vias only,
  gives 16 of 64 pads (25 %), and only 6 of 64 connections then find a way. Reopen if step 2 finds that *tracks* with
  another way fill the designer's exit in 30 % of the blocked cases.
- **Placement: portfolio, price-driven moves, net separation, via-room term.** The evidence is not strong enough to
  open it again. Reopen only if the owner wants boards *without* a designer's placement, and test on those.
- **More router seeds:** built. Three times the time buys 8 %.
- **All nets at once with a running average:** fewer toy boards with real via size, 2 to 5 times the vias.
- **Supply trunk first, then frozen:** 1 of 30 toy boards against 11.
- **One flow for all supply vias:** planes already get one via for each pad, and neighbouring via sites exclude each
  other.
- **Gap graph:** the toy boards that failed had no full gap.
- **Exact window repair, soft paths, "easy world first", layers from straight lines:** negative in the toys.
- **Pushing tracks aside:** no evidence, large work. Reopen if step 2 finds 30 % of the blocked connections held by a
  single net.

## 3. Start tomorrow, in this order

1. **Noise (no GPU).** From the 48 existing runs (16 boards, three orders), compute the standard error of the total.
   Write the pass rule with it.
2. **The designer's copper (no GPU).** Run KiCad's rule check on the original boards, with excluded violations shown.
   Start with `luxdmx`, `hw-pdnode-600-pro` and `ebaz4205`. For each "no way" pad, write down the designer's
   clearance, track width, via size and way in; KiCad's verdict; our model's verdict. For each pad blocked by other
   nets: the designer's exit, what fills it in our result, and how many nets hold it. Also find what share of the free
   area lies within 1 mm of a pad. Over 80 %, "near a pad" means nothing.
3. **Fix the bugs from step 2.** Run the pass rule on the boards concerned.
4. **First night, about 3.5 GPU hours.** `zynq-som-pinguz`, `ottercast-audio-v2`, `cynthion`, three orders. Save the
   state when the new trigger fires. One copy continues as today to 300 s. The other goes to the finisher; read it at
   300 s and at 900 s. Also run `ottercast` normally for 900 s.
   - The two copies at 300 s decide route 2.
   - If 900 s leaves under 15 % fewer open than 300 s, drop route 5.
   - Log which connections conflict on `zynq` at rounds 20 and 50. If 70 % or more are the same, stopping early is
     right. Under 40 %, they swap places: look at the price schedule first.
5. **Second night.** If route 2 passed, confirm it on eight other large boards.
   [PCBWorld](https://arxiv.org/abs/2607.05915) lists 292; check the licence.
6. **Then** route 3, then the upper limit of route 4.

## 4. Where we still disagree

- **Batches.** Reviewer 1 wants them off the list, reviewer 3 last. Reviewer 2 concedes that speed is worth nothing on
  a plateau, but holds that most connections in conflict do not collide with *each other*, so many could share a
  batch. The replay settles that.
- **Exits.** Reviewers 1 and 3 gave 25 % and 20 % before the count was known. By their own number, reviewer 2 dropped
  it. They have not answered, and may say that tracks matter more.
- **Smallest via.** Reviewer 3 calls it a route; reviewer 1 accepted it as a measurement and gave no figure.
- **Trees.** Reviewer 3: a running trial is not a route.
- **Placement portfolio.** 10 %, 5 % and under 5 %. All three keep it closed.
- **Not reviewed by the others:** at 46 of 64 blocked pads a via place returns only if *all* nearby connections with a
  via go. That may favour ripping such a group together, but in the toys this did worse than more rounds.

**Corrections to the draft's sources**

- [InstantGR](https://qqq1357962.github.io/pdf/instantgr.pdf) knows what a net can use, because it limits each net to
  a few paths. A free search does not, so it is no evidence for route 5.
- [SPRoute](https://csl.yale.edu/~rajit/abstracts/sproute.html) ran on a 28-core processor, and had 7 % more overflow
  on the hard cases.
- Route 6: the method is on the
  [EPFL news page](https://ecocloud.epfl.ch/2025/10/03/cracking-a-long-standing-weakness-in-a-classic-algorithm/); the
  6.4 % shorter wire is only in the [FCCM 2025 abstract](https://infoscience.epfl.ch/handle/20.500.14299/247877), for
  programmable chips.
- "No search can reach 25 %" was wrong: the designer's copper did.
