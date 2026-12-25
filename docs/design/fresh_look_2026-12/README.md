# Three fresh looks at placement and routing

Status: design note, 2026-12-25. For developers. Nothing here is built into Copperway.

Three AI models got the same short question: how would you place the parts of a board and route all its connections at the same time? They did not see our code,
our results or each other. We wanted ideas that our own history does not bias.

| Report | Model | Effort |
|---|---|---|
| [Tracks as gap rules](opus/report.md) | Claude Opus | extra high |
| [Crossings, random moves and tight strings](fable/report.md) | Claude Fable | extra high |
| [Choosing parts and copper together](codex/report.md) | GPT-6.3 Astra, in Codex | high |

The reports are as the models wrote them, apart from file paths. Their experiments are beside them. **We did not repeat the experiments or check the sources.** All tests use small boards that
the models made up, mostly with two pins for each net. They show that an idea can work. They do not show how much a real board gains.

**What came after:** a [panel of five agents and a blind review](panel/README.md) looked at the same question for longer, on the same day. It changes the order of the ideas below. In
particular, routing on the gaps between pads failed a test there, and the rule "gain times a random number" was not the best one. Read its result first.

## Where they agree

1. **The hard part is the topology:** which gaps the tracks pass, in which order, and on which layer. The exact copper comes after that. Opus and Fable build on this, and Codex
   keeps the order of the tracks as a separate thing to plan.
2. **Room is a property of gaps between pads.** A failure can then name a gap: "4 tracks fit, 5 are needed".
3. **Small moves of parts help the router.** Two models show it with numbers. Codex saw no advantage when it moved a part without a reason.
4. **Repair a small group of nets together,** not the whole board and not one net.
5. **Models that learn do not beat a good classical router on large boards yet.**

## The strongest result of each

| Model | Test | Result |
|---|---|---|
| Opus | 45 boards with one layer: tracks as gap rules, parts fixed or free to move a little | 23 clean, then 37. A separate grid router goes from 30 to 36 at the moved positions. The mean move is 0.19 of a track pitch |
| Fable | Which nets may move at the same time in a round | All nets in conflict: 57 % of the boards finish. Only the net with the best gain times a random number: 100 %, in 2.5 to 3 times fewer rounds than batches |
| Codex | Five nets, ten positions of one part: check which routes can exist together before a position is chosen | The first choice works on 109 of 110 boards, against 52 with wire length alone |

## What it means for Copperway

| Idea | From | What we have now | Next step |
|---|---|---|---|
| Nets in conflict move at the same time, chosen by gain times a random number | Fable | After round 0, `route_batch` puts only connections with separate windows in one batch. The batches run one after the other | [Issue 56](https://github.com/twigley/copperway/issues/56) |
| Gap rules, and small moves of the free parts, to finish a board | Opus | The router moves no parts | First [count the conflicts](https://github.com/twigley/copperway/issues/57), then [issue 58](https://github.com/twigley/copperway/issues/58) |
| The gaps as the state of the router, not cells | Fable, Opus | A grid | [Issue 59](https://github.com/twigley/copperway/issues/59) |
| All tracks relax together, as tight strings | Fable | Straightening works on one connection after the other | [Issue 60](https://github.com/twigley/copperway/issues/60) |
| Leave one connection out, choose the others from the paths of all rounds, and change what blocks it | Codex | The last steps move up to a few blockers, from the present paths only | [Issue 15](https://github.com/twigley/copperway/issues/15) |
| Choose the part position and the routes near it together | Codex | Placement first, then routing | [Issue 61](https://github.com/twigley/copperway/issues/61), on hold |
| Crossings first in placement | Fable | A count of crossings, not used to place | On hold, see below |
| Order of the tracks and via places at narrow passages | Codex | Nothing | [Issue 52](https://github.com/twigley/copperway/issues/52) |

**Crossings do not agree with our own data.** On real boards, the number of crossings did not separate the placements that failed from the others
([placement and routability](../PLACEMENT_ROUTABILITY.md)). The test of Fable uses two layers and nets with two pins. Work on placement is stopped, so these ideas wait.

## What failed in their tests

Do not repeat these without a new reason:

- **Route with small clearances, then grow them** (Fable): 0 of 8 boards became legal. The first route puts two tracks through a gap that has room for one.
- **Choose the layers from straight lines before routing** (Fable): no gain, and worse on dense boards.
- **Route on one flat map, then choose the layers exactly** (Opus): 159 to 170 vias, against 117, and more than 200 times slower.
- **Solve all nets as one electrical network** (Opus): no better than bounding boxes as a forecast.
- **Many short runs in place of one long run** (Opus): worse. A router that stops early looks much worse than it is.
- **Reject a part position because a short list of routes does not fit** (Codex): with a weaker list, 11 of 110 boards that can be solved were lost.

## Limits of this comparison

- One run of each model, with different effort levels. It is no test of the models.
- The Opus run was stopped by accident before its report, and then wrote it from the results that it had.
- The Opus report says that it changed its checker after it saw results, and explains why.
