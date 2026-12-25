# Trial: no loose track ends

Status: the trial runs, 2026-12-25. For developers.

**The question.** Some boards have a short piece of track that ends on nothing. KiCad reports it as `track_dangling`. The cause: a connection ended on the track of another
connection of its net, and that track then moved ([how it was found](../share_net_copper/README.md)). The correction keeps such tracks together, and cuts off what still hangs loose.
It changes routes on boards without the fault too. Does it make a board worse?

**The arms.** "Old" is `c91535f`. "New" is `0b5deb0`, with shared net copper off. Three orders, 300 s, a laptop with a card of 8 GB, both arms of a board on the same computer.

**The boards.** `zynq-som-pinguz`, `ottercast-audio-v2` and `pocketmage-v36-keyboard` (from the [benchmark protocol](../../BENCHMARK_PROTOCOL.md#before-a-push-that-changes-routes)),
`twistedfields-rp2040-base` (it had the fault), `machdyne-kolsch`, and `controlpanelv3s` (almost always complete).

**The rule, written before the first run.** Keep the correction if all of these hold:

1. No run of the new arm has `track_dangling` on a track of ours.
2. The open connections of all boards together do not rise by more than 2 (mean over the orders).
3. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections or in routing errors.
4. `controlpanelv3s` does not have open connections in more orders than with the old arm.
