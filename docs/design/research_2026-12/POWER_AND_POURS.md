# Power nets, wide tracks and copper pours

Status: design note (reference), 2026-12-24. For developers. This is a study of our code, our stored results and outside sources. We ran no
router for it. The [summary](README.md) has the corrections, the order of work and what we checked ourselves.

Line numbers are those of commit `558d84f`. The pass limits of the tests are proposals: fix them before the first run.

Labels: **[M]** measured in our data, **[S]** stated by a source, **[I]** inferred.

## 1. Diagnosis

**Widths: two kinds of power net.**
- **Net class or rules-file width:** this is a hard limit inside the search, also in the compiled kernel (`route.py:1006-1016`, `kernels.cu:270-306`). Such a net may narrow only near its own pads (`route.py:505`).
- **Supply nets found by name:** these get late width. They want 0.5 to 1 mm (`route.py:291-296`), but the search only prefers room beside fixed obstacles (`:1023`). `_fatten` (`:694`) runs only if time is left, and `_widen` runs last (`:1737`).
- Routing supplies wide from the start was tried. `hackrf` went from 3 to 6 open **[M, M10_REVIEW]**.

**A fault in the wide limit.** Room for a wide net grows as a square (`_wide_ok` `:499`, `_box_max` `:162`, `kernels.cu:277-293`, `why.py:388`). The footprints that other nets see are round (`:827`).
- Beside a 45-degree edge, the search therefore asks for too much room. My calculation, at a 0.0775 mm cell and a 0.25 mm base track:

| Wide track | Excess on each side |
|---|---|
| 0.5 mm | up to 0.09 mm |
| 1.0 mm | up to 0.17 mm |
| 1.25 mm | up to 0.27 mm |

- Six connections on `ukmarsbot-mainboard`, `espion` and `olimex-rp2350-pico2-xxl` fit only below their class width **[M, SMALL_BOARD_FAILURES]**. The square may cause some of them **[I]**.

**Pours.**
- Only inner pours that cover at least 40 % of the board count as connections (`board.py:1162`). Each surface pad gets a via, and islands are repaired (`route.py:2359-2431`). The main islands of two planes count as joined without proof (`:2389-2391`).
- A net with an outer pour gets a full set of tracks (`:263`). On 10 sample two-layer boards, 163 of 495 planned connections (33 %) belong to nets with a large outer pour **[M]**.
- Outside the held-out sets, 86 of 101 two-layer boards have a zone on an outer layer. That count includes teardrops **[M]**.
- KiCad's fill decides only at the end (`repair`, `:2892`).

**Two defects in reading existing copper.**
- **Teardrops.** KiCad stores them as small zones. `write` removes tracks and vias but keeps every zone (`:2954`), and `load` reads teardrops as pours (`board.py:835`). The keyboard board has 518 of them. 17 of 191 boards have 60 or more zones **[M]**. Old teardrops can cut the ground pour and its spokes **[I]**.
- **Drawn copper.** Pads joined by a drawn shape of their own net still get tracks. On the keyboard board this is 32 of 379 planned connections, counted without its locked tracks **[M]**.

**`pocketmage-v36-keyboard`.** Pours are not the main cause.
- SW2 and SW8 have a drawn contact ring with no net. All four `row2` pads lie completely under it **[M, from the file]**.
- KiCad reports any track that crosses such copper (table in OPEN_REASONS), so no legal track or via exists **[I]**.
- The errors are 8 mask bridges, 6 clearance, 2 shorts and 2 starved thermals **[M]**. OPEN_REASONS places the remaining errors at these rings and at the spokes of U5. The study did not see KiCad's own list.
- The designer's board had 37 violations of this kind **[M, M10_REPORT]**. We count every error on our own track, even where the designer had the same one (`route.py:3102`).
- **Advice:** name these pads before routing, count these errors apart, and tell the user to make the ring part of the pad or a net tie.

## 2. What others do

- **Several widths.** Lee-type routers mark a set of cells as wide as the track, which costs time. Older power routers route at a standard width and widen later, which can cause rule errors ([Adler and Barke, DATE 2000](https://past.date-conference.com/proceedings-archive/2000/DATE00/pdffiles/06c_3.pdf)) **[S]**. That is our method for named supplies. Exact distance maps on a GPU exist ([PBA](https://www.comp.nus.edu.sg/~tants/pba_files/pba.pdf), search summary only).
- **Order.** The same paper says power routers usually work before the signals **[S]**. I found no measured net order by width for PCBs.
- **Power shapes.** [SPROUT](https://hajim.rochester.edu/ece/sites/friedman/papers/TCAD_SPROUT_22.pdf) takes the free area of a net, finds a first path, and adds copper where the current is highest **[S]**.
- **Pours.** Altium prefers pours after routing, unless they are needed earlier ([Situs](https://www.altium.com/documentation/altium-designer/pcb/routing/situs-topological-autorouter)) **[S]**. Freerouting users report planes cut into pieces, with DRC errors ([issue 152](https://www.github.com/freerouting/freerouting/issues/152)) **[S]**.
- **KiCad limits on a pour as a connection** ([manual](https://docs.kicad.org/10.0/en/pcbnew/pcbnew.html)) **[S]**:
  - The highest priority fills first. Lower zones keep clearance to it.
  - The larger clearance wins, and the minimum width limits necks.
  - Isolated islands can be removed.
  - A pad with too few thermal spokes is an error.
- **IPC-2221** is `I = k · dT^0.44 · A^0.725`, with k halved for inner layers (`ipc2221.py`). The inner chart did not come from tests of inner tracks. Tests for IPC-2152 found inner tracks slightly cooler than outer ones ([PCD&F](https://pcdandf.com/pcdesign/index.php/2009-archive-articles/5305-the-new-ipc-2152)) **[S]**. IPC-2152's main charts cover both together ([contents list](https://www.electronics.org/TOC/IPC-2152.pdf)) **[S]**.
- **Our rule for a given current** sizes every layer as an inner one (`rules_file.py:223`). 3 A then needs 3.56 mm, not 1.37 mm (35 µm copper, 10 °C). This is probably too strict **[I]**. Check it against the IPC-2152 charts before a change.
- **No current given.** Quilter assumes 200 mA below 3 V and 500 mA above, and flags track that heats by more than 20 °C ([documentation](https://docs.quilter.ai/physics-constraints/power-nets)) **[S]**.

**What we should promise:** no current rating, only the narrowest place of each supply net, its position, and what IPC-2221 allows there. Our formula at 10 °C gives:

| Place | Current |
|---|---|
| 0.2 mm, outer, 35 µm | 0.74 A |
| 0.5 mm, outer, 35 µm | 1.45 A |
| 0.5 mm, inner, 17.5 µm | 0.44 A |

A via with a 0.3 mm hole and a 20 µm wall has the copper of a 0.57 mm outer track. Our width check looks at tracks only (`si_rules.py:297`).

## 3. Proposals

**1. Read existing copper as what it is.**
- **Change:** drop teardrop zones in `load` and `write`. Give pads under one drawn shape of their net one group; `_mst` already accepts groups.
- **Why:** both facts are certain, and KiCad counts such pads as connected **[M, OPEN_REASONS]**.
- **Effort:** small, about a day with tests.
- **Danger:** a user can miss the teardrops, so say that they were removed. Locked tracks may need theirs.
- **Test a (no routing):** take five saved routed boards with many teardrops, such as `olimex-esp32-poe2`, `blackmacro-hardware` and `trimixxx`. Remove the teardrops, refill and check.
  - **Pass:** starved pads plus open connections fall in total, and no board rises. Otherwise it is only tidying.
- **Test b:** route the keyboard board in three orders.
  - **Pass:** mean open falls from 11 to 9 or less, with no new errors.

**2. Round room for wide nets.**
- **Change:** replace the square with a disc in `_wide_ok`, in the `must` and `_room` paths, in `why.py`, and in the two kernel loops. Keep a proven margin of about 0.7 cell. A true distance map can follow.
- **Why:** the square is stricter than our own footprints. The gain is legal room for each class width of about 0.8 mm or more, and for late widening.
- **Effort:** small to medium. It needs a new core build and new stored test stages.
- **Danger:** a margin that is too small gives clearance errors. Prove it with exact geometry first.
- **Test (seconds to minutes per board, no routing):** change `wide_ok` in `why.py` only, and repeat the no-way count on the three boards above.
  - **Pass:** at least 2 of the 6 connections open.
  - **If it fails:** compute `_room` once on five saved boards. Drop the idea if the narrow supply length falls by less than 10 %.

**3. Let a large outer ground pour carry ground.**
- **Change:** keep these connections out of the negotiation. When the signals are legal, compute the pour islands on all layers (extend `_islands`), join pads, vias and islands, and route only between separate pieces, as `rejoin.py` does. Count a pad only with enough spokes.
- **Why:** it removes up to a third of the connections on common two-layer boards.
- **Effort:** large, one to two weeks for a person.
- **Main danger:** late ground pads find no room, or the return path gets worse.
- **Difference from what failed:** a last step that removed such tracks changed nothing on two boards. By then the signals had already lost the room **[I]**.
- **Test (no routing):** on 10 saved two-layer development boards, delete only the ground tracks, refill, and count the pieces.
  - **Pass:** the pour joins at least 80 % of the ground pads (median), with at most 5 pieces left per board. Otherwise drop it.
  - **Then a routing trial:** three orders on congested boards. Open connections must fall by 10 %, with no new errors.

The pass limits are my choice.

## 4. Rejected

- Named supplies wide from the start, a cost on one side when both outer layers have a pour, a plane cost of 6, and planes that we add: all tried, with no clear gain.
- One full obstacle map per width: too much memory. A disc or a distance map does the same.
- Making power shapes as SPROUT does: it needs currents and changes the design.
- A default current like Quilter's as a hard rule: it is a guess presented as a fact.

## 5. Not found out

- How many open connections are supply or ground nets. The stored rows have no net names.
- Whether `kicad-cli` renews old teardrops when it refills. (Answered later: it does. See the [summary](README.md#what-we-checked).)
- How many corpus boards have teardrops or drawn power copper. The 60-zone count is only an indicator.
- The values in the IPC-2152 charts, which are paid content.
- How TopoR, Specctra and DeepPCB treat pours. I found no usable documentation.
