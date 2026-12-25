# Research of December 2026: where the router struggles

Status: design note (living list), started 2026-12-24. For developers. Some ideas have a trial: the tables name it. The others are not tested.

Four studies looked at the weak areas of the router. Each read our code and stored results, and then the literature and the manuals
of other tools. They were written by AI agents. We checked only the points in [What we checked](#what-we-checked).

| Study | Main finding |
|---|---|
| [Dense boards](DENSE_BOARDS.md) | A blocked connection rips what it hits, and nothing checks that the board got better |
| [Ball grid arrays and fine-pitch parts](BALL_GRID_ESCAPE.md) | A fixed margin of 10 µm on top of the rules closes gaps between balls |
| [Power nets, wide tracks and pours](POWER_AND_POURS.md) | Outer ground pours do not count as connections, and wide tracks ask for too much room beside 45-degree edges |
| [Differential pairs and length](DIFFERENTIAL_PAIRS.md) | Pairs come apart in the first search, and "share at the gap" is the wrong measure |

A second search covers outside sources:

| Search | Main finding |
|---|---|
| [Neighbouring fields: chips, FPGAs and robots](NEIGHBOURING_FIELDS.md) | Repair with undo beats a restart, and prices for conflicts should rise more slowly than ours |
| [Commercial tools](COMMERCIAL_TOOLS.md) | They clean up tracks between routing phases, and remove the fewest connections to clear the conflicts. We do neither |
| [Open source routers](OPEN_SOURCE_ROUTERS.md) | A finer grid only around an open connection, and routing with less clearance before a repair off the grid, closed connections in other tools |
| [Academic papers](ACADEMIC_PAPERS.md) | Keep the paths of all rounds and choose the best set together, and let a net share its own copper during the negotiation |
| [Articles and forums](ARTICLES_AND_FORUMS.md) | Designers refuse routers for ugly tracks, broken planes and poor placement, and seldom because a dense board stays unfinished |

## Where the open connections stop

These numbers come from the saved reports of the [grid trial](../trials/grid_cells/README.md): 29 development boards, three orders, new grid.
The router names a reason and a place for each open connection ([open reasons](../OPEN_REASONS.md)).

| Reason | Share of all open connections |
|---|---|
| Other nets are in the way (`congestion`, `ripped`) | 45 % |
| Fixed parts of the board close every path (`no_way`) | 30 % |
| The time ended (`time`), mostly on `olimex-gatemate-a1-evb` | 21 % |
| Other | 4 % |

**Most of them stop at a pad.** "Pad escape" means within 1 mm of a pad.

| Reason | At a pad | Elsewhere | Share at a pad |
|---|---|---|---|
| `no_way` | 543 | 15 | 97 % |
| `congestion` and `ripped`, where the place is known | 760 | 71 | 91 % |

For `no_way`, the router also tries which weaker rule opens the path. Each trial halves one value, so it is a hint and not a proof:

- `luxdmx`: a smaller clearance opens all 69, and is the only change that opens 66 of them.
- `ebaz4205`: a smaller via alone opens 56 of 126.
- `hw-pdnode-600-pro`: a smaller clearance opens all 75, and is the only change that opens 42 of them.

So work at the pads has more to win than a step that plans channels over the whole board.

## Connections that take no part in the negotiation

We found this in the same reports. The negotiation allows a via near a pad, but not in a pad. Only the legalisation at the end allows that. A
connection that needs such a via has no path in any round, and comes last to a full board.

| Board (new grid, first order) | Without a path when the negotiation ends | `no_way` at the end |
|---|---|---|
| `ebaz4205` | 241 of 1,324 | 42 |
| `ottercast-audio-v2` | 44 of 574 | 17 |
| `kimchi-micro` | 11 of 1,327 | 5 |
| `zynq-som-pinguz` | 10 of 1,058 | 9 |
| `glasgow-revc3` | 29 of 802 | 29 |

On `ebaz4205`, the negotiation also gains little in its last 130 s: its conflicts stay between about 16 and 30. A [trial](../trials/early_pad_via/README.md)
allowed vias in pads in the negotiation. It gave 5 % fewer open connections, which was not enough for its rule.

## Order of work

This order is a proposal over all nine reports. "First test" is the cheapest one that can prove the idea wrong. The reports have the details.

**1. Small changes**

| # | Idea | Report | First test |
|---|---|---|---|
| 1 | Allow vias in pads during the negotiation | This page | Failed: 5 % fewer open connections, the rule asked for 10 % ([trial](../trials/early_pad_via/README.md)) |
| 2 | Do not read old teardrops as pours | [Power](POWER_AND_POURS.md) | Done on the branch `old-teardrops`. A smaller fault than we thought, see below |
| 3 | Smaller margin at round pads | [Ball grids](BALL_GRID_ESCAPE.md), [open source](OPEN_SOURCE_ROUTERS.md) | Failed: `no_way` falls from 98 to 72 on seven boards, but 6 % more open connections on 15 boards after routing ([trial](../trials/pad_margin/README.md)) |
| 4 | One correct measure for pairs, and one for length with vias | [Pairs](DIFFERENTIAL_PAIRS.md) | The designers' own boards |

**2. Questions that saved boards can answer, without a GPU**

| # | Question | Decides about | Report |
|---|---|---|---|
| 5 | How often does another net take the last free via place of a pad? Answer: 25 %, above the limit of 20 %, but 15 % without one board ([count](../trials/saved_board_counts/README.md#question-b)) | Reserved via places | [Papers](ACADEMIC_PAPERS.md) |
| 6 | How many open connections belong to nets with three or more pads? Answer: 56 %, and 45 % of those that other nets block. The limit was one third ([count](../trials/saved_board_counts/README.md#question-a)) | Sharing a net's own copper in the negotiation ([built, off, trial proposed](../trials/share_net_copper/README.md)) | [Papers](ACADEMIC_PAPERS.md) |
| 7 | How many `no_way` pads open with a finer cell and the real rules? | A finer grid around an open connection | [Open source](OPEN_SOURCE_ROUTERS.md). Answer: 12 % at half the cell, too few ([trial](../trials/pad_margin/README.md)) |
| 8 | How many connections must go to clear all conflicts, against how many we rip? | Ripping the fewest connections | [Commercial](COMMERCIAL_TOOLS.md), [papers](ACADEMIC_PAPERS.md) |
| 9 | How many `no_way` connections open with round room for wide tracks? | Round room for wide tracks | [Power](POWER_AND_POURS.md). Answer: 1 with a disc, 4 with an exact map ([trial](../trials/pad_margin/README.md)) |

**3. Larger work, one at a time**

| # | Idea | Support |
|---|---|---|
| 10 | Repair in small groups, with undo and several variants | [Dense boards](DENSE_BOARDS.md), [neighbouring fields](NEIGHBOURING_FIELDS.md), [open source](OPEN_SOURCE_ROUTERS.md) (with two warnings) |
| 11 | Prices for conflicts that rise more slowly | [Dense boards](DENSE_BOARDS.md), [neighbouring fields](NEIGHBOURING_FIELDS.md), [papers](ACADEMIC_PAPERS.md) |
| 12 | Search a pair first as one wide path | [Pairs](DIFFERENTIAL_PAIRS.md), [open source](OPEN_SOURCE_ROUTERS.md) |
| 13 | Outer ground pours as connections | [Power](POWER_AND_POURS.md), [articles](ARTICLES_AND_FORUMS.md) |

**4. What users ask for**

| # | Idea | Report |
|---|---|---|
| 14 | Route only named nets or one area, after the user routed the critical nets | [Articles](ARTICLES_AND_FORUMS.md) |
| 15 | Name the pads that no track can reach, before routing | [Commercial](COMMERCIAL_TOOLS.md) |
| 16 | Suggest a part move for a board that is almost complete, and prove it by routing | [Articles](ARTICLES_AND_FORUMS.md) |

A smaller via for connections that are still open passed its [trial](../trials/small_via/README.md) on 2026-12-25.

## What we checked

- **Reasons and places:** the tables above are our own count from the saved reports.
- **Teardrops:** only partly right. `write` in `route.py` keeps them, but KiCad's check at the end refills the pours, and that removes stale
  teardrops. `pocketmage-v36-keyboard` has 518 before routing and 13 or 14 after it. Old teardrops stay only if that check does not run.
- **Square room for wide tracks:** confirmed in the code (`_wide_ok`). The effect is not measured.
- **The pair measure depends on the grid cell:** confirmed. With one tolerance for both grids, the new grid gives the
  [same pair result as the old one](../trials/grid_cells/README.md#result-of-the-third-version-passed-and-kept).
- **The new grid closes more paths on five boards:** confirmed ([table](../trials/grid_cells/README.md#result-of-the-third-version-passed-and-kept)).
- **Vias in pads only at the end:** confirmed in the code and in the reports.
- **Not checked:** the calculations at the balls of `cynthion`, the counts of zones and pours, and the statements about outside sources.
