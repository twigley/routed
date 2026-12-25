"""Measures of a placed board that the router has not routed yet: wiring length, crossings and track demand.

    python -m copperway.place.routability BOARD.kicad_pcb [BOARD.kicad_pcb ...] [--json]

The measures come from the pads and nets of the board file, so they work on a designer's board and on a board from
the placer. Give two or more boards of one design in one call to compare them: a net that has a pour on one of the
boards is then left out on all of them.

These are measures, not a verdict. docs/design/PLACEMENT_ROUTABILITY.md says which of them separate a designer's
placement from the placer's, and which do not.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

BIN_MM = 1.0      # size of the cells of the demand map
SUB = 4           # each cell is sampled SUB x SUB times for the share that pads block
MIN_FREE = 0.25   # a cell keeps at least this many free layers, so that the ratio stays finite under a part


def spanning_tree(points: list[tuple[float, float]]) -> list[tuple[int, int]]:
    """Edges (index pairs) of a minimum spanning tree over the points, with Manhattan distance (Prim)."""
    n = len(points)
    if n < 2:
        return []
    p = np.asarray(points, float)
    d = np.abs(p[:, None, 0] - p[None, :, 0]) + np.abs(p[:, None, 1] - p[None, :, 1])
    done = np.zeros(n, bool)
    done[0] = True
    best, src = d[0].copy(), np.zeros(n, int)
    edges = []
    for _ in range(n - 1):
        best[done] = np.inf
        j = int(np.argmin(best))
        edges.append((int(src[j]), j))
        done[j] = True
        nearer = (d[j] < best) & ~done
        src[nearer] = j
        best[nearer] = d[j][nearer]
    return edges


def count_crossings(segments, nets) -> tuple[int, np.ndarray]:
    """How many pairs of segments of different nets cross, and for each segment how many others cross it.
    segments: rows of x1, y1, x2, y2. A shared end point or a touch is not a crossing."""
    s = np.asarray(segments, float).reshape(-1, 4)
    net = np.asarray(nets)
    n = len(s)
    per = np.zeros(n, int)
    if n < 2:
        return 0, per
    a, b = s[:, :2], s[:, 2:]

    def side(p, q, r):  # which side of the line p-q the point r is on
        return np.sign((q[..., 0] - p[..., 0]) * (r[..., 1] - p[..., 1]) - (q[..., 1] - p[..., 1]) * (r[..., 0] - p[..., 0]))

    for i in range(0, n, 512):  # in blocks: the table is segments x segments
        p, q = a[i:i + 512, None], b[i:i + 512, None]
        c, d = a[None], b[None]
        hit = (side(p, q, c) * side(p, q, d) < 0) & (side(c, d, p) * side(c, d, q) < 0)
        hit &= net[i:i + 512, None] != net[None]
        per[i:i + 512] = hit.sum(1)
    return int(per.sum()) // 2, per


def plane_nets(board) -> set[str]:
    """Nets that a pour carries on this board."""
    return {z[0] for z in board.zones}


def measure(path: Path, fab: str = "jlcpcb", planes: set[str] | None = None, bin_mm: float = BIN_MM, board=None) -> dict:
    """The measures of one board. planes: more nets to leave out (the pours of another copy of the design).

    - `connections`, `tree_mm`: the spanning tree of each net over its pad centres, and its total Manhattan length.
    - `hpwl_mm`: the half perimeter of each net's box, summed.
    - `crossings`: pairs of tree edges of different nets that cross. `crossed`: edges with one crossing or more.
    - `edge_median_mm`, `edge_p90_mm`: the lengths of the tree edges.
    - `demand_p95`, `demand_peak`: track demand over track capacity in cells of `bin_mm`. Each tree edge spreads its
      length over its box. The capacity of a cell is its free routing layers divided by the track pitch. A pad with
      its clearance blocks its layer, a drilled pad blocks all layers.
    - `hot_share`: the share of board cells with more demand than capacity.
    """
    from ..router import board as bmod
    b = board or bmod.load(Path(path), fab)
    left_out = plane_nets(b) | set(planes or ())
    xs = [e[0] for e in b.edges] + [e[2] for e in b.edges] or [p.x for p in b.pads] or [0.0]
    ys = [e[1] for e in b.edges] + [e[3] for e in b.edges] or [p.y for p in b.pads] or [0.0]
    X0, X1, Y0, Y1 = min(xs), max(xs), min(ys), max(ys)
    nx, ny = max(1, math.ceil((X1 - X0) / bin_mm)), max(1, math.ceil((Y1 - Y0) / bin_mm))
    by_net: dict[str, set] = {}
    for p in b.pads:
        if p.net and p.net not in left_out and p.layers:
            by_net.setdefault(p.net, set()).add((round(p.x, 3), round(p.y, 3)))
    col = lambda x: int(np.clip((x - X0) // bin_mm, 0, nx - 1))  # noqa: E731
    row = lambda y: int(np.clip((y - Y0) // bin_mm, 0, ny - 1))  # noqa: E731
    demand = np.zeros((ny, nx))
    segments, seg_net, lengths = [], [], []
    hpwl, nets = 0.0, 0
    for k, (net, pts) in enumerate(sorted(by_net.items())):
        pts = sorted(pts)
        if len(pts) < 2:
            continue
        nets += 1
        hpwl += max(q[0] for q in pts) - min(q[0] for q in pts) + max(q[1] for q in pts) - min(q[1] for q in pts)
        for i, j in spanning_tree(pts):
            (x1, y1), (x2, y2) = pts[i], pts[j]
            segments.append((x1, y1, x2, y2))
            seg_net.append(k)
            length = abs(x1 - x2) + abs(y1 - y2)
            lengths.append(length)
            w, h = max(abs(x1 - x2), bin_mm), max(abs(y1 - y2), bin_mm)
            i0, i1 = sorted((col(x1), col(x2)))
            j0, j1 = sorted((row(y1), row(y2)))
            demand[j0:j1 + 1, i0:i1 + 1] += (length + bin_mm) / (w * h)
    crossings, per = count_crossings(segments, seg_net)
    # free routing layers of each cell: the outer layers less the pads on them, the inner signal layers less holes
    inner_planes = {l for z in b.zones for l in z[1] if l not in (b.copper[0], b.copper[-1])}
    inner = max(0, len(b.copper) - 2 - len(inner_planes))
    u = bin_mm / SUB
    outer = np.zeros((2, ny * SUB, nx * SUB), bool)
    holes = np.zeros((ny * SUB, nx * SUB), bool)
    for p in b.pads:
        if not p.layers:
            continue
        a = math.radians(p.angle)
        c, s = abs(math.cos(a)), abs(math.sin(a))
        hw = (c * p.w + s * p.h) / 2 + b.rules.clearance
        hh = (s * p.w + c * p.h) / 2 + b.rules.clearance
        i0, i1 = int(max(0, (p.x - hw - X0) // u)), int(min(nx * SUB, (p.x + hw - X0) // u + 1))
        j0, j1 = int(max(0, (p.y - hh - Y0) // u)), int(min(ny * SUB, (p.y + hh - Y0) // u + 1))
        if p.drill:
            holes[j0:j1, i0:i1] = True
        else:
            outer[0 if b.copper[0] in p.layers else 1, j0:j1, i0:i1] = True
    sides = 1 if len(b.copper) == 1 else 2
    free = sum((~(outer[k] | holes)).astype(float) for k in range(sides)) + inner * (~holes).astype(float)
    free = free.reshape(ny, SUB, nx, SUB).mean((1, 3))
    pitch = b.rules.track + b.rules.clearance
    ratio = demand * pitch / np.maximum(free, MIN_FREE)
    used = ratio[demand > 0]
    lengths = np.asarray(lengths or [0.0])
    return {"board": str(path), "pads": len(b.pads), "copper_layers": len(b.copper), "signal_nets": nets,
            "connections": len(segments), "hpwl_mm": round(hpwl, 1), "tree_mm": round(float(lengths.sum()), 1),
            "crossings": crossings, "crossed": int((per > 0).sum()),
            "edge_median_mm": round(float(np.median(lengths)), 2), "edge_p90_mm": round(float(np.percentile(lengths, 90)), 2),
            "demand_p95": round(float(np.percentile(used, 95)), 3) if len(used) else 0.0,
            "demand_peak": round(float(ratio.max()), 3), "hot_share": round(float((ratio > 1).mean()), 4)}


def compare(paths: list[Path], fab: str = "jlcpcb") -> list[dict]:
    """The measures of several boards of one design, with the same nets left out on each of them."""
    from ..router import board as bmod
    boards = [bmod.load(Path(p), fab) for p in paths]
    planes = set().union(*(plane_nets(b) for b in boards)) if boards else set()
    return [measure(p, fab, planes, board=b) for p, b in zip(paths, boards)]


COLUMNS = ("connections", "tree_mm", "hpwl_mm", "crossings", "crossed", "edge_median_mm", "edge_p90_mm", "demand_p95",
           "hot_share")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("boards", nargs="+", type=Path, help="placed boards of one design (.kicad_pcb)")
    ap.add_argument("--fab", choices=("none", "jlcpcb", "pcbway"), default="jlcpcb",
                    help="the fab whose minimums set the track pitch (default: jlcpcb)")
    ap.add_argument("--json", action="store_true", help="print one JSON object for each board")
    a = ap.parse_args(argv)
    rows = compare(a.boards, a.fab)
    if a.json:
        for r in rows:
            print(json.dumps(r))
        return 0
    print(" ".join(f"{c:>14s}" for c in COLUMNS) + "  board")
    for r in rows:
        print(" ".join(f"{r[c]:>14}" for c in COLUMNS) + "  " + r["board"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
