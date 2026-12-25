"""Profile every board of a corpus folder from its files, and write one row per board.

    python -I scripts/corpus_profile.py CORPUS_DIR OUT.csv [--workers 2] [--only slug ...]

CORPUS_DIR holds manifest.json and one folder per board (the layout of .work/corpus, see its README.md).
Only facts are written: no design files. The board files are untrusted data: they are parsed, never run.

The connection count follows the router (copperway/router/route.py, Router.__init__): a net with at least 2 pads gives
one connection per pad minus one (spanning tree). A net with an inner plane (an inner pour over at least 40 % of the
board box, board.planes) gives one connection per pad that does not reach the plane by itself (a through-hole pad on all
layers does). Tracks and vias in the file are ignored, as when the router rips them. This is a static count: it does
not include the fan-out jobs that fail, and no kept copper.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GRID_NUM = re.compile(r"^[A-Z]{1,2}\d{1,2}$")
BIG = 8_000_000  # bytes: above this, strip the filled copper of pours (it is half the file) before parsing

COLUMNS = [
    "slug", "repo", "owner", "category", "licence", "kicad_version", "file_version", "layers", "width_mm", "height_mm",
    "area_cm2", "parts", "smd_parts", "tht_parts", "back_parts", "both_sides", "nets", "routable_nets", "pads",
    "connections", "plane_nets", "plane_layers", "outer_pours", "zones", "tracks", "vias", "fine_pitch_mm",
    "fine_pitch_parts", "min_pitch_any_mm", "bga_balls", "bga_nets", "bga_pitch_mm", "bga_ref", "grid_parts",
    "diff_pairs", "cutouts", "outline_loops", "has_sch", "has_pro", "has_dru", "licence_files", "pcb_sha256",
    "sig_parts", "error",
]


def _strip_fill(text: str) -> str:
    """Remove (filled_polygon ...) and (fill_segments ...) blocks: pours of the old fill, not needed here."""
    out, i, n = [], 0, len(text)
    pat = re.compile(r"\((?:filled_polygon|fill_segments)\b")
    while True:
        m = pat.search(text, i)
        if not m:
            out.append(text[i:])
            break
        out.append(text[i:m.start()])
        depth, j = 0, m.start()
        while j < n:
            c = text[j]
            if c == '"':
                j += 1
                while j < n and text[j] != '"':
                    j += 2 if text[j] == "\\" else 1
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    j += 1
                    break
            j += 1
        i = j
    return "".join(out)


def _nn(points):
    """Nearest-neighbour distance of every point (small sets: brute force)."""
    res = []
    for i, (x, y) in enumerate(points):
        d = min((math.hypot(x - a, y - b) for k, (a, b) in enumerate(points) if k != i), default=None)
        if d is not None and d >= 0.2:  # (closer: overlapped pads of one part, not a pitch)
            res.append(d)
    return res


def _loops(edges):
    """Group Edge.Cuts segments into connected shapes: list of (bbox w, bbox h, n segments)."""
    key = lambda x, y: (round(x * 50), round(y * 50))  # noqa: E731  0.02 mm
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for x1, y1, x2, y2 in edges:
        a, b = find(key(x1, y1)), find(key(x2, y2))
        if a != b:
            parent[a] = b
    groups = defaultdict(list)
    for x1, y1, x2, y2 in edges:
        groups[find(key(x1, y1))].append((x1, y1, x2, y2))
    out = []
    for segs in groups.values():
        xs = [s[i] for s in segs for i in (0, 2)]
        ys = [s[i] for s in segs for i in (1, 3)]
        out.append((max(xs) - min(xs), max(ys) - min(ys), len(segs)))
    return out


def profile(args):
    corpus, entry = args
    sys.path.insert(0, str(ROOT))
    slug = entry["slug"]
    d = Path(corpus) / slug
    row = {c: "" for c in COLUMNS}
    repo = entry["source_repo"].rstrip("/").removesuffix(".git")
    row.update(slug=slug, repo="/".join(repo.split("/")[-2:]), owner=repo.split("/")[-2].lower(),
               category=entry.get("category", ""), licence=entry.get("licence", ""))
    pcb = d / entry["local_pcb"]
    try:
        from copperway.router import board as bmod
        from copperway.router.quality import _pairs
        raw = pcb.read_bytes()
        row["pcb_sha256"] = hashlib.sha256(raw).hexdigest()[:16]
        text = raw.decode("utf-8", "replace")
        m = re.search(r"\(version (\d+)\)", text[:3000])
        row["file_version"] = m.group(1) if m else ""
        gv = re.search(r'\(generator_version "?([\d.]+)', text[:3000])
        row["kicad_version"] = gv.group(1) if gv else ""
        row["tracks"] = len(re.findall(r"\n\s*\((?:segment|arc)\b", text))
        row["vias"] = len(re.findall(r"\n\s*\(via\b", text))
        names = re.findall(r'\n\s*\((?:footprint|module) "?([^"\s)]+)', text)
        row["sig_parts"] = "|".join(f"{k}:{v}" for k, v in sorted(Counter(names).items()))
        tmp = None
        if len(raw) > BIG:
            tmp = Path(os.environ.get("PROFILE_TMP", "/tmp")) / f"prof_{slug}.kicad_pcb"
            tmp.write_text(_strip_fill(text), encoding="utf-8")
            path = tmp
        else:
            path = pcb
        b = bmod.load(path)
        if tmp:
            tmp.unlink()
        L = len(b.copper)
        row["layers"] = L
        row["has_sch"] = int(any(d.rglob("*.kicad_sch")) or any(d.rglob("*.sch")))
        row["has_pro"] = int(any(d.rglob("*.kicad_pro")))
        row["has_dru"] = int(any(d.rglob("*.kicad_dru")))
        row["licence_files"] = len(entry.get("licence_files", []))
        # size and outline
        loops = _loops(b.edges)
        loops.sort(key=lambda t: -t[0] * t[1])
        if loops:
            row["width_mm"], row["height_mm"] = round(loops[0][0], 1), round(loops[0][1], 1)
            row["area_cm2"] = round(loops[0][0] * loops[0][1] / 100, 1)
            inner = [t for t in loops[1:] if t[0] * t[1] >= 25 and min(t[0], t[1]) >= 1.5]
            row["cutouts"], row["outline_loops"] = len(inner), len(loops)
        # parts
        byfp = defaultdict(list)
        for p in b.pads:
            byfp[p.fp].append(p)
        smd = [f for f, ps in byfp.items() if all(not p.drill and not p.npth for p in ps)]
        row["parts"], row["smd_parts"] = len(byfp), len(smd)
        row["tht_parts"] = len(byfp) - len(smd)
        back = [f for f in smd if all(p.layers and p.layers[0].startswith("B.") for p in byfp[f] if p.layers)]
        row["back_parts"], row["both_sides"] = len(back), int(len(back) >= 3)
        row["pads"] = len(b.pads)
        row["nets"] = len({p.net for p in b.pads if p.net})
        row["routable_nets"] = len(b.nets)
        # connections as the router counts them
        pl = bmod.planes(b)
        plane_nets = {n for n in pl if n in set(b.nets)}
        per = defaultdict(list)
        for p in b.pads:
            if p.net in set(b.nets):
                per[p.net].append(p)
        conn = 0
        for n, ps in per.items():
            if n in plane_nets:
                conn += sum(1 for p in ps if not (p.drill and len(p.layers) == L))
            else:
                conn += len(ps) - 1
        row["connections"] = conn
        row["plane_nets"] = len(plane_nets)
        row["plane_layers"] = len({l for v in pl.values() for l, _, _ in v})
        outer = (b.copper[0], b.copper[-1])
        row["outer_pours"] = len({z[0] for z in b.zones if any(l in outer for l in z[1])})
        row["zones"] = len(b.zones)
        row["diff_pairs"] = len(_pairs({p.net for p in b.pads if p.net}))
        # pitch and grids (BGA, WLCSP, modules)
        pitches, anyp, finep = [], [], 0
        grids = []
        for f, ps in byfp.items():
            sm = [p for p in ps if not p.drill and not p.npth and p.layers and max(p.w, p.h) < 3.0]
            if len(sm) < 4 or len(sm) > 900:
                continue
            nn = _nn([(p.x, p.y) for p in sm])
            if not nn:
                continue
            nn.sort()
            anyp.append(nn[0])
            if len(sm) >= 6:
                med = nn[len(nn) // 2]
                pitches.append(med)
                if med <= 0.5 + 1e-6:
                    finep += 1
            alnum = [p for p in sm if GRID_NUM.match(p.num or "")]
            letters = {re.match(r"[A-Z]+", p.num).group() for p in alnum}
            digits = {re.search(r"\d+", p.num).group() for p in alnum}
            if len(alnum) >= 16 and len(alnum) >= 0.7 * len(sm) and len(letters) >= 4 and len(digits) >= 4:
                nets_used = {p.net for p in alnum if p.net}
                grids.append((len(alnum), len(nets_used), nn[len(nn) // 2], alnum[0].ref))
        row["fine_pitch_mm"] = round(min(pitches), 2) if pitches else ""
        row["fine_pitch_parts"] = finep
        row["min_pitch_any_mm"] = round(min(anyp), 2) if anyp else ""
        row["grid_parts"] = len(grids)
        if grids:
            g = max(grids)
            row["bga_balls"], row["bga_nets"], row["bga_pitch_mm"], row["bga_ref"] = g[0], g[1], round(g[2], 2), g[3]
    except Exception as e:  # noqa: BLE001  keep going: one bad file must not stop the run
        row["error"] = f"{type(e).__name__}: {str(e)[:120]}"
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("corpus", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--only", nargs="*", default=[])
    a = ap.parse_args(argv)
    m = json.loads((a.corpus / "manifest.json").read_text())
    if a.only:
        m = [e for e in m if e["slug"] in a.only]
    jobs = [(str(a.corpus), e) for e in sorted(m, key=lambda e: e["slug"])]
    with ProcessPoolExecutor(a.workers) as ex:
        rows = []
        for i, r in enumerate(ex.map(profile, jobs, chunksize=1), 1):
            rows.append(r)
            print(i, r["slug"], r["connections"], r["error"], flush=True)
    with a.out.open("w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
