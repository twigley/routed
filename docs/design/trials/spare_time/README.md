# Trial: the time left at the end, for the open connections

Status: passed, and in the router (2026-12-24). For developers.

**The change.** Two steps for a board that still has open connections after the clean-up passes ([reasons](../../OPEN_REASONS.md)):

- **The last try** searches each open connection once more, then on the whole board. It moves no other track.
- **The spare time** goes back to the legal board before the clean-up. It tries the open connections in other orders until the time ends.
  The result replaces the finished board only if it has fewer open connections.

A complete board runs neither step.

**The arms.** "Old" is commit `f541f49`. "New" is the same commit with the two steps. 300 s, on rented GPUs (NVIDIA A10), with both arms of a board on the same machine.

**The boards.**

- Three orders: `buspirate5-rev10`, `hackrf-one`, `composermidicv`, `fcd-0003-1s-xplorer64`, `mm32-clion-project`, `okhi`, `asac-fc`,
  `hair-electrolysis-machine-hardware`, `mikoto-nrf52840`, `twistedfields-rp2040-debugger`, `bm-badge-purplewizard-art-spells`,
  `openrpncalc`, `moteus-r5` and `healthypi-move-main`.
- One order, as a check: `adeptble`, `otter-iron` and `anthracite` (complete), and `zynq-som-pinguz` (no time left).

**The rule, written before the first run.** Keep the change only if all of these hold:

1. The open connections of the first 14 boards together fall by 10 % or more (KiCad's count, mean over the orders).
2. No board gets worse by more than the larger of 0.5 and the spread of the old arm, in open connections and in routing errors.
3. No board that connects in all orders with the old version has open connections in two or more orders with the new one.
4. The complete check boards stay complete, and their search takes no more than 10 % longer.
5. No run takes longer than its budget plus the time of KiCad's check in the old arm.

## Result: passed

| Point | Result |
|---|---|
| 1. Open connections of the 14 boards (mean over the orders) | 44.3 to 26.7, 40 % fewer |
| 2. Boards that get worse | None, in open connections and in routing errors |
| 3. Boards that lose a complete route in two or more orders | None |
| 4. The complete check boards | Still complete. Their search was not longer (17, 5 and 30 s) |
| 5. Runs over the budget | None longer than the old arm |

These boards changed:

| Board | Open, old | Open, new |
|---|---|---|
| `bm-badge-purplewizard-art-spells` | 3, 1, 0 | 0, 1, 0 |
| `fcd-0003-1s-xplorer64` | 13, 4, 13 | 7, 2, 9 |
| `mikoto-nrf52840` | 0, 4, 3 | 0, 0, 0 |
| `mm32-clion-project` | 0, 0, 6 | 0, 0, 1 |
| `moteus-r5` | 19, 26, 20 | 12, 15, 15 |
| `openrpncalc` | 2, 0, 1 | 0, 0, 0 |
| `zynq-som-pinguz` | 52 | 48 |

The other boards gave the same counts: `adeptble`, `anthracite`, `asac-fc`, `buspirate5-rev10`, `composermidicv`, `hackrf-one`, `hair-electrolysis-machine-hardware`, `healthypi-move-main`, `okhi`, `otter-iron`, `twistedfields-rp2040-debugger`.

- `zynq-som-pinguz` had no time left, so its change is chance.
- The spare time ran in 25 of 46 runs, and its result replaced the finished board in 7. The last try connected 21 connections.
- Runs with open connections take longer: up to 45 s on `moteus-r5`.
- `rows.jsonl` also has the failed runs of `hackrf-one`: a fault of the script, which did not send the board. They ran again.
