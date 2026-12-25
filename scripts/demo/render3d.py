"""render3d.py <frames dir> <out.mp4> [--gif out.gif] [--quality high] [--fps 15]: render every (board, zoom) of
frames3d.py's captions.json with KiCad's 3D renderer, add the caption bar, and assemble the video with ffmpeg."""
import argparse
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from copperway.verify.drc_kicad import find_kicad_cli, _arg_path

ap = argparse.ArgumentParser()
ap.add_argument("frames", type=Path)
ap.add_argument("out", type=Path)
ap.add_argument("--gif", type=Path)
ap.add_argument("--quality", default="high")
ap.add_argument("--fps", type=int, default=15)
ap.add_argument("--size", default="1280x720")
a = ap.parse_args()
W, H = (int(v) for v in a.size.split("x"))
cli = find_kicad_cli()
caps = json.loads((a.frames / "captions.json").read_text())
renders = a.frames / "png"
renders.mkdir(exist_ok=True)
done = {}
for c in caps:
    key = (c["board"], c["zoom"])
    if key in done:
        continue
    png = renders / f"{Path(c['board']).stem}_z{c['zoom']}.png"
    if not png.exists():
        r = subprocess.run([cli, "pcb", "render", "-o", _arg_path(cli, png), "-w", str(W), "-h", str(H),
                            "--background", "opaque", "--quality", a.quality, "--zoom", str(c["zoom"]),
                            _arg_path(cli, a.frames / c["board"])], capture_output=True, text=True)
        if not png.exists():
            raise SystemExit(f"render failed for {c['board']}: {r.stdout[-400:]} {r.stderr[-400:]}")
    done[key] = png
    print(f"rendered {len(done)}", end="\r", flush=True)
print()

ov = json.loads((a.frames / "overlays.json").read_text()) if (a.frames / "overlays.json").exists() else None
TOP, BOT, AIR = (255, 150, 40), (70, 150, 255), (150, 200, 255)


def scale_from(png, zoom):
    """px per mm per unit zoom: the solder mask's width in a render whose board is fully in view (x)."""
    import numpy as np
    im = np.asarray(Image.open(png).convert("RGB")).astype(int)
    r, g, b = im[..., 0], im[..., 1], im[..., 2]
    xs = np.nonzero(((g > r + 10) & (g > b) & (g < 120)).any(0))[0]
    return (xs.max() - xs.min()) / ov["board_w"] / zoom


k_zoom = None
if ov:
    c0 = next(c for c in caps if c["kind"] == "final")
    k_zoom = scale_from(done[(c0["board"], c0["zoom"])], c0["zoom"])
    print("px per mm at zoom 1:", round(k_zoom, 2))
finals = [i for i, c in enumerate(caps) if c.get("kind") == "final"]


def overlay(im, c, i):
    if not ov:
        return im
    o = ov["overlays"][c["overlay"]]
    w, h = im.size
    k = k_zoom * c["zoom"]
    cx, cy = ov["centre"]
    P = lambda x, y: (w / 2 + (x - cx) * k, h / 2 + (y - cy) * k)  # noqa: E731
    alpha = 1.0
    if c["kind"] == "final":  # hold the overlay, then fade it out to the real board
        j = finals.index(i)
        alpha = 1.0 if j < 8 else max(0.0, 1 - (j - 8) / 18)
    if alpha <= 0:
        return im
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for seg in o.get("air", []):
        d.line([P(*seg[0]), P(*seg[1])], fill=AIR + (int(170 * alpha),), width=1)
    tw = max(2, int(round(0.25 * k)))
    for glow, wd, a0 in ((True, tw * 3, 55), (False, tw, 235)):
        for L, x1, y1, x2, y2 in sorted(o.get("tracks", []), key=lambda t: -t[0]):  # top layer drawn last
            col = TOP if L == 0 else BOT
            d.line([P(x1, y1), P(x2, y2)], fill=col + (int(a0 * alpha),), width=wd)
    return Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")


font = "/usr/share/fonts/truetype/dejavu/DejaVuSans"
big = ImageFont.truetype(font + "-Bold.ttf", 30)
small = ImageFont.truetype(font + ".ttf", 19)
out_dir = a.frames / "final"
out_dir.mkdir(exist_ok=True)
for i, c in enumerate(caps):
    r_ = overlay(Image.open(done[(c["board"], c["zoom"])]).convert("RGB"), c, i)
    im = Image.new("RGB", (r_.width, r_.height + 96), (13, 17, 23))  # caption strip above the render, not over it
    im.paste(r_, (0, 96))
    d = ImageDraw.Draw(im)
    d.text((28, 14), c["title"], font=big, fill=(255, 255, 255))
    d.text((28, 58), c["caption"], font=small, fill=(190, 200, 210))
    d.text((im.width - 28, 20), "copperway", font=big, fill=(110, 200, 160), anchor="ra")
    im.save(out_dir / f"{i:04d}.png")
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(a.fps), "-i", str(out_dir / "%04d.png"),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(a.out)], check=True)
if a.gif:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(a.out), "-vf",
                    "fps=12,scale=900:-1:flags=lanczos,split[x][y];[x]palettegen=max_colors=128[p];[y][p]paletteuse=dither=bayer",
                    str(a.gif)], check=True)
print("frames", len(caps), "renders", len(done), "->", a.out, a.gif or "")
