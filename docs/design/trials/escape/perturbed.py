"""`python -m copperway.router.route` with a small change of the cost map: python perturbed.py SEED BOARD OUT [options]

Runs of one version repeat almost exactly, so three plain runs are one sample. Seed 0 changes nothing. Any other seed adds
0 to 1 % to the cost of a track, one random value for each square millimetre of each layer (the first conflict of a cell
adds 40 %). The same seed gives the same map for all variants of a board, because they have the same grid."""
from __future__ import annotations

import sys

import numpy as np
import torch

from copperway.router import route

AMOUNT, SQUARE_MM = 0.01, 1.0


def install(seed: int) -> None:
    if not seed:
        return
    plain = route.Router.__init__

    def init(self, b, pitch, *a, **k):
        plain(self, b, pitch, *a, **k)
        L, H, W = self.hist.shape
        n = max(1, round(SQUARE_MM / pitch))
        rough = np.random.default_rng(seed).random((L, H // n + 1, W // n + 1), np.float32) * AMOUNT
        self.hist += torch.as_tensor(rough.repeat(n, 1).repeat(n, 2)[:, :H, :W].copy(), device=self.hist.device)
    route.Router.__init__ = init


if __name__ == "__main__":
    install(int(sys.argv[1]))
    sys.exit(route.main(sys.argv[2:]))
