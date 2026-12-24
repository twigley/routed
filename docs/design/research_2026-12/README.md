# Research of December 2026: where the router struggles

Status: design note (living list), started 2026-12-24. For developers. We tested none of these ideas yet.

Four studies looked at the weak areas of the router. Each read our code and stored results, and then the literature and the manuals
of other tools. They were written by AI agents. We checked only the points in [What we checked](#what-we-checked).

| Study | Main finding |
|---|---|
| [Dense boards](DENSE_BOARDS.md) | A blocked connection rips what it hits, and nothing checks that the board got better |
| [Ball grid arrays and fine-pitch parts](BALL_GRID_ESCAPE.md) | A fixed margin of 10 µm on top of the rules closes gaps between balls |
| [Power nets, wide tracks and pours](POWER_AND_POURS.md) | Old teardrops stay on the board, and outer ground pours do not count as connections |
| [Differential pairs and length](DIFFERENTIAL_PAIRS.md) | Pairs come apart in the first search, and "share at the gap" is the wrong measure |

A second search covers outside sources:

| Search | Main finding |
|---|---|
| [Neighbouring fields: chips, FPGAs and robots](NEIGHBOURING_FIELDS.md) | Repair with undo beats a restart, and prices for conflicts should rise more slowly than ours |
| [Commercial tools](COMMERCIAL_TOOLS.md) | They clean up tracks between routing phases, and remove the fewest connections to clear the conflicts. We do neither |
| [Open source routers](OPEN_SOURCE_ROUTERS.md) | A finer grid only around an open connection, and routing with less clearance before a repair off the grid, closed connections in other tools |
| [Academic papers](ACADEMIC_PAPERS.md) | Keep the paths of all rounds and choose the best set together, and let a net share its own copper during the negotiation |

The search of articles and forums is not here yet.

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

On `ebaz4205`, the negotiation also gains little in its last 130 s: its conflicts stay between about 16 and 30. A trial on the branch
`early-pad-via` allows vias in pads in the negotiation.

## Order of work

This order is a proposal. Each study describes the change, the danger and a cheap test with a pass limit.

| # | Idea | Study | First test |
|---|---|---|---|
| 1 | Remove old teardrops, and tell the user | Power and pours | Refill and check saved boards |
| 2 | Smaller margin at round pads | Ball grid arrays | Count of `no_way` on the CPU |
| 3 | One correct measure for pairs, and one for length with vias | Differential pairs | The designers' own boards |
| 4 | Repair in small groups, with undo | Dense boards | Old and new method from one saved state |
| 5 | Round instead of square room for wide tracks | Power and pours | Count of `no_way` on the CPU |
| 6 | Search a pair first as one wide path | Differential pairs | Pairs alone on empty boards |
| 7 | Outer ground pours as connections | Power and pours | Remove the ground tracks from finished boards |

A trial of smaller vias is ready on its own branch (`small-via`) and waits for its run on the GPU. The numbers of `ebaz4205` support it.

## What we checked

- **Reasons and places:** the tables above are our own count from the saved reports.
- **Teardrops:** confirmed in the code. `write` in `route.py` removes tracks and vias, but keeps every zone. The effect on a board is not measured.
- **Square room for wide tracks:** confirmed in the code (`_wide_ok`). The effect is not measured.
- **The pair measure depends on the grid cell:** confirmed. With one tolerance for both grids, the new grid gives the
  [same pair result as the old one](../trials/grid_cells/README.md#result-of-the-third-version-passed-and-kept).
- **The new grid closes more paths on five boards:** confirmed ([table](../trials/grid_cells/README.md#result-of-the-third-version-passed-and-kept)).
- **Not checked:** the calculations at the balls of `cynthion`, the counts of zones and pours, and the statements about outside sources.
