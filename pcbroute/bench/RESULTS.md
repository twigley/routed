# M8 — GPU kernel benchmarks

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
  the CPU is faster (launch overhead; see docs/M4_REPORT.md). Bench and `auto` plan on the CPU inside worker
  processes, where it runs in parallel with routing; `pcbroute.device.pick_device` selects XPU elsewhere.
- XPU defects found while porting (torch 2.15.0+xpu, Arc 140V, WSL2 driver 32.0.101.9150), all worked around:
  multi-tensor Adam (`foreach=True`) → device lost; `F.one_hot` drops rows; boolean-mask indexing returns wrong
  elements; `Tensor.flip` wrong for short last dimensions.
