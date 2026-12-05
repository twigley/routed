# Demo animation

Floorplan (designer-placed parts) -> pcbroute placement -> routing rounds -> finished board.

```bash
P=.work/mamba/envs/pcbroute/bin/python
# 1. place (records placer snapshots) and route on CPU; on a slow CPU, route on a GPU box with step 2 instead
$P -P scripts/demo/record.py machdyne-werkzeug /tmp/demo/wz --device cpu
# 2. (GPU) route the placed board, recording every negotiation round
$P -P scripts/demo/route_rec.py /tmp/demo/wz/machdyne-werkzeug/werkzeug.kicad_pcb /tmp/demo/wz 300
# 3. render (MP4 via ffmpeg)
$P -P scripts/demo/render.py /tmp/demo/wz /tmp/demo/werkzeug_demo.mp4
```

The recording uses `placer.TRACE` and `route.TRACE` (both `None` in normal runs). The last frame is drawn from the
routed board file and its report (KiCad DRC), not from the recording.
