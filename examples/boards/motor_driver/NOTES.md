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
