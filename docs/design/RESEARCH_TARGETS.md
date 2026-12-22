# Research targets

These are two long-standing problems that need open-ended research, not a feature or a review. Each needs many
ideas, prototypes and measurements, and most attempts will fail. Give them to the strongest model available (a
Fable-class model). Routine work (ports, docs, benchmark runs) does not need that model.

Rules for both targets:

- Keep a change off by default until it wins on the held-out boards, not only on the development boards.
- Measure with the [benchmark protocol](BENCHMARK_PROTOCOL.md). Write the results in a design note, failures included.
- Do not merge a change that makes the current numbers worse.

## 1. Placement from a schematic

Status: started on 2026-12-21. The first findings and two experiments are in the
[placement and routability note](PLACEMENT_ROUTABILITY.md). The experiments wait for runs on the GPU test machine.

Placement is the weaker half of the project ([assessment](../ASSESSMENT.md#1-placement-is-the-weaker-half)).

- From a schematic, 8 of 28 runs on the baseline subset end fully connected
  ([benchmark of 2026-12-21](BENCHMARK_2026-12-21.md)).
- With the designer's own placement, the same boards connect much more often.
- The three placement experiments stay off, because the trial was too small to rank them
  ([placement trials](PLACEMENT_TRIALS.md)).

The placer does not know if the router can route the layout that it makes. Areas to research:

- A routability (congestion) estimate that the placer uses as it moves parts.
- Feedback from a fast routing pass back into placement.
- A ranking of the three existing experiments on enough boards to decide.

## 2. Dense boards that stop improving

More time does not fix the densest boards, so the search gets stuck. This is a different problem from speed.

- `pocketmage` went from 39 to 38 open connections when its time went from 300 s to 3600 s.
- `zynq-som-pinguz` stays at 80 or more open connections.

Probable causes to test: layer assignment, pin escape and via positions. First find, from the failure data of several
dense boards, where the open connections stop. Then change the cause that is common to most of them.

## A signal for both

The development boards connect at 27 of 43, and the held-out boards at 10 of 25. Some tuning probably fits the
development boards too closely. Use the held-out boards as the check for each target.
