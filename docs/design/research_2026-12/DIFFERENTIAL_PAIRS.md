# Differential pairs and length matching

Status: design note (reference), 2026-12-24. For developers. This is a study of our code, our stored results and outside sources. We ran no
router for it. The [summary](README.md) has the corrections, the order of work and what we checked ourselves.

Line numbers are those of commit `558d84f`. The pass limits of the tests are proposals: fix them before the first run.

Labels: **[M]** measured in our data, **[C]** read in our code, **[S]** stated by a source, **[I]** inferred. "R" is `copperway/router/route.py`.

## 1. Diagnosis

**The steps now [C]**
1. **Search (R:1525-1542).** Each half is routed alone on the empty board, with no bonus for its partner. Then N follows P: cells up to 2 beside P cost half (R:1026-1038).
2. **Room (R:1838-1878).** If less than 0.9 is coupled, one half searches again with room on *both* sides. For 0.15 mm track and gap that is a corridor of about 0.93 mm. The pair needs 0.45 mm.
3. **Hold.** Other nets negotiate around the pairs.
4. **Release (R:1644-1666).** A connection with no legal way empties the lock list, then rips what blocks it.
5. **After the search (R:1720-1736).** Couple again, tune pairs, tune groups. The other clean-up passes skip pairs, so they are not a main cause.

**Where coupling gets lost**
- **Mostly in the first search, not in the release [I, from M].**
  - The three orders of the grid trial shuffle only the other nets (`scripts\compare_versions.py:173-179`).
  - Five of the seven boards report the same number of pairs in every order, 16 pairs in all. 12 of them keep the same share within 0.03, and their mean is 0.29.
  - `tzarc-ghoul` (0.00) and `esp32-c3-iot-sensor-board` (0.27) connect fully in every run.
  - An earlier note measured 17 % on empty boards, before the class width fix.
- **Good results are thrown away.** Two of the coupling steps keep a better coupled pair only if its lengths also match within 0.1 mm (R:1805, 1830). USB 2.0 allows about 1.1 to 1.27 mm. The plain follow step has the opposite fault: it checks cost, not coupling (R:1884, 1932).
- **Release is cruder than described [C].**
  - `_blockers` never looks at the lock, and the soft path pays nothing extra to cross a pair.
  - The lock goes *before* the soft search, so a connection with no way at all also releases every pair. Three of the seven boards have such connections (25, 9 and 1) [M].
  - A ripped half is routed again without the partner bonus (R:1648).
- **Time** explains little: only `zynq-som-pinguz` passed 300 s in all three runs, and `hw-pdnode-600-pro` in one [M].
- **Tuning.** Bumps go on the longest straight run, which is often the coupled part. Group tuning bends each half of a pair separately (R:2049-2080). No space is reserved for bumps.

**The measure has faults [C] (R:2440-2453)**
- Its window is the gap plus **two grid cells**. The new grid has larger cells, so the same copper can score higher. Part of the rise from 24 % to 30 % may be this.
- If the class gap is smaller than the clearance, the router keeps the clearance but the measure still expects the gap. The share can then be near 0 by construction.
- It samples one half only, and counts connector loops and side branches.

**Vias.** Group tuning counts them as 0. Our check counts the full 1.6 mm for each via (`copperway\verify\si_rules.py:95-101, 284`). KiCad's length tuner counts only the part between the layers used [S]. So some of the 6.7 mm on `fpga_bga_6layer` may be our check's error [I].

## 2. What others do

**Search**
- **One wide object:** a chip design flow routes each pair as one "fat" wire, then splits it ([paper](https://arxiv.org/pdf/0710.4806)). Google Patents lists the related [patent](https://patents.google.com/patent/US8324937B2/en) as expired.
- **Centreline, then offset:** [KiCadRoutingTools](https://github.com/drandyhaas/KiCadRoutingTools/blob/main/docs/differential-pairs.md) (MIT) does this, with paired vias, a set-back from the pads and via length from the stackup. It routes pairs under about 3 mm as single tracks.
- **Merging points at the pads, then parallel:** [Lin et al. 2021](https://dl.acm.org/doi/pdf/10.1145/3394885.3431568) (search excerpt only) and an expired [Mentor patent](https://patents.google.com/patent/US6077309A/en).
- **Warning:** real pairs are often not strictly parallel, so treating them as one wide track breaks down in tuning ([Fang et al.](https://arxiv.org/html/2407.19195v1)). That paper also assigns meander space with a linear program.

**How tools measure it**
- [KiCad](https://docs.kicad.org/9.0/en/pcbnew/pcbnew.html): maximum uncoupled length in mm.
- [Altium](https://altium.com/documentation/altium-designer/pcb-routing-rule-differential-pairs-routing): the same.
- Allegro: a cumulative uncoupled length, which can ignore the part at the pins (forum excerpt only).

**What guides ask**

| Interface | Skew inside the pair |
|---|---|
| USB 2.0 | 1.27 mm ([TI](https://www.ti.com/lit/an/spraar7j/spraar7j.pdf)), 1.1 mm ([Toradex](https://docs.toradex.com/115265-layout_design_guide.pdf)) |
| Ethernet | 1.27 mm at 100M, 0.51 mm at 1G ([TI](https://ti.com/lit/pdf/snla387)); 0.25 mm (Toradex) |
| HDMI | 0.13 mm (TI), 0.75 mm (Toradex) |
| USB 3, PCIe, SATA | 0.13 to 0.15 mm (TI, Toradex) |
| LVDS | 0.15 mm (Toradex) |
| LPDDR4 strobe | 0.75 ps, vias included, equal via count ([TI](https://ti.com/document-viewer/lit/html/SPRACN9F/GUID-C1FCEE66-01E4-472A-8DE3-62F67A58276C)) |

- **Uncoupled length:** breakout within 6.35 mm of the package (TI). At most 1.14 mm into a pin for [PCIe](https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/powerquicc/2284/2/philips_PCIe_pcb_routing_guide.pdf). No unmatched travel over 15 mm (Toradex).
- **Gap:** it follows from the impedance target, usually ±10 to 15 %. With the IPC formula in our code, a 0.15 mm gap over 0.2 mm of dielectric gives about +9 % at 1.5 times the gap, and +30 % fully apart [I].

**Is "share at the gap" the right measure? No.** I found no source that asks for a share. Short pairs are mostly breakout, so they score badly even when they are fine. Of 20 designer USB pairs, only 6 reach 80 %, but on 14 each half is apart for at most 6.35 mm [M, `PAIR_COUPLING.md`].

## 3. Proposals

### 1. Correct the measure and the length first
- **Why:** it is cheap, and it judges the other two.
- **Change:**
  - Report the millimetres apart outside the breakouts, the skew, and the via difference.
  - Use the larger of gap and clearance as target, with a tolerance that does not depend on the grid.
  - Use one length function for pairs, groups and check, with the via part between the used layers.
  - Replace the fixed 0.1 mm gate with the limit of the interface, and still tune towards 0.1 mm.
- **Effort:** small to medium (`quality.py`, `si_rules.py`, `_net_length`, R:1805, 1830).
- **Danger:** limits that flatter us. An unknown interface needs a strict default.
- **Cheapest test:** no routing.
  - Measure the designers' own development boards. **Pass: at least 80 % of their pairs are accepted.**
  - Compare the ten LVDS nets of `fpga_bga_6layer` with KiCad. **Pass: every net within 0.05 mm.** If KiCad counts the full via, that part of the idea is wrong.

### 2. Search the pair first as one path of pair width
- **Why here:** most of the loss is in the first search, and the room step asks for twice the width needed. The search already handles required widths with a narrow zone at the pads (`must`, `_escape`), so no new kernel is needed.
- **Change:** in `_pairs_first`, for P and N connections that join the same two parts:
  1. Search one centre path of width 2 × track + gap.
  2. Route each half with the normal legal search, with the bonus on its own side of that path.
  3. Try both side assignments, and fall back to today's way.

  This avoids rigid offsets, which is the weakness Fang et al. describe. Later, groups can be tuned on this path, both halves together.
- **Effort:** medium.
- **Danger:** pairs take channels that other nets need. The dropped bundle lost on `machdyne-werkzeug`, and the room step may already cost connections on `cm4-baseboard` (36.7 open with it, 27.7 without, not proven).
- **Cheapest test:** pairs alone, on empty development boards.
  - First only ask if the centre path exists. **Stop if it exists, at no more than 1.2 times the present length, for less than half of the length now apart outside breakouts.**
  - Then the prototype. **Pass: at least 30 % fewer millimetres apart, no pair unrouted, at most 10 % more track.**
  - Only then full runs, with `machdyne-werkzeug` on changed costs (seeds 1 to 4). **Pass: total open connections do not rise, and no board rises by more than the larger of 0.5 and its old spread.**

### 3. Release only the pair that is hit
- **Why:** the release acts on all pairs, also when it cannot help.
- **Change (R:1648-1666):**
  - Do the soft search first, and release nothing if it finds no way.
  - Make crossing a pair dearer, never forbidden.
  - Release only the ripped pair, and route its halves again together with the bonus.
- **Effort:** small.
- **Danger:** other nets get ripped instead. The gain is limited, because most stable pairs are already bad before this step. Routing ripped halves with the bonus was also part of the dropped bundle, so test it separately.
- **Cheapest test:** only count, on the seven boards, the coupled millimetres before and after legalisation. **Drop the idea if ripped pairs cause less than 20 % of all lost coupling.** If it passes, use the full-run limits of proposal 2.

The pass limits are my suggestions. Set them before the first run.

## 4. Rejected
- **The dropped bundle again:** it failed its own rule. Its parts were not tested singly, except the class width.
- **Joint search state for both tracks:** many more states and new GPU kernels, while proposal 2 tests the same idea cheaply.
- **Never rip a pair:** a missing connection is worse than a loose pair.
- **More time for the late coupling:** it helps at most two of the seven boards.
- **Target of 80 % share:** no source supports it, and most designers miss it.
- **Reserving meander space with a linear program:** too much work before the length itself is right.

## 5. Not found out
- Which of the seven boards have a class gap below the clearance. `skipped_rules` in their reports says so.
- How often a release happens, and how many coupled millimetres it costs. The stored rows do not say.
- The present empty-board share after the class width fix.
- Any published figure for the coupled share of well-made boards, or the results of Lin et al.
- Whether KiCad's rule check counts vias exactly like its length tuner.
