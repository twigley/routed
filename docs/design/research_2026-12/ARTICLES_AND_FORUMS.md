# Articles, forums and practitioners: techniques and needs

Status: design note (reference), 2026-12-24. For developers. A search of outside sources by an AI agent. We ran no router for it, and we did not
open the sources again. The [summary](README.md) has the order of work and what we checked ourselves.

Line numbers are those of commit `558d84f`. "Our data" is `trials/grid_cells/rows_3.jsonl`.

"Full" means that the whole page was read through a summarising tool. "Raw" means the extracted text. Reddit and Stack Exchange were blocked.

## 1. Best sources

| Source | Date, type, licence | Read | Idea for us |
|---|---|---|---|
| [ACORN paper](https://danboyne.github.io/ACORN/theory/Acorn_paper.31Jan2025.pdf) | Jan 2025, author paper; licence not seen | Raw, most | Breaks a stall by changing the conflict price of 1 to 3 nets for one round |
| [Trouting](https://github.com/TommyHolt/trouting) and [forum thread](https://forum.kicad.info/t/trouting-a-new-autorouter-plugin-for-kicad-9-and-10-looking-for-testers/72457) | Nov-Dec 2026, KiCad plugin, MIT | Full, docs | Suggests part moves and proves each one by routing |
| [RP569 build log](https://hackaday.io/project/207169/logs) | Oct 2026 | Full | 421 open links to 0: what helped at each step |
| [GridLess article](https://raw.githubusercontent.com/bat654321/GridLess/main/docs/articles/gridless.en.md) | Oct-Nov 2026, MIT | Full, docs | "DRC-clean is not the goal": each visual complaint became a rule |
| [13 things before building an autorouter](https://blog.autorouting.com/p/13-things-i-would-have-told-myself) | Mar 2025 | Full | Animate the search; estimate where failure is likely |
| [Hacker News on that post](https://news.ycombinator.com/item?id=43499992) | Mar 2025 | Full | Needs: chunks with review, planes, buses |
| [Feranec, layout step by step](https://fedevel.com/blog/advanced-pcb-layout-step-by-step) | Apr 2013 | Full | An expert's order of work |
| [TI escape guide, AM64x](https://ti.com/document-viewer/lit/html/SPRUIY5A/GUID-280C751C-BE9C-4045-9284-A7EFCE4346BB) | 2021, chip maker | 2 sections | A ranked list of interfaces |
| [Pfeil, fanout patterns](https://pcdandf.com/pcdesign/index.php/2008-archive-articles/3555-fanout-patterns-parts-1-2-3-and-4) | 2008 | Full | Vias in lines open channels |
| [Pfeil, routing then and now](https://www.electronicdesign.com/what-s-difference-between/what-s-difference-pcb-routing-then-and-now) | Sep 2014 | Full | Experts ignore layer direction and avoid vias |
| [Olney, why autorouters don't work](https://www.icd.com.au/articles/Autorouters_PCBD-Nov2015.pdf) | 2015 | Raw, all | Too many rules stop a router; control it |
| [Jones, PCB tutorial](http://www.alternatezone.com/electronics/files/PCBDesignTutorialRevA.pdf) | 2004 | Raw, parts | Good for small areas and for the last connection |
| EEVblog [975](https://www.eevblog.com/forum/blog/eevblog-975-human-vs-autorouter/msg1146674/) and [1535](https://www.eevblog.com/forum/blog/eevblog-1535-deeppcb-ai-autorouting-tested!/msg4786184/) | 2017; second not dated | One page each | What people point at in a picture |
| [Carlson, embedded Linux](https://jaycarlson.net/embedded-linux/) | Not noted | Full | Ball rows per layer |

## 2. Techniques worth taking

### A. Suggest a part move, and prove it by routing (struggle 1)

- **How it works:** take the parts near an open connection. Turn them, or shift them 0.5 to 2 mm. Rank the moves by the ratsnest. Route the board with the best ones, and show only moves that leave fewer connections open.
- **Evidence:** Trouting ships this, but gives no success rate. In the RP569 log, moving parts out of a corridor cut 21 open links to 16. About nine voices use an autorouter mainly to test a placement.
- **Have it?** No. The user guide only says "Move the parts apart". The tool must not move parts that the user placed (`V5_DECISION.md`), so this is a suggestion only.
- **GPU fit:** good. Our stop places and reasons (`why.py`) give the candidates. The CPU way check can filter `no_way` cases first.
- **Cheapest test:** the 15 boards that miss only 1 to 3 connections (`ASSESSMENT.md`), three candidate moves each. This is 45 runs, under 4 hours. **Pass:** 5 boards become complete with one move.
- **Next step:** report swaps of equal pins. Several EEVblog posters, Olney and the RP569 author ask for pin swaps or gained from them. Our docs do not mention them.

### B. Support "critical nets by hand, then the rest" fully

- **How it works:** the user routes pairs, crystals and power, and locks them. The router does the rest, or only named nets or one area.
- **Evidence:** this is the most common reason to accept a router (table below).
- **Have it?** Partly. `--keep-tracks` exists. New tracks cannot join the middle of a kept track, and pours do not count as connections (`LIMITATIONS.md`). I found no option for "only these nets".
- **GPU fit:** kept copper is already a fixed obstacle. "Only these nets" is a filter on the job list.
- **Cheapest test:** use the method of `trials/escape`. Keep the designer's pairs, crystal nets and wide power on 10 boards and route the rest. Compare open connections and errors with a full route.

### C. Keep the nets of a bus together

- **How it works:** one net leads. The others pay less beside their neighbour, as our pair search does.
- **Evidence:** seven voices name scattered related nets as a fault. An example is ["routing related signals together"](https://news.ycombinator.com/item?id=32395610). Nobody measured a gain in completion.
- **Have it?** No. `M11_REVIEW2.md` saw "scattering parallel buses", but `GAPS.md` does not list it. `quality.py` measures only bus skew.
- **GPU fit:** the cost band exists for pairs (`_costs`). It is not in the fast kernel.
- **Danger:** the pair trial lost connections on `machdyne-werkzeug`.
- **Cheapest test, no routing:** on saved boards, measure the share of bus length with a bus neighbour beside it, for the designer and for us. Build it only if ours is below half on most boards.

### D. Treat the last conflicts differently (struggles 1 and 5, weak evidence)

- **How it works, ACORN:** for one round, 1 to 3 nets in conflict get a price between 2 % and about 5 times the normal one. It also swaps start and end.
- **How it works, Altium Situs:** its [Completion pass](https://www.altium.com/documentation/altium-designer/pcb/routing/situs-topological-autorouter) makes vias cheaper for difficult connections.
- **Evidence:** ACORN found legal results on synthetic 356-net cases, but only after hours. It has no test of the shake alone. Altium only describes its pass. `NEIGHBOURING_FIELDS.md` cites a study where random weights were mostly worse.
- **Have it?** Partly. We change the tie-break when a few conflicts stay stuck (`NUDGE_MAX` in `route.py`).
- **GPU fit:** one number per job. The kernel must accept it.
- **Cheapest test:** two arms in `trials/retry_order/trial.py`: the shake, and half the via cost for open connections only. Same rule as that trial.

## 3. How experts route a dense board, as rules

1. Fix the layer stack, and keep one unbroken ground plane.
2. Reserve space for power copper and decoupling before the middle and low priority nets (TI).
3. Route by rank. TI's baseline: PCIe/USB3, DDR, USB2/OSPI, power, RGMII/QSPI, eMMC and clocks, then slow buses, then GPIO.
4. "Do all the fanouts in the way of the bus" before the bus (Feranec).
5. **Ball grids:** at 0.8 mm pitch, the outer two rows leave on the part's layer and the next two on another layer (Carlson). Angle the vias in four quadrants. This opens a centre row and column for two or three more routes per layer (Pfeil).
6. Route long and wide buses as groups, then local connections, then single nets (Feranec).
7. **To free a blocked area:** move parts out of the corridor, swap pins, shift vias into line, or narrow the track at the pad.
8. Tidy up last.

**They disagree on short connections.** Feranec does local connections late. GridLess does knots of short ones first.

## 4. Needs: why designers refuse or accept

This is my rough count of distinct people and articles, from about 15 threads and 10 articles. One voice can count more than once. Most come from Hacker News and EEVblog, so the sample is not neutral. I coded many voices from summaries, so read each number as plus or minus a third.

| Reason to refuse or limit | Voices | Example |
|---|---|---|
| Looks wrong: detours, vias, uneven, no pattern | ~27 | ["looped three times round the board"](https://news.ycombinator.com/item?id=43499992) |
| Ignores electrical needs: planes, return path, power, fast nets | ~25 | "two layers of spaghetti", no planes (same thread) |
| Placement and pins are the real problem | ~23 | ["current autorouters start too late in the process"](https://www.eevblog.com/forum/blog/eevblog-975-human-vs-autorouter/msg1146674/) |
| Set-up and clean-up take longer than hand work | ~14 | ["spending MORE time cleaning up DRC errors"](https://forum.kicad.info/t/for-those-that-are-considering-an-autorouter-a-couple-examples-to-consider/28271) |
| No control: want a chunk, a net group, a review | ~14 | "a little chunk of the design at a time" ([Hacker News](https://news.ycombinator.com/item?id=43499992)) |
| Related nets not together | ~7 | "lack of consistency in routing between similar pins" (KiCad thread above) |
| Does not finish | ~7 | ["Not completing the job is a fail"](https://www.eevblog.com/forum/blog/eevblog-1535-deeppcb-ai-autorouting-tested!/msg4786184/) |

| Reason to accept | Voices |
|---|---|
| Critical nets by hand, the rest by router | ~16 |
| A test of the placement or the layer count | ~9 |

**What they check first.** No source gives a tested order. My inference from the complaints: is it finished, is the ground plane whole, how do the critical nets run, are power tracks wide, and are there silly detours or via chains.

**Where our goals do not match**

- **Result words.** `connected`, `router_clean` and `board_clean` count open items and errors only. `quality.py` measures reference cover and `geometry.py` the five worst detours, but neither affects the result word. `GAPS.md` still lists sliced ground pours as open.
- **Completion on the densest boards** is a main research target. Few voices refuse a router for that reason. Many would not give it such boards at all. Commercial routers often finish, which may hide the reason. My inference: closing the 15 near-complete boards is worth more to users than going from 60 to 40 open.
- **Hand-routed critical nets first** is the accepted way to work. Our limitations page says we tested it on two small boards. The assessment adds eight boards with kept copper.
- **Looks** are not in the list of gaps, except spreading tracks.

## 5. Agreement and contradiction

**Several sources agree**

- **Placement decides.** This includes makers of routers.
- **Ground goes to the pour by a via at each pad, not from pad to pad.** Trouting does this. The RP569 author had to script it. [Another user](https://tinycomputers.io/posts/the-mathematics-of-pcb-trace-routing.html) of Freerouting (GPL) stayed at 5 to 6 open ground connections. This supports idea 7 in the research README.
- **Hidden rule changes destroy trust.** In the RP569 log, "13 unrouted" hid 172 clearance errors. Our refusal to do that is right.
- **Negotiation is common practice.** Altium's "Globally Optimised Main" pass also ignores conflicts first, then raises their cost.

**They contradict us, or each other**

- **Different set-ups.** Trouting runs 12 with different via and plane costs and keeps the best. We run one. Only changing the order gives us little: best of three has 569 open against a mean of 622 (29 boards, new grid, `rows_3.jsonl`). That is 9 % for three times the work.
- **Layer directions.** Altium recommends them. Pfeil says manual designers dropped them. So there is no clear reason to add them.
- **Packing tracks.** Altium's Hug pass packs tracks to free space. Users dislike tracks at minimum distance where there is room. Packing during negotiation lost connections for us (comment in `_straighten`).
- **"Grid routers stop at 50 to 100 traces"** ([tscircuit](https://blog.autorouting.com/p/hypergraph-autorouting), author's claim). Our results disprove it: `hw-pdnode-600-pro-pdnode-mini-100` had 1 of 1302 open in a saved run.
- **Vias in lines** gave Pfeil 24 % more escapes, but with blind vias. Our escape trial suggests a small gain with through vias.

## 6. Dead ends and sources not opened

- **Blocked for the fetch tool:** Reddit and Stack Exchange. My counts have neither.
- **Errors:** Cadence blogs ("Contrary routing schemes", "Layout strategies when using a PCB autorouter"), Hackster's two-layer tips, and "6 ways to check PCB design quality".
- **Pfeil's book "BGA Breakouts and Routing":** one copy came back empty, the other refused. It is the best unread source.
- **Chavez, "Why I finally embraced autorouting":** only the preview is on the web page.
- **Talks:** one search found only the FOSDEM 2015 talk on KiCad's push and shove. I found no text of KiCon talks. I did not search Lobsters.
- **Little value for us:** Salewski's router (unfinished, no layer choice), Topola (no developer notes found), general "top 10 tips" pages, and vendor claims from Quilter and DeepPCB without independent data.
- **Patents:** I found none that clearly limits A to D. I did not search for them.
