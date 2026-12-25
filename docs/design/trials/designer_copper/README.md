# The designer's copper at the pads where our router finds no way

Status: done (2026-12-25). For developers. A study, the router is unchanged. 26 % of the cases are bugs of our model, above the limit of 20 %. One board gives
more than half of them.

**The question.** About 30 % of the open connections are `no_way`: the fixed parts of the board close every path in our maps. But the boards keep the
placement of the designer, and the designer's board was complete. So how did the designer reach these pads, and is our model wrong?

**The rule, written before:** if under 20 % of the cases are bugs, this stops being a route. Each bug is worth a correction anyway.

## Result

Nine boards, 178 `no_way` connections. We count them on the empty board, without routing, at commit `08a885e`.

| Board | No way | (a) Our bug | (b) Our choice | (c) The designer broke a rule |
|---|---|---|---|---|
| `luxdmx` | 23 | 4 | 19 | 0 |
| `hw-pdnode-600-pro` | 25 | **25** | 0 | 0 |
| `ebaz4205` | 42 | 0 | 0 | **42** |
| `cynthion` | 14 | 4 | 6 | 4 |
| `zynq-som-pinguz` | 9 | **7** | 2 | 0 |
| `glasgow-revc3` | 29 | 0 | **29** | 0 |
| `ottercast-audio-v2` | 17 | 2 | 10 | 5 |
| `olimex-gatemate-a1-evb` | 10 | 0 | 10 | 0 |
| `pocketmage-v36-keyboard` | 9 | 4 | 5 | 0 |
| **All** | **178** | **46 (26 %)** | **81 (46 %)** | **51 (29 %)** |

No case is (d), not comparable.

**How firm is the 26 %?** Without `hw-pdnode-600-pro` it is 14 % (21 of 153). Without the cases where the designer broke a rule it is 36 %. By pads it is 24 % (37 of 153
closed pads). Each board with the same weight gives 31 %.

**Opened is not closed.** Each correction opens the pads in our maps. That does not prove that the connection gets routed: the
[pad margin trial](../pad_margin/README.md) opened pads too, and the boards got worse.

## The classes

- **(a) Our bug.** KiCad accepts the copper, and we refuse it because we read or model a rule or a shape wrongly. A correction in the study
  script opens the pad.
- **(b) Our choice.** KiCad accepts it, and we refuse it on purpose: a margin, a via size, a rule that we keep.
- **(c) The designer broke a rule.** Each way out of the pad has an error in KiCad's design rule check (DRC), with the project's own rules.

"KiCad accepts" means: no error, also not an excluded one, for the clearance, holes, widths or shorts of the designer's copper near the pad. KiCad stops at 199 errors of a kind
(499 for clearances). `ebaz4205` and `ottercast-audio-v2` reach that. So we checked a copy of each board with only the ways out and all pads.

## (a) The bugs

Line numbers are those of commit `08a885e`. The column "Other boards" counts the pattern on 104 boards, without the new held-out list
([`patterns.jsonl`](patterns.jsonl)). It does not say that a pad is closed there.

| # | Bug | Where | Cases | Other boards |
|---|---|---|---|---|
| 1 | A clearance rule with `A.isPlated()` counts for all pads | `router/board.py:676-688` | 25 | 4 boards have `isPlated()` in a rule |
| 2 | A via of the design that stays in a pad is an obstacle, and no way to the other layers | `router/grid.py:295`, `:403`, `router/route.py:267-274` | 7 | 541 pads on 27 boards |
| 3 | A rule's exception for a courtyard is not read | `router/board.py:504`, `:657` | 4 | 4 boards |
| 4 | A mask opening loses its pad if the pad is L-shaped | `router/board.py:425` | 4 | 38 openings on 4 boards |
| 5 | The two pads of a net tie block each other | `router/grid.py:323-340` | 4 | 94 parts with a net tie on 18 boards |
| 6 | A ring in a custom pad is read as a disc | `router/board.py:316` | 2 | 2 boards |

### 1. `isPlated()`

`hw-pdnode-600-pro` asks for 0.28 mm between a plated hole's pad and a track, and in a later rule for 0.20 mm if the pad is not plated. We look only at the words
`A.Type == 'pad'`, and take the largest value for every pad. So surface pads get 0.28 mm.

- **Example:** `IC1.12` at (198.850, 53.949). The designer's track of 0.15 mm keeps 0.215 mm to `IC1.11` and `IC1.13`.
- **Proof:** we raised one value at a time to 0.60 mm. With the first rule raised, KiCad reports nothing at the ways out. With the second, it reports 48 clearances
  at surface pads, and names that rule. So 0.20 mm is the value that counts there.
- **Correction:** evaluate `isPlated()` for each side of a rule, and keep one clearance for plated pads and one for the others. KiCad takes the last rule that matches, not
  the largest value.
- **Risk:** medium. Plated pads must keep 0.28 mm. If a condition has another part that we do not know, the larger value must stay.
- **Effect here:** all 25 open.

### 2. The via in the pad

The designer put a via in the middle of the ball. No track ends on it, so we keep it as a thermal or stitching via. It then blocks a new via beside it, but
the maps do not know that it already joins the layers. For a net with a plane, `route.py:274` knows this. For other nets it does not.

- **Example:** `U1.H2` (`+1V35`) at (122.390, 118.000), via 0.35/0.2 mm at the same point, 0.415 mm from the next ball.
- **Correction:** mark the cells of such a via as `g.tht` for its net, as for a plated hole.
- **Risk:** medium. After routing, KiCad's check removes kept vias that join nothing (`loose_kept_vias`). A via that a track now uses must stay. `stitching_that_fits` can also
  move or drop a via, and must not do that with one in use.
- **Effect here:** 7 of 9 open. The pattern is common, so routes of other boards will change too: benchmark it before a push.

### 3. The courtyard exception

`luxdmx` asks for 4 mm around the isolated nets, except inside the courtyard of the isolating part itself. We cannot evaluate the exception, so we keep 4 mm there too. The report warns
about this.

- **Example:** `J3.10` (`VPOE-`) at (111.190, 153.720). The track of 0.4 mm passes `J3.8` at 0.592 mm, inside the courtyard of `J3`. Our rule asks for 2.5 mm.
- **Correction:** read the courtyard polygons, and drop the rule between two pieces of copper that both touch the courtyard.
- **Risk:** high if done roughly. This is an isolation rule for safety. The rule must stay for everything outside the courtyard.
- **Effect here:** 4 cases are clean. A rough correction opens 7, but for the other 3 the designer's own track leaves the courtyard and breaks the rule as it was meant.

### 4. The mask opening of an L-shaped pad

An opening belongs to the pads that it touches. We test the middle of the pad's box, and the edge of the opening. The middle of an L lies outside its copper,
and the opening is 0.09 mm larger all around. So both tests fail, the opening belongs to nobody, and no track may enter it.

- **Example:** `U9.22` at (71.850, 72.600), track of 0.18 mm, 0.210 mm from the next pad.
- **Correction:** also test points on the pad's copper, for example the corners of its shapes.
- **Risk:** low. An opening that gets two nets stays closed for others, as now.
- **Effect here:** 4 of 9 open.

### 5. Net ties

A shunt resistor on `cynthion` has a small sense pad inside each large pad. The footprint declares them as a net tie (`net_tie_pad_groups`). We use that only for drawn copper, not
between the two pads.

- **Example:** `R42.3` at (108.100, 109.000). Its track of 0.127 mm overlaps `R42.4`, and KiCad accepts it.
- **Correction:** the pads of one group are no obstacle for each other's nets, but only in the cells near the small pad.
- **Risk:** medium. KiCad reports a short on four of the eight tracks, although their shapes are alike. We do not know why. So a correction can add errors of the type
  `shorting_items`. Those four cases are in class (c).
- **Effect here:** all 8 open, 4 of them count as (a).

### 6. The ring

The pad `MK1.1` of a microphone is a circle with `(fill none)`. The code reads it as a full disc, and a comment names this as a shortcut. The pad `MK1.2` in its middle is then covered.

- **Example:** `MK1.2` at (104.300, 92.950). The ring runs from 1.15 to 1.55 mm around it. The via of 0.45 mm is 0.53 mm from the middle, so 0.40 mm of free space stays.
- **Correction:** read a circle or polygon without a fill as its outline.
- **Risk:** low.
- **Effect here:** both open.

## (b) Our choices

| Choice | Cases | Boards |
|---|---|---|
| The margin of the grid (0.01 mm and the cell) | 33 | `ottercast-audio-v2` 10, `olimex-gatemate-a1-evb` 10, `cynthion` 6, `glasgow-revc3` 4, `zynq-som-pinguz` 2, `pocketmage-v36-keyboard` 1 |
| The via of the net class, where the project allows a smaller one | 25 | `glasgow-revc3` |
| A rule that KiCad does not test | 19 | `luxdmx` |
| Our own stub for the next pin runs across | 3 | `pocketmage-v36-keyboard` |
| The outline of drawn copper is up to about one cell too large | 1 | `pocketmage-v36-keyboard` |

- **The fab does not close any pad.** Without the minimums of `jlcpcb`, all 178 stay closed.
- **The margin.** Many of these ways have almost nothing to spare. On `glasgow-revc3`, a track of 0.15 mm between two balls has 0.0002 mm. On `olimex-gatemate-a1-evb`,
  some tracks are 0.0003 mm under the rule, which KiCad accepts. No margin fits there, only a track on the exact middle line. With a margin of 0.001 mm, 15 of the 33 open.
- **The via size.** `glasgow-revc3` has vias of 0.4/0.2 mm, and its class says 0.6/0.3 mm. KiCad does not check the class size, only the board's minimum. A via of 0.45/0.2 mm,
  which has no extra price at the fab, opens **26 of 29** there. The router uses this size only at the very end, when the board is full. This supports a trial of the smallest via from the start.
- **`why.py` tests the class via only** (line 352). So "no way" in a report means "no way with the via of the class".
- **The rule of `luxdmx`.** It says `A.Net == 'GNDISO'`. KiCad 10 never finds that equal, so it tests nothing, and we keep the rule on purpose (`router/board.py`, the message
  "KiCad 10 never finds a name equal to A.Net"). Written as `A.NetName`, the designer's own board has 233 clearance errors. The 19 cases include fuses where the next pad of the same part,
  without a net, is only 1.43 mm away. No router can meet 4 mm there. Such boards tell nothing about the router.

## (c) The designer broke a rule

- **`ebaz4205`:** all 42. Its tracks are 0.1524 mm wide against a minimum of 0.2 mm, or its vias have a hole of 0.254 mm against 0.3 mm. All 42 also break the clearance of 0.2 mm. The
  project file does not fit the copper. Leave this board out of the score, or route it with rules that fit.
- **`ottercast-audio-v2`:** 5. A via hole is 0.235 to 0.242 mm from a ball, and the rule is 0.25 mm.
- **`cynthion`:** 4 sense tracks that KiCad reports as shorts, see bug 5.

## Second question: pads that other nets block

**What fills the designer's way out?** 246 connections that stop at a pad: 58 from our CPU runs on six boards, 188 from three GPU orders of `ottercast-audio-v2` and `zynq-som-pinguz`. A way out runs from the pad to the designer's first
via, or 1 mm far. It is filled if copper of another net is closer than the clearance.

| In the way | Connections | | Nets in the way | Connections |
|---|---|---|---|---|
| Tracks only | 100 (41 %) | | None | 25 (10 %) |
| Tracks and vias | 104 (42 %) | | One | **115 (47 %)** |
| Vias only | 14 (6 %) | | Two | 61 (25 %) |
| Nothing | 25 (10 %) | | Three or more | 42 (17 %) |
| No way out found | 3 (1 %) | | | |

- Tracks take part in 83 %, vias alone in 6 %. So the [count of via places](../saved_board_counts/README.md) sees only a small part.
- The panel wrote that pushing tracks aside is worth a second look if one net holds 30 % of the blocked connections. It is 47 %. `zynq-som-pinguz` gives 152 of the 246 rows. Without it, 45 of 94 are held by one net (48 %).
- We did not test if that net has another way.

**Does "near a pad" mean anything?** Yes. Of the free area on the outer layers, 8 to 58 % lies within 1 mm of a pad, with a median of 27 % (12 boards, [`area.jsonl`](area.jsonl)). The limit was 80 %.
About 70 to 90 % of the open connections stop there.

## Cases checked by hand

[`check.py`](check.py) measures on the board file with a parser that does not use the router. All distances are in mm, from copper to copper.

| Class | Board, pad | Measured | Fits the class |
|---|---|---|---|
| (a) 1 | `hw-pdnode-600-pro` `IC1.12` | Track 0.215 from both next pads. KiCad's rule 0.20, ours 0.28 | Yes |
| (a) 2 | `zynq-som-pinguz` `U1.H2` | Via 0.35/0.2 in the middle of the ball, 0.415 from the next ball | Yes |
| (a) 3 | `luxdmx` `J3.10` | Track 0.592 from `J3.8`, ours asks for 2.5 | Yes |
| (a) 4 | `pocketmage-v36-keyboard` `U9.22` | Track 0.210 from the next pad, rule 0.20. The corners of the opening lie 0.09 outside the L of the pad | Yes |
| (a) 5 | `cynthion` `R42.3` | Track overlaps `R42.4` by 0.064, both in one net tie | Yes |
| (a) 6 | `ottercast-audio-v2` `MK1.2` | Circle of radius 1.35, line 0.4, `(fill none)` | Yes |
| (b) margin | `olimex-gatemate-a1-evb` `U1.H4` | Via 0.139 from the next pad, rule 0.112. Its track on `B.Cu` has nothing to spare | Yes |
| (b) via size | `glasgow-revc3` `U30.J9` | Via 0.4/0.2, 0.191 from two balls. A via of 0.6 would have 0.091, rule 0.150 | Yes |
| (b) rule | `luxdmx` `F4.3` | Track 1.430 from `F4.2`, a pad of the same fuse without a net, rule 4 | Yes |
| (b) stub | `pocketmage-v36-keyboard` `U9.16` | Track 0.275 from the next pad. Our stub for `U9.15` ends at (71.27, 69.60), across this track | Yes |
| (c) | `ebaz4205` `U31.B11` | Via hole 0.254, minimum 0.3. Ring 0.128 from a ball, rule 0.2 | Yes |
| (c) | `ottercast-audio-v2` `U1.N7` | Via hole 0.235 from `U1.N8`, rule 0.25 | Yes |
| (c) | `cynthion` `R42.2` | The same shape as `R42.3`, but KiCad reports a short | Yes, see bug 5 |

## What is not proved

- **That a correction closes connections.** That needs routed boards, with the rules of the [benchmark protocol](../../BENCHMARK_PROTOCOL.md).
- **The effect on other boards.** The pattern count finds the pattern, not a closed pad.
- **The share of 26 % for all boards.** The nine boards were chosen because they have many `no_way` connections.
- **Several causes at once.** Each connection has one reason, the first that refuses the designer's copper. For the class "margin", 18 of 33 stay closed with a margin of 0.001 mm.
- **Two corrections in the script are too generous:** the courtyard, and the net tie. The counts use KiCad's verdict to limit them.
- **The blocked pad in the second question** is the end nearest to the contested place of the report. That is not always exact.

## Run it again

`WORK` is an empty folder for copies of the boards. For `luxdmx`, make a second copy `WORK/luxdmx-netname` in which the `.kicad_dru` file has `.NetName` in place of `.Net` before `==` and `!=`.

```bash
python docs/design/trials/designer_copper/drc.py CORPUS WORK luxdmx cynthion
python docs/design/trials/designer_copper/study.py WORK/luxdmx > WORK/luxdmx.jsonl
python docs/design/trials/designer_copper/exits.py WORK luxdmx luxdmx-netname
python docs/design/trials/designer_copper/fixed.py WORK luxdmx courtyard net_name no_fab >> WORK/changes.jsonl
python docs/design/trials/designer_copper/classes.py WORK
python docs/design/trials/designer_copper/filled.py exits WORK BOARD ROUTED.kicad_pcb REPORT.json
python docs/design/trials/designer_copper/filled.py area WORK luxdmx
python docs/design/trials/designer_copper/patterns.py CORPUS
python docs/design/trials/designer_copper/check.py WORK luxdmx J3.10 111.19 153.72
```

`classes.py` without a folder prints the tables from [`cases.jsonl`](cases.jsonl). That file has each case with its class, the reason and the designer's copper. [`changes.jsonl`](changes.jsonl) has
the connections that each correction and each choice opens, and [`filled.jsonl`](filled.jsonl) the rows of the second question.
