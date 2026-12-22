# Real-board test: OpenESC dual_smd, routed from scratch

Status: reference (developer example). The commands and the result are current as of 2026-12-21. This is not a
beginner example. For your first board, follow the [user guide](../../docs/USER_GUIDE.md).

The test uses a finished board: 6 layers, 31 x 21 mm, 0201 parts, 0.1 mm clearance. The scripts strip the board back to
its power copper and then route it without supervision. The board itself lives in the OpenESC repository. Nothing here
changes it.

Do not use the "hand" placement of this board (in [Known gaps](../../docs/design/GAPS.md)) as a human reference. An
earlier Claude session made that layout.

## Route the stripped board

The first step strips the board. The second step routes it with the GPU router.

```bash
export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
python examples/openesc_dual_smd/prep.py <OpenESC>/hardware/dual_smd/kicad/dual_esc.kicad_pcb .work/dual_smd
PCBROUTE_REFILL_POURS=1 pcbroute auto .work/dual_smd/scratch.kicad_pcb -c examples/openesc_dual_smd/rules.yaml \
    -o .work/dual_smd/run --budget 30m
```

`prep.py` needs KiCad 10 (`kicad-cli`) only. Its DRC finds the vias that the removed tracks left dangling.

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
  variable to 1 by default. Set it to 0 to keep the old fills.
- `rules.yaml`: the low-side bus via rule of the board (`via_necks`, see `pcbroute/router/necks.py`), without its
  isolated-via fallback.

## Results

Test setup: one run on 2026-12-21 on a CUDA machine (RTX 3070 Laptop GPU with 8 GB, device `cuda`, KiCad 10.0.8),
`pcbroute auto` with `-c examples/openesc_dual_smd/rules.yaml`, `--budget 30m`. The run was alone on the machine. The
record is in [the confirmation runs](../../docs/design/CONFIRM_2026-12-21.md).

- 2 of 293 connections open after 701 s (11 min 41 s). The router stopped early with 267 connections settled. The open
  connections are `M1_LS` and `M2_LS`.
- 0 fab violations (JLCPCB).
- 0 `via_necks` violations (`rules_file.checks.via_necks`: ok, 2 rules).
- KiCad 10 finds 3 routing errors (`items_not_allowed`).
- Kept copper: 72 vias, none changed.

For comparison, the legacy router (removed, see below) left 58 connections open after 28 min 44 s on 2026-11-24, on a
laptop. The two inputs may differ a little: the strip step of the later run dropped 74 dangling vias and wrote 23
keep-outs. Treat the comparison as the same task only to that degree.

A dense board like this one can stay incomplete. See the [limitations](../../docs/LIMITATIONS.md).

The legacy router is not in the program since 2026-12-22. The git tag `legacy-router-final` marks the last version that
has it.
