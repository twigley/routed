"""numba CPU scans (copperway/router/cpu_scan.py) give the plain relaxation's distances and the plain trace's paths."""
import pytest
import torch

pytest.importorskip("numba")
from copperway.router import cpu_scan, grid  # noqa: E402

INF = float("inf")


def _case(seed, B=3, L=2, H=70, W=50, blocked=0.25, nsrc=1):
    g = torch.Generator().manual_seed(seed)
    C = torch.rand((B, L, H, W), generator=g) * 5 + 1
    C[torch.rand(C.shape, generator=g) < blocked] = INF
    D = torch.full(C.shape, INF)
    for b in range(B):
        for _ in range(nsrc):
            D[b, int(torch.randint(L, (1,), generator=g)), int(torch.randint(H, (1,), generator=g)), int(torch.randint(W, (1,), generator=g))] = 0
    D.masked_fill_(~torch.isfinite(C), INF)
    CV = torch.rand((B, H, W), generator=g) * 3 + 1
    return D, C, CV


def _plain_step(C):
    H, W = C.shape[-2:]
    pp = torch.nn.functional.pad(torch.isfinite(C), (1, 1, 1, 1), value=False)
    ok = {(dy, dx): pp[..., 1 - dy:1 - dy + H, 1:1 + W] & pp[..., 1:1 + H, 1 - dx:1 - dx + W] for dy, dx, _ in grid.DIRS[4:]}
    return {(dy, dx): C if not (dy and dx) else torch.where(ok[(dy, dx)], ln * C, INF) for dy, dx, ln in grid.DIRS}


@pytest.mark.parametrize("seed,blocked,L", [(0, 0.25, 2), (1, 0.0, 2), (2, 0.5, 3), (3, 0.3, 1)])
def test_scan_fixed_point_equals_plain(seed, blocked, L):
    D, C, CV = _case(seed, L=L, blocked=blocked, nsrc=2)
    assert cpu_scan.available(D)
    a, b = D.clone(), D.clone()
    na = grid.relax(a, _plain_step(C), CV[:, None], 10_000, scan=False)
    nb = grid.relax(b, C, CV[:, None], 10_000, scan=True)
    assert torch.equal(a, b) and torch.isfinite(a).sum() > 500 and nb < na


@pytest.mark.parametrize("tie", [0.0, 0.01])
def test_search_paths_equal_plain(monkeypatch, tie):
    """grid.search with the numba scans returns the plain search's paths (cells and order)."""
    monkeypatch.setattr(grid, "TIE", tie)
    L, H, W = 2, 40, 45
    g = torch.Generator().manual_seed(5)
    C = torch.rand((3, L, H, W), generator=g) * 3 + 1
    C[torch.rand(C.shape, generator=g) < 0.2] = INF
    CV = torch.rand((3, H, W), generator=g) + 0.5
    jobs = []
    for b in range(3):
        free = torch.nonzero(torch.isfinite(C[b])).numpy()
        s, d = free[b * 7], free[-1 - b * 5]
        jobs.append(dict(net=b, win=(0, H, 0, W), src=s[None].copy(), dst=d[None].copy()))
    fake_grid = type("G", (), {"device": torch.device("cpu"), "L": L})()
    out = {}
    for flag in ("1", "0"):
        monkeypatch.setenv("COPPERWAY_CPU_SCAN", flag)
        out[flag] = grid.search(fake_grid, jobs, C.clone(), CV.clone())
    assert any(p is not None for p in out["1"])
    for p, q in zip(out["1"], out["0"]):
        assert (p is None) == (q is None) and (p is None or (p == q).all())


def test_off_switch_and_dtype(monkeypatch):
    monkeypatch.setenv("COPPERWAY_CPU_SCAN", "0")
    assert not cpu_scan.available(torch.zeros(1, 1, 2, 2))
    monkeypatch.delenv("COPPERWAY_CPU_SCAN")
    assert not cpu_scan.available(torch.zeros(1, 1, 2, 2, dtype=torch.float64))


def test_xpu_without_triton_scans_yields_to_cpu_numba(monkeypatch):
    import torch
    from copperway import device
    from copperway.router import sweep
    monkeypatch.delenv("COPPERWAY_DEVICE", raising=False)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    monkeypatch.setattr(torch, "xpu", type("X", (), {"is_available": staticmethod(lambda: True)}), raising=False)
    zeros = torch.zeros  # (a torch without XPU support, such as the CUDA build, cannot make a tensor on "xpu")
    monkeypatch.setattr(torch, "zeros", lambda *a, device=None, **k: zeros(*a, **k))
    monkeypatch.setattr(sweep, "available", lambda D: False)  # slow XPU path, as on Windows
    assert device.pick_device() == "cpu"
    monkeypatch.setattr(sweep, "available", lambda D: True)
    assert device.pick_device() == "xpu"
