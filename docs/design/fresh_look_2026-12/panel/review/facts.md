# Facts about the router that this advice is for (from its maintainer)

(The reviewers got this page only after their own blind review.)

**What it is.** A PCB router that runs its search on one GPU, on a fine grid (0.03 to 0.08 mm cells, about a sixth of a track and its clearance), 2 to 8 layers,
with KiCad's design rule check as the referee. Usual limit: 300 s for a board. Negotiated congestion (present cost and history) on cells. After the first round, only connections whose
search windows do not overlap share a batch, and the batches run one after the other. Then it rips and routes again one by one around legal routes, joins the
net's own copper, straightens, tries open connections again with spare time in other random orders, and at the end uses a smaller via where allowed.
It has a placer (annealing). Work on placement is stopped by the owner at present: earlier trials of capacity, congestion and alignment terms gave no clear gain on routed boards.

**Measured on real open-source boards:**

- 16 boards, three orders of the connections, 300 s each: 632 connections stay open in total (mean). The best of the three orders: 584. So **three times the time gives 8 % fewer**.
  Single boards vary much (18, 5 and 20) or not at all (14, 14, 14).
- Of these 632, about 156 (25 %) have no way at all past fixed pads and rules, so no search can help them. Most of the others are on three boards that run out of time.
- The use of the time that was left, with other orders from the legal state: 40 % fewer open connections on 14 boards, at no extra time limit. It is in the router.
- On real placements, the number of crossings of straight pin-to-pin lines did not separate boards that fail from boards that route.
- Supply nets: inner planes are reached by one via for each pad. Other supply nets take part in the negotiation, with more width where it fits.
- A price of 0.2 for the net's own copper (nets with three or more pads): 63 to 52 open on the three boards that it can help, but 72 to 78 on ten others (part of the runs). A full trial runs now.
- Failed trials: a smaller clearance margin at round pads (three ways), a separate escape stage for dense chips, failed connections first on a retry, vias in pads during the negotiation.
- Large boards that hit the time limit spend it in the negotiation rounds, batch after batch.

**What the maintainer can do.** One laptop with a GPU of 8 GB overnight for free, a rented GPU for a few dollars. A trial is 3 to 15 real boards, three orders, old against new,
with a pass rule that is written first. A small change behind a switch takes a day. A new router core is out of reach at present.

## Added after the first draft of the joint verdict

- **The negotiation already ends at 80 % of the time limit,** and legalisation gets the rest. A first round that runs too long is cut too. So "cap the negotiation" means a lower cap than 80 %, not a first cap.
- **Where 300 s go** (one run of each board): the search on the GPU takes 63 to 80 %, the footprints of the paths 10 to 22 %, the costs 2 to 9 %.
  A run makes 5,600 to 12,700 batches in all stages.
- **Rounds:** `zynq-som-pinguz` (1,040 connections) makes only 56 rounds before the cap: 830 in conflict after round 0, still 200 to 255 in conflict from round 18 to 51. `ottercast-audio-v2` (568): 92 rounds,
  295 in conflict, then 114 at the end. `cynthion` (919): 485 rounds, stuck at 9 in conflict and 16 with no way for the last 300.
- **The boards keep the designer's own placement,** and the designer's board was complete. So each connection with "no way" does have a way in copper.
- What is known about the "no way" cases: nearly all stop at a pad. The smaller margin at round pads opens 26 of 98 on seven boards. On `cynthion`, 8 of 14 are sense pads inside shunt pads.
- **Where open connections stop** (29 boards, three orders): other nets in the way 45 %, no way 30 %, time ended 21 %, other 4 %. Of those with other nets in the way, 91 % stop
  within 1 mm of a pad. Of those with no way, 97 %.
- Which single weaker rule opens a "no way" case (each trial halves one value, a hint only): on `luxdmx` a smaller clearance opens all 69; on `ebaz4205` a smaller via opens 56 of 126;
  on `hw-pdnode-600-pro` a smaller clearance opens all 75.

## Added after the challenges

- **"Keep each pad's last exits free" has a count already** (11 routed boards, one order, 64 blocked pads): at 16 of 64 (25 %), a via of another net took the last via place, and that net had another place. 8 of the 16 are on one
  board with two ball grid arrays; without it 8 of 52 (15 %). In only 6 of 64 does the open connection then find a way. The count looked at vias only, not at tracks.
  At 46 of 64 pads, a place comes back if all nearby connections with a via go.
- **The designers' copper:** the original boards are kept, with all their tracks and vias, so the comparison needs only a script.
- **A stop on a stall exists:** the negotiation ends after 100 rounds (or twice the rounds that the best took, if that is more) without a new best. `zynq-som-pinguz` makes only 56 rounds in its time, so this never acts there.
