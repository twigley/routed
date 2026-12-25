# Commercial routers: what they do, and what is worth taking

Status: design note (reference), 2026-12-24. For developers. A search of outside sources by an AI agent. We ran no router for it, and we did not
open the sources again. The [summary](README.md) has the order of work and what we checked ourselves.

Line numbers are those of commit `558d84f`. "Our data" is `trials/grid_cells/rows_3.jsonl`.

**Main finding.** Two tool families alternate routing with a clean-up of the finished tracks to connect more. We clean up only after the last
retry. This is advice from manuals: we found no published measurement of the gain.

**One family, not four votes.** Specctra, Electra, Proteus and Pulsonix share nearly the same commands and script (inferred). Count them as one source.

How far each source was read: **Text** is the original text, **Page** is a page through a summarising tool, **Search** is a search excerpt only.

## 1. Best sources

| Source | Date, type, licence | Read | Idea for us |
|---|---|---|---|
| [Proteus ARES 7.10 help](https://www.firstpr.com.au/temp/LabCenter/Proteus-PCB-ARES-7.10-help-converted-by-Atop-CHM-to-PDF.pdf) | Undated manual, commercial | Text (router chapter) | Little gain beyond 50 passes. On dense boards, repeat route and clean instead |
| [EAGLE 5 manual](https://www.multi-circuit-boards.eu/fileadmin/user_upload/downloads/EAGLE-Manual_5.pdf) | Undated manual, commercial | Text (router chapter) | Publishes its cost factors for a grid router |
| [Pulsonix router commands](https://pulsonix.com/docs/14.0/Advanced-Router/idh_router_commands) | Version 14, commercial | Page | The full script, and `filter` |
| [Electra commands](https://manual.dexpcb.com/the-electra-do-commands.htm) | Undated, commercial | Page | `filter` unroutes the minimum number of connections |
| [Cadence paper on Specctra, in a lab sheet](https://silo.tips/download/trabajo-practico-de-laboratorio-n-8-diseo-asistido-por-computadora) | Undated | Page | Passes 1 to 5 rip everything, later ones only conflicts. "Gridlocked" wires go if progress is small and over 50 failures remain |
| [Allegro Smart Route note](https://www.yumpu.com/en/document/view/27982476/allegro-pcb-router-application-note-using-smart-route) | Undated, commercial | Page, 1 of 4 pages missing | Generally stops at pass 5 if conflicts fall too slowly |
| [Reagan, Electra techniques](https://www.connecteda.com/doc/Autorouting%20Techniques.pdf) | Undated, on the vendor's site | Text | Short connections outside, long ones on inner layers. He blames poor fan-out for most failures |
| [Altium Situs](https://www.altium.com/documentation/altium-designer/pcb/routing/situs-topological-autorouter) | Current, commercial | Page | 14 named passes, and a setup report before routing |
| [Altium ActiveRoute](https://www.altium.com/documentation/altium-designer/pcb/routing/activeroute) | Current, commercial | Page | Adds no vias. Needs finished fan-outs |
| [Siemens, spread pass](https://blogs.sw.siemens.com/electronic-systems-design/2014/06/23/pcb-and-routing-solutions-spreading-and-centering-traces/) | 2014, vendor blog | Page | Spread only after everything is connected |
| [Quilter, Project Speedrun](https://www.quilter.ai/blog/compiling-an-ai-designed-computer) | Undated, vendor | Page | 98.4 % and 98.7 % complete, plus 12 and 26.5 hours of clean-up by hand |
| [Quilter, pairs](https://docs.quilter.ai/physics-constraints/differential-pairs) | Current, vendor | Page | Reports the longest uncoupled length (gap more than 10 % off) |
| [DeepPCB benchmark](https://deeppcb.com/pcb-autorouter-benchmark-2026/) | 2026, vendor's own data | Page | 4 layers, 201 to 500 connections: 72 % of boards reach 95 % |
| [Koppar benchmark](https://koppar.ai/benchmarks/) | 2026-12-04, by a competitor. [Test code](https://github.com/Koppar-AI/autorouter-bench) MIT | Page | Six routers, KiCad as judge, 1,200 s |
| [Zap! readme](https://github.com/mutual-solutions/zap-mcp) | 2026. Client MIT, service closed | Page | Check before routing. Counts open supply, ground, clock and reset nets apart |
| [Adventures in Autorouting](https://wp.josh.com/2017/10/23/adventures-in-autorouting/) | 2017, independent user | Page | One board. Open nets: TopoR 0, DipTrace 2, Electra 4 after tuning, FreeRouting many |

**The common script** (Proteus and Pulsonix print the same one): `bus diagonal`, `fanout 5`, `route 20`, `clean 2`, `route 25 16`, `clean 2`, `filter 5`, `recorner diagonal`. The 16 starts the second phase at the cost level of pass 16.

**Prices and limits**
- **DeepPCB:** $30 an hour, up to 8 layers and 1,200 connections (search, from competitors' pages).
- **Quilter:** free for small users, else priced by pins (page, from a competitor).
- **Zuken's machine-learning router:** from $64,000 a year (search, 2023).
- **Zap!:** free trial up to 300 pads.
- **Koppar:** no account needed up to 300 connections.

## 2. Techniques worth taking

### A. Clean up between negotiations, not only at the end

- **How it works:** after a routing phase, re-route every net with a high via cost and the highest price for conflicts. Then negotiate again from a high cost level.
- **Evidence:** Proteus advises more repeats, not more passes, on dense boards. EAGLE is a separate product. It says that re-routing tracks one at a time can connect more, because it frees paths.
- **Our own data:** in the [retry trial](../trials/retry_order/README.md), plain retries cut open connections from 178 to 111 (my sum of its table). It used only 5 rounds for each negotiation.
- **Helps:** struggle 1.
- **Have we got it? In part.** `_run` in `copperway/router/route.py` retries only the open connections. `_straighten`, `_improve` and `_unvia` run after the last retry, and nothing tries the open connections again after them. No retry starts after half the budget (`RETRY_BEFORE`), so dense boards may never get one.
- **Fit:** good. The hard single re-route already exists in `_unvia`.
- **Cheapest test:** add a variant `clean` to `docs/design/trials/retry_order/trial.py`. Before each retry, re-route every connection alone with 3 times the via cost. That trial counts rounds, so it runs on the CPU. If it wins, test an earlier end of the first negotiation on the GPU.

### B. Remove the fewest connections, not both sides of each conflict

- **How it works:** `filter` unroutes the smallest set of connections that clears all conflicts. The rest stay.
- **Evidence:** Electra and Proteus describe it as the minimum number (one family). No measurements.
- **Helps:** struggle 1, above all boards where legalisation runs out of time.
- **Have we got it? No.** Legalisation clears every connection in conflict, then routes them one by one. The dense board study notes this, but does not propose this fix. It fits before its "group repair with undo".
- **Fit:** easy. Build a graph of who conflicts with whom, then remove the worst one until none is left. A greedy choice is enough.
- **Cheapest test:** save the state when negotiation ends on 3 dense boards. Count the connections in conflict against the size of the greedy set. If the set is not clearly smaller, stop there.

### C. Make the area around fine-pitch pads dearer from round 0

- **How it works:** EAGLE marks good and bad areas around surface-mount pads (`cfSmdImpact`), so tracks leave pads straight. It suggests a higher value for densely populated boards.
- **Evidence:** one manual, no measurement. The need is measured: 760 of our 831 `congestion` and `ripped` connections with a known place stop at a pad ([summary](README.md)).
- **Helps:** struggles 1 and 2.
- **Have we got it? No.** `_costs` has history, present cost, width and layer factors, but nothing for pads.
- **Fit:** very good. Start the history map `self.hist` with a small value near fine-pitch pads instead of zero. The kernels need no change. Every path to a pad pays it too, so it should mostly deter passing tracks. It does not price vias.
- **Cheapest test:** two values against zero, on 4 dense boards with 3 orders.

### D. Report unreachable pads before routing

- **How it works:** Situs lists unroutable pads in its setup report. EAGLE prints `Unreachable SMD at x y` at the start. Zap! checks in seconds without routing.
- **Evidence:** three separate vendors.
- **Helps:** struggle 2, and the user's time. 30 % of our open connections are `no_way`, 97 % of them at a pad. This does not depend on the routing.
- **Have we got it? In part.** `why.py` proves it, but only after the board is written. `docs/design/trials/escape/static.py` does it without routing.
- **Fit:** no search change. The full check took 59 s for 1,426 connections on a CPU, so begin with the 1.5 mm box around each pad.
- **Cheapest test:** time that first box on 5 boards, and compare it with the final `no_way` list.

### E. Pack tracks while routing, spread them afterwards (weakest)

- **How it works:** EAGLE advises strong hugging of parallel tracks while routing and weak hugging afterwards. Altium has a slow Hug pass to free space, then Spread.
- **Evidence:** two separate manuals, no measurement.
- **Against it:** a comment in `_straighten` says that a preference for straight runs during negotiation left connections open. An outside review also disliked tracks that hug.
- **Have we got it? No.** Spreading is an open item in `GAPS.md`.
- **Cheapest test:** use it only as a tie-break between equal paths. Try it after A to C.

## 3. Where sources agree, and where they contradict us

**They agree, and so do we**
- Allow conflicts first, then raise their cost (Specctra family, and Altium's "Globally Optimised Main").
- Cheap vias while routing, dear vias in the clean-up (EAGLE). Our own test of a higher via cost lost about 15 connections (`docs/history/THREAD_FOLLOWUPS_PLAN.md`).
- Good placement and rules matter most (Altium, Reagan).
- No source I read promises to finish every board. EasyEDA's own target is 90 %.

**They contradict us**
- **Layer directions.** Altium, EAGLE and the Specctra family use a preferred direction for each layer. We have none. The evidence is mixed: TopoR has none either, and EAGLE says small boards with mainly surface-mount parts route best without one. If you try it, use a soft cost on boards with 4 or more layers.
- **Long negotiations.** Proteus sees little gain beyond 50 passes. We wait at least 100 rounds without a new best (`PATIENCE`). The Cadence paper does say that large boards can need 100 or more.

**Mixed**
- **Fan-out.** Proteus advises against it on two layers, and Pulsonix calls it optional. Reagan blames poor fan-out for most failures, and Quilter's hard board began with a partial fan-out made by a person. None of this is a measurement against our [escape trial](../trials/escape/README.md).
- **Pours.** Altium and EasyEDA add ground copper after routing. EAGLE defines pours first and makes their layer dearer, as we do.
- **Pairs.** Situs tells users to route and lock pairs by hand first. Quilter's measure supports our pair study: report the longest uncoupled length, not a share.
- **Variation.** EAGLE computes up to about 22 variants, and Quilter offers several candidates. Our data shows only 8 % fewer open connections for three times the compute (`NEIGHBOURING_FIELDS.md`).

**An outside yardstick.** Koppar reports 100 % and no added errors on its 8 boards (up to 997 connections, 4 layers, up to 1,082 s). It is the vendor's own test, and planes are not scored. TraceMaker (GPL-3.0-or-later, also uses CUDA) fully connected 4 of the 8, with fewer vias on every 4-layer board. Before anyone runs these boards, a person who may read our held-out list must check for overlap.

## 4. Dead ends

**No use to us**
- Zuken's router and Allegro X AI: no technical detail, and no independent test found.
- Siemens sketch routing: "10X to 40X" has no data. A person must draw each path.
- Quilter's 1,200-pin case study: the page now says its records are missing and calls itself a planning guide.
- The `squeeze` cost: the manuals disagree on its meaning, and two advise against changing it.
- Quilter's test of a language model in Altium: one unusable board after 62 hours.

**Could not open**
- Cadence Community, Eng-Tips, EDAboard, the Autodesk forum and the OrCAD Layout guide refuse automated reading. So professional users' reports are thin here: mostly search excerpts.
- The MicroSim Specctra manual has a chapter "Evaluating and Correcting Poor Progress". Its server failed twice. **Best one to open by hand:** https://nanopdf.com/download/microsim-pcboards-autorouter_pdf
- A PADS training file on Specctra (certificate error), and the Expedition guide on Scribd (only the header loads).
- Pfeil's book "BGA Breakouts and Routing" is for sale only.

**Not searched:** the web search limit for this session ran out. DipTrace's manual, Cadence's newer articles and how Koppar works inside are still open. I found no useful detail on the PADS and Xpedition pass lists.
