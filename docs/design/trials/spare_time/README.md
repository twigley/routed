# Trial: the time left at the end, for the open connections

Status: running (2026-12-24). For developers.

**The change.** Two steps for a board that still has open connections after the clean-up passes ([reasons](../../OPEN_REASONS.md)):

- **The last try** searches each open connection once more, then on the whole board. It moves no other track.
- **The spare time** goes back to the legal board before the clean-up. It tries the open connections in other orders until the time ends.
  The result replaces the finished board only if it has fewer open connections.

A complete board runs neither step.

**The arms.** "Old" is commit `f541f49`. "New" is the same commit with the two steps. 300 s, each board on one computer with both arms.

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
