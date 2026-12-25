# Demo animation
Status: current (developer tool for the demo animation; MP4 output via ffmpeg, the realistic version through KiCad's 3D renderer). Not needed to use Copperway.

Floorplan (designer-placed parts) -> Copperway placement -> routing rounds -> finished board.

```bash
P=.work/mamba/envs/pcbroute/bin/python
# 1. place (records placer snapshots) and route on CPU; on a slow CPU, route on a GPU box with step 2 instead
$P -P scripts/demo/record.py machdyne-werkzeug /tmp/demo/wz --device cpu
# 2. (GPU) route the placed board, recording every negotiation round
$P -P scripts/demo/route_rec.py /tmp/demo/wz/machdyne-werkzeug/werkzeug.kicad_pcb /tmp/demo/wz 300
# 3. render (MP4 via ffmpeg)
$P -P scripts/demo/render.py /tmp/demo/wz /tmp/demo/werkzeug_demo.mp4
```

Realistic version (KiCad's own 3D renderer, part models, mask and silkscreen; airwire and track overlays so the
work under the mask is visible):

```bash
$P -P scripts/demo/frames3d.py /tmp/demo/wz /tmp/demo/f3d        # one KiCad board per frame + overlays
$P -P scripts/demo/render3d.py /tmp/demo/f3d /tmp/demo/werkzeug_3d.mp4 --gif /tmp/demo/werkzeug_3d.gif
```

The recording uses `placer.TRACE` and `route.TRACE` (both `None` in normal runs). The last frame is drawn from the
routed board file and its report (KiCad DRC), not from the recording.
