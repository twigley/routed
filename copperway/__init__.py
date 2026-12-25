import os
import sys

# Windows: conda's numpy (MKL) loads its own libiomp5md.dll next to PyTorch's copy -> "OMP: Error #15". MKL's sequential
# layer needs no OpenMP runtime; Copperway does no big numpy matrix work, so nothing is lost. A user's own setting wins.
if sys.platform == "win32":
    os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")
