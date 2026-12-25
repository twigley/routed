"""How much clearance does a wide track lose when only the cells around its centre are tested? No board needed.

For a track x cells wider on each side than the base track, the router tests the cells around the centre: a square (all cells within
e = ceil(x) on both axes), or a disc of radius x + rho. Each tested cell keeps D = R + 1 / (4 R) from an obstacle point (R: clearance +
half the base track, in cells; no fixed margin). This prints the smallest (true distance - R - x) of one cell and of a straight or
diagonal step, over the obstacle points in 721 directions. Below 0 the clearance breaks."""
import numpy as np

TURN = np.linspace(0, np.pi * 2, 721)


def around(n):
    return np.stack(np.meshgrid(np.arange(-n, n + 1), np.arange(-n, n + 1)), -1).reshape(-1, 2).astype(float)


def worst(cells, x, R):
    D, out, u = R + 1 / (4 * R), 9.0, np.stack([np.cos(TURN), np.sin(TURN)], 1)
    for v in np.array([(0, 0), (1, 0), (1, 1)], float):
        both = np.concatenate([cells, cells + v])
        for t in (0, .25, .5) if v.any() else (0,):  # the obstacle on a ray from this point of the step
            z = both - t * v
            along = u @ z.T
            root = along ** 2 - (z ** 2).sum(1) + D * D
            O = t * v + np.where(root >= 0, along + np.sqrt(np.maximum(root, 0)), -1e9).max(1)[:, None] * u  # as near as it can be
            s = np.clip(O @ v / max(v @ v, 1), 0, 1)
            out = min(out, np.hypot(*(O - s[:, None] * v).T).min() - R - x)
    return out


if __name__ == "__main__":
    for R in (2.5, 3.5, 5):
        print(f"R = {R}: square {min(worst(around(e), e, R) for e in range(1, 12)):+.3f}", end="")
        for rho in (0, .5, .7, .75, .8, 1):
            low = min(worst((a := around(int(x + rho) + 1))[(a ** 2).sum(1) <= (x + rho) ** 2 + 1e-9], x, R) for x in np.arange(.25, 11, .25))
            print(f", disc x + {rho}: {low:+.3f}", end="")
        print()
