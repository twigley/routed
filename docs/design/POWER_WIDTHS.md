# Power-net track widths: designer against Copperway

Status: reference. This is a measurement of 2026-12-06 on three boards: the routing of the designer against the output of
the Copperway GPU router. It is a snapshot. We did not run it again. `<corpus>` and `<out>` stand for local folders with
boards and run results.

How to read the tables:

- **D** is the designer board. **P** is the Copperway board.
- `netclass w` is the track width of the netclass in mm. `zone D/P` shows whether a pour exists on the net in the
  designer board and in the Copperway board (Y or -).
- `D len` and `P len` are the track length of the net in mm. `min/med/max` are the track widths in mm.
- The last column is "yes" when the median width of Copperway is at least the median width of the designer.
- Each board has a second table. It lists the longest Copperway power tracks that are thinner than the designer median
  for the same net, with the nearest pad of any net.


### werkzeug

designer `<corpus>/machdyne-werkzeug/werkzeug.kicad_pcb`

Copperway `<out>/compare_weave/werkzeug/copperway/werkzeug.kicad_pcb`

| net | netclass w | zone D/P | D len mm | D min/med/max | P len mm | P min/med/max | P med >= D med |
|---|---|---|---|---|---|---|---|
| /VBUS | 0.15 | -/- | 17.3 | 0.50/0.50/0.50 | 16.1 | 0.15/0.50/0.50 | yes |
| GND | 0.15 | Y/Y | 53.5 | 0.25/0.50/0.50 | 223.6 | 0.15/0.50/0.50 | yes |

Nets in both with P median >= D median: 2/2. P power length thinner than designer's median on same net: 67.9 of 239.7 mm (28.3%).

Longest Copperway power segments thinner than the designer's median for that net:

| net | len mm | P w | D med w | layer | at (x,y) | nearest pad (net) | dist mm |
|---|---|---|---|---|---|---|---|
| GND | 2.48 | 0.15 | 0.5 | B.Cu | 118.9,116.5 | U2.4 (GND) | 2.36 |
| /VBUS | 2.46 | 0.15 | 0.5 | F.Cu | 138.3,127.2 | J3.2 (/USB2_CONN_DN) | 1.78 |
| GND | 2.15 | 0.15 | 0.5 | F.Cu | 120.2,135.0 | Y1.2 (GND) | 1.73 |
| GND | 1.99 | 0.15 | 0.5 | F.Cu | 118.1,142.9 | PMOD1.12 (/PWR3V3) | 3.08 |
| GND | 1.70 | 0.15 | 0.5 | F.Cu | 123.1,115.0 | C14.1 (/PWR3V3) | 1.35 |
| GND | 1.70 | 0.15 | 0.5 | B.Cu | 128.2,120.1 | U1.43 (/PWR3V3) | 1.61 |
| GND | 1.59 | 0.15 | 0.5 | F.Cu | 116.1,129.1 | C12.2 (GND) | 2.35 |
| GND | 1.41 | 0.15 | 0.5 | B.Cu | 125.5,127.5 | U1.23 (/PWR1V1) | 0.92 |
| GND | 1.37 | 0.15 | 0.5 | B.Cu | 126.0,133.4 | C6.2 (GND) | 0.97 |
| GND | 1.29 | 0.15 | 0.5 | F.Cu | 138.8,113.6 | R12.1 (/SW_HOST) | 0.81 |
| GND | 1.22 | 0.15 | 0.5 | F.Cu | 126.3,124.4 | U1. () | 0.63 |
| GND | 1.22 | 0.15 | 0.5 | F.Cu | 124.4,123.7 | U1.57 (GND) | 0.64 |

### pic-programmer

designer `tests/fixtures/pic_programmer/pic_programmer.kicad_pcb`

Copperway `<out>/compare_weave/pic-programmer/copperway/pic-programmer.kicad_pcb`

| net | netclass w | zone D/P | D len mm | D min/med/max | P len mm | P min/med/max | P med >= D med |
|---|---|---|---|---|---|---|---|
| /pic_sockets/VCC_PIC | 0.5 | -/- | 292.5 | 0.35/0.50/0.50 | 168.6 | 0.25/0.50/0.50 | yes |
| GND | 0.8 | Y/Y | 0 | - | 457.6 | 0.25/0.80/0.80 |  |
| VCC | 0.8 | -/- | 162.4 | 0.80/0.80/0.80 | 137.8 | 0.25/0.80/0.80 | yes |

Nets in both with P median >= D median: 2/2. P power length thinner than designer's median on same net: 37.5 of 306.4 mm (12.2%).

Longest Copperway power segments thinner than the designer's median for that net:

| net | len mm | P w | D med w | layer | at (x,y) | nearest pad (net) | dist mm |
|---|---|---|---|---|---|---|---|
| VCC | 6.45 | 0.25 | 0.8 | F.Cu | 111.8,112.6 | U2.14 (VCC) | 3.81 |
| /pic_sockets/VCC_PIC | 5.00 | 0.25 | 0.5 | F.Cu | 210.9,69.3 | P2.8 (GND) | 3.32 |
| /pic_sockets/VCC_PIC | 3.72 | 0.25 | 0.5 | F.Cu | 202.9,116.5 | U5.4 (/VPP{slash}MCLR) | 5.12 |
| VCC | 2.67 | 0.25 | 0.8 | F.Cu | 135.7,81.8 | C3.2 (GND) | 1.59 |
| /pic_sockets/VCC_PIC | 2.29 | 0.25 | 0.5 | F.Cu | 207.9,116.8 | U5.4 (/VPP{slash}MCLR) | 1.26 |
| /pic_sockets/VCC_PIC | 2.29 | 0.25 | 0.5 | F.Cu | 207.7,67.3 | P2.7 (unconnected-(P2-Pad7)) | 1.25 |
| VCC | 2.02 | 0.25 | 0.8 | F.Cu | 138.3,85.9 | R14.1 (VCC) | 1.91 |
| VCC | 1.92 | 0.25 | 0.8 | F.Cu | 106.4,121.9 | D3.1 (Net-(D2-A)) | 1.56 |
| VCC | 1.14 | 0.25 | 0.8 | F.Cu | 106.9,120.2 | D3.1 (Net-(D2-A)) | 2.03 |
| VCC | 0.99 | 0.25 | 0.8 | F.Cu | 139.1,87.1 | R14.1 (VCC) | 0.56 |
| VCC | 0.88 | 0.25 | 0.8 | F.Cu | 108.3,112.2 | D4.1 (VCC) | 0.51 |
| /pic_sockets/VCC_PIC | 0.88 | 0.25 | 0.5 | F.Cu | 181.0,117.8 | U1.4 (GND) | 2.14 |

### am32 (out/review/2-am32/designer)

designer `<corpus>/am32-esc-development-board/vimdrones_esc_development_board.kicad_pcb`

Copperway `<out>/review/2-am32/designer/vimdrones_esc_development_board.kicad_pcb`

| net | netclass w | zone D/P | D len mm | D min/med/max | P len mm | P min/med/max | P med >= D med |
|---|---|---|---|---|---|---|---|
| GND | 0.13 | Y/Y | 0.1 | 0.13/0.13/0.13 | 38.0 | 0.13/0.50/0.50 | yes |
| VDD | 0.13 | Y/- | 19.2 | 0.13/0.13/0.23 | 50.9 | 0.13/0.50/0.50 | yes |

Nets in both with P median >= D median: 2/2. P power length thinner than designer's median on same net: 0.0 of 88.9 mm (0.0%).

Longest Copperway power segments thinner than the designer's median for that net:

| net | len mm | P w | D med w | layer | at (x,y) | nearest pad (net) | dist mm |
|---|---|---|---|---|---|---|---|
