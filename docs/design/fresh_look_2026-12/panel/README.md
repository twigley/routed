# A panel of five and a blind review

Status: design note, 2026-12-25. For developers. Nothing here is built into Copperway. The first items of the result are on the
[board](../../GAPS.md).

**What we did.** Five agents (Claude Fable, extra high effort) got the same short question as in the [three fresh looks](../README.md): how would you place the parts of a board and route all its
connections at the same time? They worked alone in round 1. In rounds 2 and 3 they read each other, attacked the ideas and ran tests to settle disputes. In round 4 each wrote a final list of five.
All five voted against more rounds. Then three agents (Claude Opus, extra high effort) reviewed the lists **blind**, under random labels. Last, they got facts about our router and agreed on one verdict.

- **The result:** [joint verdict](review/joint.md). The way to it: [review 1](review/reviewer1.md), [review 2](review/reviewer2.md), [review 3](review/reviewer3.md),
  [challenge 1](review/challenge1.md), [challenge 3](review/challenge3.md), and the [facts that they got](review/facts.md).
- **The papers of the panel:** folders `A` to `E`, with `round1.md` to `round3.md` and `final.md`. The labels in the reviews: A is R, B is S, C is T, D is Q, E is P.

The papers are as the agents wrote them, apart from file paths. **We did not repeat their tests.** All tests of the panel use small made-up boards. The programs of the panel are not kept here.

## The routes that are left

| # | Route | Chance of a clear gain, by the reviewers | Issue |
|---|---|---|---|
| 1 | Learn from the designer's copper at pads where we find no way | 45 % | [63](https://github.com/twigley/copperway/issues/63) |
| 2 | Stop the negotiation when it stalls, and give the time to the steps after it | 33 % | [64](https://github.com/twigley/copperway/issues/64) |
| 3 | The smallest legal via from the start | 22 % | [65](https://github.com/twigley/copperway/issues/65) |
| 4 | Leave poured supply nets out of the negotiation | 20 % | [66](https://github.com/twigley/copperway/issues/66) |
| 5 | More connections in each batch | 15 % | [56](https://github.com/twigley/copperway/issues/56) |
| 6 | Shared copper of a net (a trial runs) | 15 % | [51](https://github.com/twigley/copperway/issues/51) |

The first two came from the reviewers after they saw our facts, not from the panel. The reason for the order: about 70 % of our open connections stop within 1 mm of a pad, and only 21 % stop because the time ended.

## What was thrown away

| Idea | Why |
|---|---|
| A router on the gaps between pads | One agent built the plan for it: 0 of 30 plans became legal copper, and normal negotiation solved 24 |
| Exact repair of a small window | 1 of 17 and 12 of 37 boards. More rounds or a restart repaired more. "Impossible" in the window was often false for the board |
| All nets search at once, with damping | The best rule changes with the board. Fewer boards with vias of real size |
| Prices of the router move the parts | Won at first. With a fair control (the best of 13 placements, each judged by a short route) it only tied |
| Crossings as the goal of placement | Its gain shrank when both versions got a restart |
| Route the supply first and freeze it | 1 of 30 boards, against 11 |
| Route loosely, then shrink or grow | Negative for all who tested it |
| More tries with other orders | True in general, but we have it: three times the time gives 8 % fewer open connections on 16 of our boards |

Placement stays closed. The designers routed these placements, so no open connection proves that a part must move.

## What we learned about the method

- **The attack rounds were worth it.** Three leading ideas of round 1 fell in a test by another agent or by their own author.
- **The five lists became almost the same.** The agents had read each other, so this is no proof.
- **The facts changed the most.** Blind, the reviewers put more seeds or a study of failures first. With our facts, the seeds went out and two routes came in that nobody had named.
