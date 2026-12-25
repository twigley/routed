# motor_driver

**Warning:** This board is an example, not a proven design. We checked the circuit against the data sheets by reading, see the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md). Nobody built or tested it. Check the circuit again before you use any part of it.

Driver for two brushed DC motors. Two DRV8871, 6.5 V to 45 V, 2 A each, fuse, TVS diode for small transients only, bulk capacitor.

- Copper layers: 2 (1.6 mm FR4, 35 um copper)
- Rules file: `rules.yaml`, give it with `-c`
- Time budget: 5m

## What it shows

- A high current (4 A supply, 2 A for each motor) that needs wide tracks
- Wide tracks that must neck down at pads with 1.27 mm pitch
- Thermal pads with vias, which join the ground pours on both layers

## What to check in the routed board

- `all_routed`: All connections are routed and KiCad DRC has no error
- `width_current`: VM_RAW and VM are 2.0 mm wide or wider (4 A, 35 um copper, 10 C rise), OUT nets 1.0 mm or wider, except necks shorter than 3 mm at U1 and U2
- `thermal`: Pad 9 of U1 and U2 joins the ground pour on F.Cu and B.Cu. The pour under each driver is not cut by tracks
- `decoupling`: C2 and C3 connect to pin 5 (VM) and to ground within 5 mm
- `vm_path`: VM goes from F1 to C1 and then to both drivers. A layer change of VM uses two or more vias

## Last result

Copperway at commit `da2d1db`, on the CPU of a laptop with 4 threads, budget 5m:

- 44 connections, 0 open, 0 KiCad DRC errors, 71 s.
- Message: NOT READY TO ORDER: below what jlcpcb can make: the input design: plated pad annular ring 0.15 mm, minimum 0.18 (12x).
- Note from the router: narrower than the net class width: /OUT1A 1.06 mm (down to 0.25 mm wide), /OUT1B 1.58 mm (down to 0.25 mm wide), /OUT2B 1.3 mm (down to 0.25 mm wide), /VM 6.45 mm (down to 0.25 mm wide).

The routed board is `routed/motor_driver.kicad_pcb`.

## Notes on the result

- The fab check says "plated pad annular ring 0.15 mm, minimum 0.18 (12x)". These are the thermal vias inside the
  KiCad library footprint of U1 and U2 (0.5 mm pads with 0.2 mm holes). They are in the input board, not from the router.
  Choose a fab that makes them, or change the footprint.
- VM is narrower than the 2.03 mm for 4 A on 6.45 mm of its length, down to 0.25 mm wide: beside pin 5 of U1 and U2,
  where the next pins leave no room, and on the way to C2 and C3. The motor nets OUT1A (1.06 mm), OUT1B (1.58 mm) and
  OUT2B (1.3 mm) are also narrower than the class width in short pieces. The router gives each piece the widest track
  that fits. Each driver takes 2 A (the data sheet gives 2 A RMS), which needs 0.78 mm. Look at the narrow pieces and
  add a pour of VM where the board has room.
- The data sheet of the DRV8871 gives a trip current of 2.2 A to 2.6 A with the 27k resistors. The board is rated for
  2 A for each motor, not for 2.5 A, and D1 clips small transients only.

The files and the scripts are described in the [list of example boards](../README.md).
