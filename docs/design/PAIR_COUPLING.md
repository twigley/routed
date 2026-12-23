# Differential pairs side by side: causes, limits and measurement

Status: measurement running, 2026-12-23. For developers. A differential pair is two tracks that carry one signal and run side
by side. The document uses `coupled` for the length on which the two tracks run on one layer at no more than 1.5 times their gap.

## Rule for the change, set before the measurement

We compare commit `5ab12a4` (old) with `d3cbf3f` (new). `scripts/compare_versions.py spread --drc` routes each board with three
orders of the connections. The boards are `usbc_uart`, `rp2040_4layer`, `fpga_bga_6layer` and the ten development boards with
pairs that have the fewest connections. `bm-badge-purplewizard-art-spells` is left out, because one pair pass takes more
than 10 minutes on this computer. We use no held-out board.

We keep the change only if all four points hold:

1. The coupled share of the pairs, as a mean over the boards, is higher. No board loses more than the spread between its orders.
2. KiCad finds no more open connections in total. No board has more than the spread between its orders explains.
3. KiCad finds no new kind of routing error, and not more routing errors in total.
4. A board without pairs goes through the same stages (`compare_versions.py stages`).
