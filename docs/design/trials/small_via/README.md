# A smaller via for connections that are still open after the search

Status: trial, prepared on 2026-12-23, not yet run on the graphics card. The rule below is fixed before the first run.

**The idea.** After the search, an open connection may try again with a smaller via, within the limits of the project and of the fab
([Smaller vias](../../../REFERENCE.md#smaller-vias)). It came from the
comparison with KiCadRoutingTools. A test with a smaller via for all nets took `ottercast-audio-v2` from 30 to 15 open connections.

**The runs.** The 20 boards of the [daily panel](../../corpus_sets/daily_panel.txt), three connection orders, a budget of 300 seconds, both versions on
the same machine, one run at a time. `cynthion` and `ottercast-audio-v2` run too, as extra evidence only.

**The rule.** Keep the step only if all of these hold:

1. The total of open connections on the panel falls (KiCad's count, all orders together).
2. No board gets more open connections or more routing errors than its own spread. We compare the means over the orders. The
   spread is the largest minus the smallest result of the old version.
3. No board that the old version connects in all orders has an open connection.

**Where the step can act.** The panel has 9 boards with a smaller via for many or all nets: `espuino-mini4l`, `glasgow-revc3`,
`healthypi-move-main`, `luxdmx`, `mushak-micromouse`, `open-can-keypad` (some nets), `otter-iron`, `twistedfields-rp2040-base` and
`twistedfields-rp2040-debugger`. Two more boards have it for a few nets. On `cynthion` there is none: its via of 0.4572 mm is
already near the 0.45 mm that costs nothing extra. The 0.41 mm via that joined its closed balls in the comparison has an extra price.

```bash
python docs/design/trials/small_via/trial.py run OLD NEW CORPUS OUT
python docs/design/trials/small_via/trial.py table OUT
```
