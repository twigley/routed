# M8 — GPU kernel benchmarks
Status: historical (last changed 2026-11-28, GPU kernel benchmarks on the machine named below).

Machine: Core Ultra 7 258V (8 cores), Arc 140V via WSL2; torch 2.15.0+xpu; XPU available: True. Median of 3 timed runs after a warm-up (seconds); every kernel was checked against its CPU reference first.

## EDT

| size | scipy (CPU) | torch cpu | torch xpu | XPU speed-up vs best CPU |
|---|---|---|---|---|
| 256x256 | 0.0039 | 0.1356 | 0.0058 | 0.67x |
| 512x512 | 0.0174 | 0.4469 | 0.0359 | 0.49x |
| 1024x1024 | 0.1153 | 2.3735 | 0.4781 | 0.24x |

**Verdict: CPU path (XPU does not win)**

## sweep shortest paths (2 layers)

| size | Dijkstra heapq (CPU) | numpy sweep (CPU) | torch cpu | torch xpu | XPU speed-up vs best CPU |
|---|---|---|---|---|---|
| 64x64 | 0.0598 | 0.2244 | 0.7292 | 0.2297 | 0.26x |
| 128x128 | 0.1310 | 0.9635 | 4.7371 | 0.5893 | 0.22x |
| 256x256 | 0.6826 | nan | 29.7832 | 1.3936 | 0.49x |

**Verdict: CPU path (XPU does not win)**

## congestion (demand index_add)

| size | numpy bincount (CPU) | torch cpu | torch xpu | XPU speed-up vs best CPU |
|---|---|---|---|---|
| E=20000, nnz=200000, M=8 | 0.0064 | 0.0281 | 0.0006 | 10.58x |
| E=200000, nnz=2000000, M=8 | 0.0529 | 0.0113 | 0.0037 | 3.07x |

**Verdict: keep the XPU path (wins at the largest size)**

## planner optimise (300 iters)

| size | torch cpu | torch xpu | XPU speed-up vs best CPU |
|---|---|---|---|
| 0571_Brushless_ESC_Brush, M=4 | 5.6180 | 4.7140 | 1.19x |
| 0571_Brushless_ESC_Brush, M=32 | 9.7660 | 7.6500 | 1.28x |

**Verdict: keep the XPU path (wins at the largest size)**

## Summary

- EDT: CPU
- sweep shortest paths (2 layers): CPU
- congestion (demand index_add): XPU
- planner optimise (300 iters): XPU

## Interpretation and what pcbroute uses
- **EDT → CPU (SciPy).** SciPy's linear-time exact EDT beats the brute-force separable torch version on the Arc by
  1.5–4×; a GPU would need a linear-time parallel EDT (e.g. jump flooding, not exact) to compete.
- **Sweep search → CPU.** The `cummin` sweep is exact on XPU (tests) and 2–8× faster than the same sweep on CPU,
  but a plain heap Dijkstra (and the A* the executor actually uses, which explores far fewer cells) is faster at
  board-window sizes. Kept as a tested reference; not used in routing.
- **Congestion accumulation → XPU when the planner runs on XPU** (3–10×, but milliseconds either way).
- **Planner optimisation → XPU only for large boards.** 1.2–1.3× on a 290-connection D3-C board; on D3-A/B boards
  the CPU is faster (launch overhead; see docs/history/M4_REPORT.md). Bench and `auto` plan on the CPU inside worker
  processes, where it runs in parallel with routing; `pcbroute.device.pick_device` selects XPU elsewhere.
- XPU defects found while porting (torch 2.15.0+xpu, Arc 140V, WSL2 driver 32.0.101.9150), all worked around:
  multi-tensor Adam (`foreach=True`) → device lost; `F.one_hot` drops rows; boolean-mask indexing returns wrong
  elements; `Tensor.flip` wrong for short last dimensions.

# Second machine: NVIDIA RTX 3070 Laptop (2026-11-28)

The "XPU" in verdicts below means the GPU path (here CUDA; CuPy for the EDT).

Machine: Intel(R) Core(TM) i7-10875H CPU @ 2.30GHz (16 threads), NVIDIA GeForce RTX 3070 Laptop GPU; torch 2.15.0+cu132; XPU available: False; CUDA available: True. Median of 3 timed runs after a warm-up (seconds); every kernel was checked against its CPU reference first.

## EDT

| size | scipy (CPU) | cupy (cuda) | torch cpu | torch cuda | best GPU speed-up vs best CPU |
|---|---|---|---|---|---|
| 256x256 | 0.0030 | 0.0004 | 0.0235 | 0.0014 | 8.38x |
| 512x512 | 0.0124 | 0.0005 | 0.1529 | 0.0103 | 26.94x |
| 1024x1024 | 0.0658 | 0.0009 | 1.2047 | 0.0745 | 74.80x |

**Verdict: keep the XPU path (wins at the largest size)**

## sweep shortest paths (2 layers)

| size | Dijkstra heapq (CPU) | numpy sweep (CPU) | torch cpu | torch cuda | best GPU speed-up vs best CPU |
|---|---|---|---|---|---|
| 64x64 | 0.0358 | 0.0979 | 0.1370 | 0.1613 | 0.22x |
| 128x128 | 0.1349 | 0.6448 | 0.7566 | 0.3727 | 0.36x |
| 256x256 | 0.5598 | nan | 4.3238 | 0.6650 | 0.84x |

**Verdict: CPU path (XPU does not win)**

## congestion (demand index_add)

| size | numpy bincount (CPU) | torch cpu | torch cuda | best GPU speed-up vs best CPU |
|---|---|---|---|---|
| E=20000, nnz=200000, M=8 | 0.0025 | 0.0003 | 0.0001 | 2.28x |
| E=200000, nnz=2000000, M=8 | 0.0565 | 0.0113 | 0.0007 | 16.14x |

**Verdict: keep the XPU path (wins at the largest size)**

## planner optimise (300 iters)

| size | torch cpu | torch cuda | best GPU speed-up vs best CPU |
|---|---|---|---|
| dual_smd, M=4 | 1.8050 | 1.1510 | 1.57x |
| dual_smd, M=32 | 11.5840 | 3.7130 | 3.12x |

**Verdict: keep the XPU path (wins at the largest size)**

## Summary

- EDT: XPU
- sweep shortest paths (2 layers): CPU
- congestion (demand index_add): XPU
- planner optimise (300 iters): XPU
