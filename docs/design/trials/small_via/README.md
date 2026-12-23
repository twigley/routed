# A smaller via for connections that are still open after the search

Status: trial, prepared on 2026-12-23, not yet run on the graphics card. The rule below is fixed before the first run.

**The idea.** After the search, an open connection may try again with a smaller via, within the limits of the project and of the fab
([Smaller vias](../../../REFERENCE.md#smaller-vias)). It came from the
comparison with KiCadRoutingTools. A test with a smaller via for all nets took `ottercast-audio-v2` from 30 to 15 open connections.

**The versions.** "Old" is commit `4142a4b`. "New" is the same commit with the step, so nothing else differs.

**The runs.** A budget of 300 seconds, both versions on the same machine, one run at a time.

- **11 boards decide**, with three connection orders each. These are the boards of the [daily panel](../../corpus_sets/daily_panel.txt)
  that have a smaller via for at least one net: `esp32-c3-iot-sensor-board` (2 nets), `espuino-mini4l`, `gekkio-gb-bench-g1` (4 nets),
  `glasgow-revc3`, `healthypi-move-main`, `luxdmx`, `mushak-micromouse`, `open-can-keypad` (13 nets), `otter-iron`,
  `twistedfields-rp2040-base` and `twistedfields-rp2040-debugger`.
- **The other 9 boards of the panel** run with one order. The step has no smaller via there, so the stages of the router must be the same
  in both versions. Their open connections do not count: a run that the time limit ends can differ by chance.
- `ottercast-audio-v2` runs with three orders, as extra evidence only.

`cynthion` is not in the trial. Its via of 0.4572 mm is already near the 0.45 mm that costs nothing extra, so the step does nothing. The
0.41 mm via that joined its closed balls in the comparison has an extra price.

**The rule.** Keep the step only if all of these hold:

1. The total of open connections on the 11 boards falls (KiCad's count, all orders together. Where KiCad stops counting at 499, the
   count of the router).
2. No board gets worse in open connections or routing errors. A board is worse if its mean over the orders rises by more than the
   larger of two values: the spread of the old version (largest minus smallest result) and 0.5. So one more in one of three
   orders does not fail a board whose old results are all equal. If this happens on two or more boards, it does count.
3. No finished board becomes unfinished. A board is finished if it has no open connection and no routing error in all three orders. It
   becomes unfinished if it has one or the other in two or more orders. If two or more finished boards each lose one order, that
   counts too.
4. The stages are the same on the 9 other boards.

We changed points 2, 3 and 4 and the choice of runs on 2026-12-23, before the first run.

```bash
python docs/design/trials/small_via/trial.py run OLD NEW CORPUS OUT
python docs/design/trials/small_via/trial.py table OUT
```
