# Real-board test: OpenESC dual_smd, routed from scratch

Status: reference (developer example). The commands are current as of 2026-12-21: both use the GPU router, which reads
the `via_necks` rule since then. The results below are from 2026-11-24 and used the legacy router. This is not a beginner example. For your first board, follow the
[user guide](../../docs/USER_GUIDE.md).

The test uses a finished board: 6 layers, 31 x 21 mm, 0201 parts, 0.1 mm clearance. The scripts strip the board back to
its power copper and then route it without supervision. The board itself lives in the OpenESC repository. Nothing here
changes it.

Do not use the "hand" placement of this board (in [Known gaps](../../docs/design/GAPS.md)) as a human reference. An
earlier Claude session made that layout.

## Route the stripped board

This command uses the GPU router. The recorded result below came from the legacy router (add `--router portfolio`
and `[--workers N]` to run that one).

```bash
export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
python examples/openesc_dual_smd/prep.py <OpenESC>/hardware/dual_smd/kicad/dual_esc.kicad_pcb .work/dual_smd
PCBROUTE_REFILL_POURS=1 pcbroute auto .work/dual_smd/scratch.kicad_pcb -c examples/openesc_dual_smd/rules.yaml \
    -o .work/dual_smd/run --budget 30m
```

`prep.py` needs no engine: without one, KiCad 10's DRC finds the dangling vias.

## Place from the schematic

Use a frame, as in the [user guide](../../docs/USER_GUIDE.md). The script `make_frame.py` keeps only the parts that a
designer would pin: FETs, shunts and wiring pads. `--pin REGEX` changes this choice.

```bash
python examples/openesc_dual_smd/make_frame.py .work/dual_smd/scratch.kicad_pcb .work/dual_smd/frame.kicad_pcb
pcbroute auto <OpenESC>/hardware/dual_smd/kicad/dual_esc.kicad_sch --frame .work/dual_smd/frame.kicad_pcb \
    --both-sides -c examples/openesc_dual_smd/rules.yaml -o .work/dual_smd/run_sch --budget 30m
```

`rules.yaml` holds only a `via_necks` rule. See [Via necks](../../docs/USER_GUIDE.md#via-necks).

`examples/bench/m9_suite.yaml` runs the same cases as a placement A/B suite. Its header lists what it needs. Run it with
`python -m pcbroute.bench.suite examples/bench/m9_suite.yaml .work/bench/m9`.

## Files and settings

- `PCBROUTE_REFILL_POURS=1`: a clash of new copper with a pour counts as resolved by the refill. The final `kicad-cli`
  check refills the pours before it judges the board, and it saves the refilled board. `pcbroute auto` sets this
  variable to 1 by default. Set it to 0 to keep the benchmark protocol of PCBWorld.
- `rules.yaml`: the low-side bus via rule of the board (`via_necks`, see `pcbroute/router/necks.py`), without its
  isolated-via fallback.

## Results

Test setup: laptop with a Core Ultra 7 258V, 7 workers (the default is cores - 1), 30 minutes, 2026-11-24, legacy
router.

- 172 of 227 connections routed.
- 0 DRC errors (engine, and KiCad 10 after the refill) and 0 bus-rule violations.
- Not routed: +3V3, the phase-node hops, VBAT, a few gate nets and long signal nets.
- The results vary by about +/-8 connections between runs. More workers and more time for each attempt help.

A dense board like this one stays incomplete. See the [limitations](../../docs/LIMITATIONS.md).
