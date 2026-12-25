"""Why do the boards of experiment 3e stay illegal? For each jammed board, find the place where
two wires of different nets are closest after the growth, and describe what is around it."""
import sys
import numpy as np
from scipy.spatial import cKDTree
import exp3_relax as X
from exp3d import sa_place
from exp3e import route_scaled, grow

W = H = 40
for seed in [int(a) for a in sys.argv[1:]] or [5, 6, 9, 13]:
    parts0, nets = X.make_board(W, H, 26, 36, seed)
    parts = sa_place(parts0, nets, W, H, seed, margin=0.5)
    wires = route_scaled(W, H, parts, nets, 2)
    c, _, _, lay = grow(parts, nets, wires, W, H, movable=False)
    Xn, net, first, idx = lay.flat()
    t = cKDTree(Xn)
    pairs = t.query_pairs(0.7, output_type='ndarray')
    pairs = pairs[net[pairs[:, 0]] != net[pairs[:, 1]]]
    d = np.linalg.norm(Xn[pairs[:, 0]] - Xn[pairs[:, 1]], axis=1)
    # group the tight spots: take the worst, then the worst that is more than 3 away, ...
    order = np.argsort(d)
    spots = []
    for k in order:
        p = 0.5 * (Xn[pairs[k, 0]] + Xn[pairs[k, 1]])
        if all(np.linalg.norm(p - q) > 3.0 for q, _ in spots):
            spots.append((p, d[k]))
        if len(spots) >= 6:
            break
    kinds = []
    for p, dist in spots:
        dd = np.linalg.norm(lay.pads - p, axis=1)
        near = np.argsort(dd)[:2]
        a, b = near
        gap = np.linalg.norm(lay.pads[a] - lay.pads[b])
        same = lay.padpart[a] == lay.padpart[b]
        # is the spot between the two pads? (projection inside the segment and close to it)
        v = lay.pads[b] - lay.pads[a]
        tt = np.dot(p - lay.pads[a], v) / max(np.dot(v, v), 1e-9)
        off = np.linalg.norm(p - (lay.pads[a] + tt * v))
        between = 0.1 < tt < 0.9 and off < 0.6
        cap = int(np.floor((gap - 2 * X.PR - X.CL) / (X.TW + X.CL)))
        kinds.append((round(float(dist), 2), 'between 2 pads' if between else 'not between pads',
                      'same part' if same else 'two parts', round(float(gap), 2), 'capacity', cap))
    print(f"seed {seed}: min ww={c[0]:.3f}; tight spots:")
    for k in kinds:
        print('    ', k, flush=True)
