# Real-board test: OpenESC dual_smd, routed from scratch

The finished board (6 layers, 31 x 21 mm, 0201 parts, 0.1 mm clearance) stripped back to its power copper,
then routed unattended. The board itself lives in the OpenESC repo; nothing here modifies it.

```bash
P=.work/mamba/envs/pcbroute/bin
$P/python examples/openesc_dual_smd/prep.py <OpenESC>/hardware/dual_smd/kicad/dual_esc.kicad_pcb .work/dual_smd
PCBROUTE_REFILL_POURS=1 $P/pcbroute auto .work/dual_smd/scratch.kicad_pcb -c examples/openesc_dual_smd/rules.yaml \
    -o .work/dual_smd/run --budget 30m [--workers N]
```

- `PCBROUTE_REFILL_POURS=1`: clashes of new copper with pours count as resolved by the refill; the final
  kicad-cli check refills the pours before judging (and saves the refilled board).
- `rules.yaml`: the board's low-side bus via rule (`via_necks`, see `pcbroute/executor/via_neck.py`), without its
  isolated-via fallback.

Results (laptop, Core Ultra 7 258V, 7 workers = cores - 1 by default, 30 min, 2026-11-24): 172 of 227 connections routed, 0 DRC errors
(engine and KiCad 10 after refill), 0 bus-rule violations. Left: +3V3, phase-node hops, VBAT, a few gate and
long signal nets. Runs vary by about +/-8 connections; more workers and more time per attempt are the lever.
