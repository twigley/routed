# Differential pairs side by side: causes, limits and measurement

Status: design note, 2026-12-23. For developers. A differential pair is two tracks that carry one signal and run side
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

## Result

Share: coupled length of both halves, divided by all copper of the pairs, mean of three orders (lowest to highest). Apart: length of
each half that is not coupled, all pairs together. Open and errors: KiCad's count for each order. All runs used the CPU of one laptop
that other work shared.

| Board | Time limit | Share old | Share new | Apart old, new (mm) | Open old | Open new |
|---|---|---|---|---|---|---|
| `usbc_uart` | 200 s | 0.25 (0.18 to 0.28) | 0.30 (0.27 to 0.35) | 12.8, 11.8 | 0, 0, 0 | 0, 0, 0 |
| `rp2040_4layer` | 200 s | 0.32 (no spread) | 0.58 (no spread) | 16.3, 9.6 | 0, 0, 0 | 0, 0, 0 |
| `fpga_bga_6layer` | 400 s | 0.74 (0.70 to 0.76) | 0.76 (0.74 to 0.77) | 40.7, 38.2 | 67, 66, 67 | 65, 58, 69 |
| `antmicro-m2-pcie-adapter` | 400 s | 0.05 (0.00 to 0.11) | 0.20 (0.13 to 0.31) | 151.9, 115.2 | 14, 14, 13 | 11, 15, 13 |
| `okhi` | 100 s | 0.16 (0.14 to 0.19) | 0.46 (0.42 to 0.52) | 34.0, 22.1 | 3, 2, 4 | 3, 2, 3 |
| `clearbell-clearbell-v0-2-innen` | 100 s | 0.27 (no spread) | 0.46 (0.45 to 0.49) | 38.9, 34.7 | 0, 0, 0 | 0, 0, 0 |
| `esp32-c3-iot-sensor-board` | 100 s | 0.08 (no spread) | 0.07 (no spread) | 6.5, 5.8 | 0, 0, 0 | 0, 0, 0 |
| `twistedfields-rp2040-debugger` | 300 s | 0.53 (no spread) | 0.79 (no spread) | 8.4, 3.7 | 1, 1, 1 | 1, 1, 1 |
| `asac-fc` | 100 s | 0.23 (0.05 to 0.34) | 0.26 (0.11 to 0.50) | 23.0, 17.3 | 6, 3, 6 | 5, 3, 7 |
| `mnt-reform2-trackball2` | 100 s | 0.34 (no spread) | 0.59 (no spread) | 12.6, 7.8 | 3, 2, 3 | 4, 2, 2 |
| `mikoto-nrf52840` | 100 s | 0.04 (0.00 to 0.07) | 0.00 (no spread) | 11.1, 16.6 | 10, 9, 7 | 13, 9, 8 |
| `otter-iron` | 100 s | 0.17 (no spread) | 0.14 (0.11 to 0.21) | 12.1, 24.7 | 3, 4, 3 | 1, 0, 1 |
| `machdyne-werkzeug` | 300 s | 0.36 (no spread) | 0.38 (no spread) | 16.5, 15.1 | 0, 0, 0 | 1, 0, 1 |
| Mean, or sum of the means | | 0.27 | 0.38 | | 104.1 | 99.8 |

On `otter-iron` and `mikoto-nrf52840` the old version left one half of the USB pair open in each run. The new version connects it on
`otter-iron` in all three runs, so there is more copper to couple: 5.1 mm coupled before, 8.2 mm now.

With 100 s, the boards that we ran again gave: `antmicro-m2-pcie-adapter` share 0.03 and 0.25, open 13, 15, 12 and 19, 16, 15;
`twistedfields-rp2040-debugger` 0.58 and 0.78, open 3, 4, 5 and 6, 5, 6; `machdyne-werkzeug` 0.36 and 0.26, open 0, 6, 5 and 3, 1, 4.

`machdyne-werkzeug` with changed costs (seeds 1 to 4, 300 s): the old version left 3, 0, 1 and 0 connections open in KiCad, the new one
0, 1, 2 and 4. The totals are 4 and 7.

Against the rule:

| Point | Result |
|---|---|
| 1. More coupled length | Met as a mean (0.27 to 0.38). Not met to the letter on `otter-iron` (0.17 to 0.14, no spread before), where the old version left half of the pair open |
| 2. No more open connections | Met in total (104.1 to 99.8). **Not met on `machdyne-werkzeug`**: 7 against 4 in the test that we set in advance |
| 3. No more routing errors | No new kind. One more skew error on `fpga_bga_6layer` in three runs (20 to 21). All other boards are equal |
| 4. Boards without pairs | Met: `sensor_node`, `adc_frontend`, `macropad_4x4`, `hardware-gatedriver` and `imu-array-sensor` go through the same stages |

**So the change is not kept.** Four runs of each version do not prove that `machdyne-werkzeug` became worse (1.0 against 1.75 open, with
runs from 0 to 4). But we set the rule before the test. The change is in the history of this branch: `93b0367`, `d3cbf3f` and
`e868ac6`, with its tests. The router code is again that of `5ab12a4`.

If the owner prefers the coupling, `git checkout e868ac6 -- copperway/router/route.py` brings the router part back. A better next step is a smaller change: the class width that counts twice
(cause 1) touches only pairs with a class width, and `machdyne-werkzeug` has none. It needs its own measurement, with changed costs and
not with orders only. That change passed its test on 2026-12-24 and is in the code: see the [pair width trial](trials/pair_width/README.md). Only 19 of 51
development boards with pairs have a pair class width, so it cannot give the whole gain of the table above.

## Causes

We measured each piece of the pairs on the routed boards of 2026-12-23 and looked at pictures of them.

| Board, pair | Length of each half | Coupled | Main pieces where the tracks are apart |
|---|---|---|---|
| `usbc_uart`, `USB_D` | 16.4 and 17.2 mm | 3.2 mm | The ESD part U1 (pads 1.9 mm apart), the loops between the doubled pads of J1, a crossing after U1 with two vias, a tuning bump on the coupled part |
| `rp2040_4layer`, `USB_CON_D` | 14.4 and 14.5 mm | 4.9 mm | Two tuning bumps, 1.2 mm in open space, the crossing at R1 and R2, the loops at J1 |
| `rp2040_4layer`, `USB_D` | 9.6 mm | 3.0 mm | The crossing at R1 and R2 with two vias, a tuning bump, open space |

Where coupling is not possible for the router:

- **At the ESD part and the resistors.** The pads of one part are farther apart than the gap.
- **At the crossings.** On `usbc_uart`, U1 has D- above D+, and U2 has D+ above D-. On `rp2040_4layer`, the resistor of D+ is on the
  right, but the D+ pads of J1 and U1 are on the left. One half must go around the other, or under it. The circuit or the
  placement causes this. A person exchanges the two channels of U1, or the places of R1 and R2.
- **In the loops of the USB-C connector.** The pads alternate (D-, D+, D-, D+). One loop is inside and one is outside.

Where a person does better, and the fault is in the router (the trial corrects all five, but it is not in the code):

1. **A class width counted twice.** The footprint of the partner holds the class width of this net already. The search widens
   it again. On `rpi-rp2350a-minimal` (0.8 mm wide) the nearest way was 0.48 mm from the partner and not 0.15 mm. That is outside
   the band where a net follows its partner, so a pair with a class width could not be coupled at all.
2. **The same bonus at the gap and farther out.** Two cells more were as cheap as the gap. A diagonal ran at more than 1.5 gaps.
3. **A fixed pad of a doubled connector.** The connection used the two nearest pads, which are the outer ones on `usbc_uart`.
4. **Tuning bumps on the coupled part.** A bump of 1 mm takes 1 mm of coupling from both halves.
5. **A ripped pair was not put back.** A connection without a way rips the held pair. The router then routed each half alone, and
   `_couple` compared only the cost of the new way. On `usbc_uart` it made the coupling worse (5.9 mm to 3.9 mm).

On an empty board, with 13 development boards and two samples, the code couples 149 mm of 891 mm (17 %). With causes 1 to 4 corrected it is
477 mm of 971 mm (49 %).

## What the check measures

The check in `copperway/verify/si_rules.py` had three measuring faults. We corrected them and kept the limits (80 % and 0.5 mm):

- Each short track gave one sample too many. On `usbc_uart` the check counted 26.3 mm of a net that has 16.35 mm.
- It looked at one half of the pair only.
- It compared all copper of the two nets, with the loops at the connector. Now it compares the length between the parts that both
  nets join, and two series resistors count as one part. The 0.88 mm of `usbc_uart` becomes 0.04 mm. `rp2040_4layer` had a difference of 2.09 mm
  between J1 and the resistors that the old check showed as 0.03 mm. So the correction works in both directions.

Vias still count as zero length (see the [known gaps](GAPS.md#routing)).

## What the sources ask for

| Source | Coupling | Length difference |
|---|---|---|
| [USB 2.0 specification](https://www.usb.org/document-library/usb-20-specification), 7.1.3 and 7.1.6.2 | None in millimetres. The differential impedance must be 70 to 110 ohm. A single part of the way may be outside for 800 ps on the measuring screen (twice the 400 ps rise time), all parts together within a window of 1.4 ns. These are times there and back | The cable may add less than 100 ps. No limit for the board |
| [TI SPRAAR7J](https://www.ti.com/lit/an/spraar7j/spraar7j.pdf), 3.3 and Table A-1 | Route pairs in parallel. The tracks part at a package and at connector pins "as short as possible", and the breakout ends within 0.25 inches (6.35 mm) of the package | 50 mil (1.27 mm) for USB 2.0. Put the bumps at the end where the lengths differ |
| [TI SPRABT8](https://www.ti.com/lit/pdf/sprabt8) | None | 150 mil (3.8 mm) for USB 2.0 |
| [Renesas R01AN4964](https://www.renesas.com/eu/en/document/apn/rza2m-group-guidelines-high-speed-usb20-board-design-r01an4964ej0120) | None | 2 mm |
| [KiCad 9 manual](https://docs.kicad.org/9.0/en/pcbnew/pcbnew.html), custom rules | `diff_pair_uncoupled` is a maximum length in millimetres. KiCad has no default for it and no share in percent | `skew` with `within_diff_pairs`, no default |

No source asks for a share of the length. 400 ps one way is about 65 mm of track (about 6 ps for each mm, our estimate). So a pair of
16 mm is far inside the USB 2.0 limits, also when it is not coupled. We read the text of the specification in a copy on another site.

The designers of the 13 development boards do not reach 80 % on short pairs either. We measured their tracks with the corrected
check, at the gap that each designer used most. Of their 20 USB pairs, 6 reach 80 %. On 14 of them each half is apart for at
most 6.35 mm.

## Proposal for the limit (not done, for the owner)

Accept a pair if it is coupled on 80 % of its length **or** if each half is apart for at most 6.35 mm in total. The length comes
from TI SPRAAR7J. Our form is stricter: TI allows 6.35 mm at each package, we would count all pieces together, bumps and loops
included. Keep 0.5 mm for the length difference: it is stricter than all sources for USB 2.0, and other signals need less than USB.

What changes with this proposal, measured on the runs above. Without the trial router no pair changes its verdict:

- `rp2040_4layer`: both USB pairs pass with the router of the trial. Each half is apart for at most 4.6 mm and 6.1 mm. With the code as it is (6.8 mm and 9.6 mm) they
  still fail. This is right: the pairs are together from pad to pad, and only the crossings, the loops and one bump are left. The
  board still misses its impedance rule beside the pads.
- `usbc_uart`: the pair still fails (11.5 to 12.6 mm). The crossing of its circuit causes most of this.
- `fpga_bga_6layer`: no pair that fails now passes (6.4 mm and more).

## Open

- **Crossings in the samples.** Done on 2026-12-23, after the runs of this document: the two channels of U1 on `usbc_uart` are exchanged, and
  R1 and R2 on `rp2040_4layer` changed places and are turned. The numbers here are of the old boards. For the new ones, read
  the [sample circuit check](../release/SAMPLE_CIRCUIT_CHECK.md#two-boards-without-a-crossing-in-the-usb-pair-2026-12-23-later).
- **Who gives way in legalisation.** A connection without a way still rips the held pair (`self.locked = set()`). In the trial the pair goes
  back afterwards if there is time and at most 8 connections must move (`_put_back`). On `usbc_uart` it did not work in two of
  three orders. On `fpga_bga_6layer` with 400 s the search ended before this step, so we did not measure the change for the pairs that
  a longer run takes apart.
- **Vias in the length.** The tuning and the check count a via as zero, KiCad counts it. The skew errors of `fpga_bga_6layer` come from this.
- **Series resistors in the length tuning.** Corrected on 2026-12-23, see the [pair trial](trials/pair_width/README.md). Before, the tuning compared all copper of `USB_CON_D+` and `USB_CON_D-` on `rp2040_4layer`, loops included, and
  left a real difference of 2.09 mm between J1 and the resistors. Now the tuning and the check use the same length.
