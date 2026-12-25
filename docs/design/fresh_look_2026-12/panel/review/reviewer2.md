# Reviewer 2: blind review of lists S, P, T, R, Q

**Overall.** The five lists tell one story from one shared set of toy benches. Five tellings are not five proofs.
Three omissions change the ranking:

1. **Supply nets.** Four lists sell "take the rail out" with 22 of 30 boards against 11. In that test the rail was
   *deleted*, as they admit. Only R reports what happens when its pads are really joined: rail on an inner plane with
   one via for each pad, **12 of 30**; rail routed first and frozen, **1 of 30**.
2. **Price-driven part moves.** Only T reports that a plain portfolio (13 placements, each judged by 6 router rounds)
   ties with it: 1.9 against 2.1 nets left, similar time. Only R gives the equal-time control on the realistic bench:
   annealing plus a restart routes 12 of 30. The fair headline is 18 against 12, not 18 against 11. Unpaired, that is
   p = 0.20 (my sum; the paired data are not given). The drop in conflicts left (2.50 to 1.13) is better evidence.
3. **Restarts.** On the bench nearest to a real board, a restart took the plain placement from 11 to 11 (R only). Over
   the three arms that R reports, it fixed 6 of 55 failures. "Half of the failures" comes from easier benches.

## 1. Scores

| List | Sound | Useful | Best point | Worst fault |
|---|---|---|---|---|
| S | 6 | 6 | Via-size sweep as a one-day measurement before any code | Idea 4 claims to beat "any placement change" from a deleted rail. "One solve, exactly" is wrong when via sites overlap each other |
| P | 5 | 5 | Admits that only the via-site count in idea 4 is new, and that it has no test | "14 of 30 became 18" by restart is quoted without saying that it is the price-moved placement; the plain one gained 0. Still offers "trunk first, then freeze" |
| T | 7 | 7 | Discloses the portfolio tie, and tests price moves against it | Its 65 % covers restarts plus a portfolio seen in one code base on 8 netlists. Keeps the trunk option |
| R | 8 | 7 | Reports the results that hurt its own ideas | Ranks restarts first at 65 % against its own 11-to-11 result. Does not mention the portfolio tie |
| Q | 4 | 5 | Best detail on the cost of the all-at-once rules (vias, transfer between benches) | Two sources do not say what is claimed (below). The title "Route wide supply nets first" is the variant that scored 1 of 30 |

**Source check**

- **Q, wrong:** [InstantGR](https://qqq1357962.github.io/pdf/instantgr.pdf) is cited for "batch only nets whose boxes do
  not overlap". Its contribution is the opposite: it checks exact route segments, so nets with overlapping boxes share
  a batch.
- **Q, wrong paper:** [2401.10703](https://arxiv.org/abs/2401.10703) is about proofs for a logic solver. Escape routing
  is only a benchmark in it. It says that flow is optimal for *one* layer and that several layers are hard because vias
  are wider than tracks. That counts against the "exact flow" of S, T and Q.
- **Q, loose:** [RoutePlacer](https://arxiv.org/abs/2406.02651) uses a trained network in place of a router, not router
  feedback.
- **R, half used:** the [FCCM 2025 paper](https://infoscience.epfl.ch/handle/20.500.14299/247877) does show that
  PathFinder misses known solutions. Its cure is not a restart. It is
  [a better branch order inside each net](https://ecocloud.epfl.ch/2025/10/03/cracking-a-long-standing-weakness-in-a-classic-algorithm/).
  No list mentions this.
- **S, T, R, stretched:** the Monderer and Shapley result is for the average of *all* past moves in a *fixed* game. The
  lists use a 0.5/0.5 fading average with prices that change each round. The theorem does not cover that. (The link
  timed out; I used secondary sources.)
- **Sound:** the [cut theorem](https://people.mpi-inf.mpg.de/~mehlhorn/ftp/HomotopicOneLayerRouting.pdf) (one layer,
  fixed topology), Independence, Cypress, GRADPlace. T's Bayless link blocked me; by its title the paper uses a logic
  solver, not plain flow.

## 2. Distinct ideas

"Chance" is my probability that the idea helps a good existing GPU grid router on real boards.

| Idea | Status | Evidence (0-5) | Chance | Verdict | Why |
|---|---|---|---|---|---|
| Router restarts, longer runs, seeds as a batch | Known, common practice | 3 | 40 % | KEEP as the bar | Cheap and fair as a control. It is not an invention. Weak on the realistic bench |
| Portfolio of placements judged by a short route | Known but underused | 2 | 45 % | TEST CHEAPLY | Simplest way to use the router as a judge. One bench, 8 netlists |
| Router prices move parts by jumps | Known in chips, underused on boards | 2.5 | 35 % | TEST CHEAPLY, only against the portfolio | Two benches and a good prices-off control, but it ties with the simpler method |
| All nets search at once, with damping | Known parts, speed only | 2 | 15 % | DISCARD | Fewer boards with real vias, 2 to 5 times the vias, a different best rule for each bench, never compared with exact-overlap batches |
| Supply nets on a pour or plane before signals | Common knowledge | 1.5 | 35 % (near 0 if already done) | TEST CHEAPLY | Autorouters already have a [fan-out-to-plane pass](https://www.altium.com/documentation/altium-designer/pcb/routing/situs-topological-autorouter). 22 of 30 is an upper limit, not a result |
| Supply trunk routed first, then frozen | Known | 2, against | 5 % | DISCARD | 1 of 30 against 11 |
| One flow assigns pads to via sites | Known for escape, underused for stubs | 0.5 | 15 % | DISCARD for now | Untested. Not exact when neighbouring via sites exclude each other |
| Via-size sweep as a diagnostic | Known but underused | 3 | 60 % that it changes a decision | KEEP | One day, and it says which other ideas can matter |
| Via-site shortage term in the placer | New in this form | 1 | 20 % | Wait for the sweep | Untested. The nearest proxy, extra spacing, hurt on a finite board |
| Gap graph as a predictor of failure | Known (rubber-band routers, TopoR, Altium Situs) | 0.5, mostly against | 8 % | DISCARD | The lists' own data show no full cut where routing fails |
| Test rules (real vias, equal time, equal restarts, signal-off control) | Known but underused | 4 | 80 % | KEEP | The most reliable content in all five lists |

**On "new".** Price-driven part moves have a direct line in chip design. IPR scored every possible destination of a
cell against a live routing (so the Starfish paper says).
[Starfish](https://wfz0755.github.io/CV/archive/2021-ICCAD-Starfish.pdf) moves cells in batches that share no net and reroutes them, which is the "freeze the mates" rule.
[CR&P](https://past.date-conference.com/proceedings-archive/2022/html/0201.html) reports 2 % fewer vias and 0.1 % less
wire. No list cites this line. Those gains are on placements that were already good, so they are a warning about size.

**On what was thrown away.** I agree with nearly all of it. Two entries are stated too firmly:

- *Crossing term in the placer.* It is rejected on toys, but published board results point the other way.
  [NS-Place](https://arxiv.org/pdf/2210.14259) separates nets and reports about 80 % fewer violations plus unrouted nets
  than manual placement, on 14 boards with FreeRouting. [Cypress](https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf)
  uses a crossing term and claims better routability, but shows no routability test of that term alone, and it finds
  NS-Place weak. The question is open.
- *Soft paths.* [DGR](https://wadmes.github.io/cv/raw/DAC24.pdf) and [DiffRouter](https://arxiv.org/abs/2610.33510)
  report gains on GPUs. DGR's resources hold many tracks, and DiffRouter relaxes only a global stage, then repairs.
  The rejection probably holds for fine board grids, not for a coarse first stage.

**The proposed real tests are too weak.** "Fewer open nets on 4 of 5 boards" happens 19 % of the time with no effect at
all. Use 20 or more boards that the router leaves open.

## 3. Shortlist

**1. Find out why real boards fail.** Take shipped boards, keep the human placement, remove the copper,
and route. Such a board has a known legal answer under its own rules, so each open net is the router's fault. Run the
via at 70, 100 and 130 % of its size, and once with supply nets removed. Put each open net in a class: supply, fine-pitch
escape, via room, many-pin net, plain conflict.
*Decides:* a class with 30 % or more of the open nets gets the next work. If the 70 % via closes under 10 % of them, drop
every via-room idea.

**2. The restart bar.** At least 20 open boards. Compare 4 seeds with one run of 4 times the length, at
equal total work.
*Decides:* keep the batch if it finishes 25 % or more of the boards and does at least as well as the long run. Under 10 %,
the failures are structural. Use the winner as the baseline for everything below.

**3. Portfolio first, price moves as the challenger.** Build the portfolio, because it needs
only the existing placer and router. Compare more annealing, the portfolio, and later price moves, at equal time and
equal restarts. Lock connectors, and hold decoupling capacitors, crystals and regulator loops near their chips.
*Decides:* the portfolio stays if it leaves 25 % fewer open nets than annealing. Price moves stay only if they leave a
further 20 % fewer than the portfolio, paired p under 0.05. Otherwise stop there.

**4. Better trees for many-pin nets (from the FCCM paper, in none of the lists).** When a net with 4 or more
pins is rerouted, try 4 branch orders as one batch and keep the cheapest tree. The paper reports 6.4 % less routed wire on
programmable chips. The toy benches used mostly two-pin nets, so they could not see this.
*Decides:* 10 % fewer open nets, or 5 % less copper on those nets with no more vias, at under 1.3 times the run time.

**5. Supply nets off the signal grid, with the pads really joined.** Compare rails as tracks with
rails on a pour, stubs and vias included, on boards that have routed rails. First check whether the router already does
this. If it does, delete this item.
*Decides:* 30 % fewer open *signal* nets, no supply pad left open, no new violations. Look at a flow for the stubs only if
the stubs are what fails.

## 4. What is missing

- **Real boards.** No list names a public set. [PCBWorld](https://arxiv.org/abs/2607.05915) has 679 real boards with KiCad
  rule checks. FreeRouting reaches a clean pass on about 80 % of the small ones and 48 % of the large ones. That gives
  ample open boards and an outside baseline.
- **The right rival for parallel routing.** The incumbent on a GPU is batches of nets that do not touch, checked exactly
  as in InstantGR. The lists compare only with one net at a time.
- **Fine pitch.** Grid finer than the track pitch, pad entry, neck-down, 45-degree tracks, fan-out under dense parts.
  An expert would look here first for open nets. The toys have one cell for each track, so the effect cannot appear.
- **Local push-and-shove.** Moving existing tracks aside to admit one more is the standard finisher in board tools. The
  lists tested only exact windows with frozen ends.
- **Electrical limits on moving parts.** "Unlock everything but the connectors" can win on open nets with a board that
  does not work. No list measures this.
- **Differential pairs, length matching, return paths and plane splits.** None is tested. All of them remove via sites
  and freedom to move parts.
- **Both board sides, and pin or gate swaps.** These are real sources of routing room. Only S names swaps, in passing.
- **Cost at real size.** Price moves need a wavefront for each pin on each of 12 passes. No list estimates this for a
  board with a thousand pins or more.
