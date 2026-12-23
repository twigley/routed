# Differential pairs side by side: causes, limits and measurement

Status: measurement running, 2026-12-23. For developers. A differential pair is two tracks that carry one signal and run side
by side. The document uses `coupled` for the length on which the two tracks run on one layer at no more than 1.5 times their gap.

## Rule for the change, set before the measurement

We compare commit `5ab12a4` (old) with `e868ac6` (new). `scripts/compare_versions.py spread --drc` routes each board with three
orders of the connections. The boards are `usbc_uart`, `rp2040_4layer`, `fpga_bga_6layer` and the ten development boards with
pairs that have the fewest connections. `bm-badge-purplewizard-art-spells` is left out, because one pair pass takes more
than 10 minutes on this computer. We use no held-out board.

We keep the change only if all four points hold:

1. The coupled share of the pairs, as a mean over the boards, is higher. No board loses more than the spread between its orders.
2. KiCad finds no more open connections in total. No board has more than the spread between its orders explains.
3. KiCad finds no new kind of routing error, and not more routing errors in total.
4. A board without pairs goes through the same stages (`compare_versions.py stages`).

A first measurement, of `d3cbf3f`, stopped after three runs of `usbc_uart`: the pair was coupled less than before (18 %, old 28 %),
because a supply connection ripped it. `e868ac6` holds the correction. The rule did not change.

Note, written before the runs that it names: the development boards ran with a search time of 100 s. On `antmicro-m2-pcie-adapter`
(old 13, 15 and 12 open connections, new 19, 16 and 15) and `twistedfields-rp2040-debugger` (3, 4 and 5; 6, 5 and 6) all runs
stopped at the limit with unsettled conflicts. These two boards run again with 400 s and 300 s. The benchmark uses 300 s.
Those runs decide point 2 for them.

Second note, also written before its runs: `machdyne-werkzeug` breaks point 1 with 100 s (coupled share 0.36, new 0.26). All its runs
stopped at the limit, and the step that couples the pairs again got no time (0.0 s in a trace). It runs again with 300 s, and
that result decides point 1 for it.

Third note, before its runs: with 300 s, `machdyne-werkzeug` passes point 1 (0.36, new 0.38), but the new version leaves 1, 0 and 1
connections open and the old one none. The open net is `/GPIO8`, not beside a pair. The three orders gave the old version the same run
three times (706 rounds each), so they are one sample. `trials/escape/perturbed.py` changes the costs by up to 1 %, which gives different
runs. Both versions run with its seeds 1 to 4 and 300 s. Point 2 fails for the board if the new version has more open connections in total.
