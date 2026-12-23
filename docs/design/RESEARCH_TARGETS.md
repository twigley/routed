# Research targets

These are two long-standing problems that need open-ended research, not a feature or a review. Each needs many
ideas, prototypes and measurements, and most attempts will fail. Give them to the strongest model available (a
Fable-class model). Routine work (ports, docs, benchmark runs) does not need that model.

Rules for both targets:

- Keep a change off by default until it wins on the held-out boards, not only on the development boards.
- Measure with the [benchmark protocol](BENCHMARK_PROTOCOL.md). Write the results in a design note, failures included.
- Do not merge a change that makes the current numbers worse.

## 1. Placement from a schematic

Status: **paused on 2026-12-22.** The faults that we found are corrected. The main question, a placement that the router
can connect, is open. The [state at the end](PLACEMENT_ROUTABILITY.md#state-at-the-end-of-this-work-2026-12-22) lists
what is solved, what is open, and which evidence is a reason to start again.

Work started on 2026-12-21. The findings and the experiments are in the
[placement and routability note](PLACEMENT_ROUTABILITY.md). The feedback and the one-route option were tried on the GPU
test machine on 2026-12-22. They showed no value and are removed
([trial](PLACEMENT_ROUTABILITY.md#trial-on-the-gpu-test-machine-2026-12-22)). Board regions gave the first real
gain and are [on by default](PLACEMENT_ROUTABILITY.md#on-by-default-2026-12-22).

Placement is the weaker half of the project ([assessment](../ASSESSMENT.md#1-placement-is-the-weaker-half)).

- From a schematic, 8 of 28 runs on the baseline subset end fully connected
  ([benchmark of 2026-12-21](BENCHMARK_2026-12-21.md)).
- With the designer's own placement, the same boards connect much more often.
- The three placement experiments stay off, because the trial was too small to rank them
  ([placement trials](PLACEMENT_TRIALS.md)).

What `mushak-micromouse` showed: cut-outs divide the board into regions, and a track must keep its clearance from a
cut-out. Some regions have no way out for a track. The open connections after 120 s on our placements were almost
the connections that have no way in the first round of the router. A higher net weight did not help, and more time
cannot help. Keeping each part in the region of its nets gave 0 open connections against 20 to 29 on the GPU test machine
(300 s, seeds 0, 4 and 8; [cause](PLACEMENT_ROUTABILITY.md#the-sensor-sheet-of-mushak-micromouse)). Only 2 of the 282
boards of the corpus are divided like this, so the gain is on one board. The other failures of the placement stay open.

The placer does not know if the router can route the layout that it makes. Areas to research:

- A routability (congestion) estimate that the placer uses as it moves parts.
- Feedback from a fast routing pass back into placement. The first form, the open connections of a route as weights
  and room for the next placement, did not show value and is removed. A new form needs a new idea.
- A ranking of the three existing experiments on enough boards to decide.

## 2. Dense boards that stop improving

More time does not fix the densest boards, so the search gets stuck. This is a different problem from speed.

- `pocketmage` went from 39 to 38 open connections when its time went from 300 s to 3600 s.
- `zynq-som-pinguz` stays at 80 or more open connections.

[Why a connection stays open](OPEN_REASONS.md) now explains part of this target: the router records one reason for each
open connection, and it proves the `no_way` cases, where no way exists past the fixed obstacles. More time cannot help
those. The region problem of `mushak-micromouse` (target 1) is one such cause.

A separate escape stage is not the answer: the [trial of 2026-12-23](trials/escape/README.md) says so.

Probable causes to test: layer assignment, the space in the channels and via positions. First find, from the failure data of several
dense boards, where the open connections stop. Then change the cause that is common to most of them.

## A signal for both

The development boards connect at 27 of 43, and the held-out boards at 10 of 25. Some tuning probably fits the
development boards too closely. Use the held-out boards as the check for each target.
