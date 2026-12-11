# Real-board test: OpenESC dual_smd, routed from scratch

Status: reference (developer example), commands current as of 2026-12-09, results from 2026-11-24 on the legacy
router. Not a beginner example: for your own first board follow [`docs/USER_GUIDE.md`](../../docs/USER_GUIDE.md).

The finished board (6 layers, 31 x 21 mm, 0201 parts, 0.1 mm clearance) stripped back to its power copper,
then routed unattended. The board itself lives in the OpenESC repo; nothing here modifies it. Do not treat this
board's "hand" placement in `docs/design/GAPS.md` as a human reference: that layout was made by an earlier Claude session.

Route the stripped board (legacy portfolio router, the one the result below used):

```bash
export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
python examples/openesc_dual_smd/prep.py <OpenESC>/hardware/dual_smd/kicad/dual_esc.kicad_pcb .work/dual_smd
PCBROUTE_REFILL_POURS=1 pcbroute auto .work/dual_smd/scratch.kicad_pcb -c examples/openesc_dual_smd/rules.yaml \
    -o .work/dual_smd/run --budget 30m [--workers N]
```

Place from the schematic with a frame (the flow in the [user guide](../../docs/USER_GUIDE.md)), using `make_frame.py` to keep only the parts a
designer would pin (FETs, shunts, wiring pads by default; `--pin REGEX` changes that):

```bash
python examples/openesc_dual_smd/make_frame.py .work/dual_smd/scratch.kicad_pcb .work/dual_smd/frame.kicad_pcb
pcbroute auto <OpenESC>/hardware/dual_smd/kicad/dual_esc.kicad_sch --frame .work/dual_smd/frame.kicad_pcb \
    --both-sides -c examples/openesc_dual_smd/rules.yaml -o .work/dual_smd/run_sch --budget 30m
```

The second command uses the legacy router because `rules.yaml` is a constraints file, which `--router gpu` refuses
(it reads only the board's own rules). `examples/bench/m9_suite.yaml` runs the same cases as a placement A/B suite
(`python -m pcbroute.bench.suite examples/bench/m9_suite.yaml .work/bench/m9`; its header lists what it needs).

- `PCBROUTE_REFILL_POURS=1`: clashes of new copper with pours count as resolved by the refill; the final
  kicad-cli check refills the pours before judging (and saves the refilled board). `pcbroute auto` sets it to 1 by
  default; set it to 0 to keep PCBWorld's benchmark protocol.
- `rules.yaml`: the board's low-side bus via rule (`via_necks`, see `pcbroute/executor/via_neck.py`), without its
  isolated-via fallback.

Results (laptop, Core Ultra 7 258V, 7 workers = cores - 1 by default, 30 min, 2026-11-24, legacy router): 172 of
227 connections routed, 0 DRC errors (engine and KiCad 10 after refill), 0 bus-rule violations. Left: +3V3,
phase-node hops, VBAT, a few gate and long signal nets. Runs vary by about +/-8 connections; more workers and more
time per attempt are the lever. Dense boards like this one stay incomplete: see the [limitations](../../docs/LIMITATIONS.md).
