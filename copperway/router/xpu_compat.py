"""Work-arounds for PyTorch XPU ops that return wrong results on some stacks (seen: torch 2.15+xpu, Lunar Lake iGPU,
WSL2: nonzero / boolean indexing / masked_select / unique drop elements, repeat_interleave with a tensor of
counts returns the wrong rows; sort, cumsum, gather, count_nonzero and repeat_interleave(int) are right).

install() patches only tensors on an XPU device, and only when needed() finds a stock op wrong (fixed by
compute runtime 26.40 on Lunar Lake / WSL2); everything else goes to the original op unchanged. Remove this
module when `python -m copperway.router.xpu_compat` reports the stock ops correct.
"""
from __future__ import annotations

import torch

_ORIG = {}


def _is_xpu(t) -> bool:
    return isinstance(t, torch.Tensor) and t.device.type == "xpu"


def _flat_nonzero(t: torch.Tensor) -> torch.Tensor:
    """Flat indices of the nonzero entries, ascending (a stable sort puts the True entries first)."""
    m = t.reshape(-1) != 0
    return torch.argsort(~m, stable=True)[:int(m.sum())]


def _nonzero(self, *, as_tuple=False):
    if not _is_xpu(self):
        return _ORIG["nonzero"](self, as_tuple=as_tuple)
    flat = _flat_nonzero(self)
    cols = []
    for size in reversed(self.shape):
        cols.append(flat % size)
        flat = flat // size
    cols.reverse()
    if as_tuple:
        return tuple(cols)
    return torch.stack(cols, 1) if cols else flat.new_zeros((int(self != 0), 0))


def _fix_key(key):
    """Boolean masks in an index become the equivalent integer index tensors."""
    keys = key if isinstance(key, tuple) else (key,)
    if not any(_is_xpu(k) and k.dtype == torch.bool for k in keys):
        return key
    out = []
    for k in keys:
        if _is_xpu(k) and k.dtype == torch.bool:
            out.extend(_nonzero(k, as_tuple=True) if k.dim() else (k,))
        else:
            out.append(k)
    return tuple(out)


def _getitem(self, key):
    return _ORIG["getitem"](self, _fix_key(key) if _is_xpu(self) else key)


def _setitem(self, key, value):
    return _ORIG["setitem"](self, _fix_key(key) if _is_xpu(self) else key, value)


def _masked_select(self, mask):
    if _is_xpu(self):
        a, b = torch.broadcast_tensors(self, mask)
        return a.reshape(-1)[_flat_nonzero(b)]
    return _ORIG["masked_select"](self, mask)


def _unique(x, *a, **k):
    if not _is_xpu(x) or a or k.get("return_inverse") or k.get("return_counts") or k.get("dim") is not None:
        return _ORIG["unique"](x, *a, **k)
    s = x.reshape(-1).sort().values
    if not len(s):
        return s
    return s[torch.cat([s.new_ones(1, dtype=torch.bool), s[1:] != s[:-1]])]  # (bool index: via _fix_key)


def _repeat_interleave(x, repeats=None, dim=None, *, output_size=None):
    if not _is_xpu(x) or not isinstance(repeats, torch.Tensor):  # (an int count is right on XPU)
        return _ORIG["repeat_interleave"](x, repeats, dim=dim, output_size=output_size)
    # shortcut: on the CPU and back (a host sync and a copy); a sort/cumsum version was wrong at some sizes
    return _ORIG["repeat_interleave"](x.cpu(), repeats.cpu(), dim=dim, output_size=output_size).to(x.device)


_NEEDED: list[bool] = []


def needed() -> bool:
    """Whether this stack's stock XPU ops are wrong (a quick probe, once; COPPERWAY_XPU_SHIM=1 / 0 forces it)."""
    import os
    force = os.environ.get("COPPERWAY_XPU_SHIM")
    if force in ("0", "1"):
        return force == "1"
    if not _NEEDED:
        _NEEDED.append(not all(stock_report((100, 1000, 100_000)).values()))
    return _NEEDED[0]


def install() -> None:
    if _ORIG or not needed():
        return
    _ORIG.update(nonzero=torch.Tensor.nonzero, getitem=torch.Tensor.__getitem__, setitem=torch.Tensor.__setitem__,
                 masked_select=torch.Tensor.masked_select, unique=torch.unique,
                 repeat_interleave=torch.repeat_interleave)
    torch.Tensor.nonzero = _nonzero
    torch.nonzero = lambda t, *, as_tuple=False: _nonzero(t, as_tuple=as_tuple)
    torch.Tensor.__getitem__ = _getitem
    torch.Tensor.__setitem__ = _setitem
    torch.Tensor.masked_select = _masked_select
    torch.unique = _unique
    torch.repeat_interleave = _repeat_interleave
    torch.Tensor.repeat_interleave = lambda self, repeats=None, dim=None, *, output_size=None: _repeat_interleave(
        self, repeats, dim=dim, output_size=output_size)


def stock_report(sizes=(4, 10, 100, 1000, 100_000, 1_000_000)) -> dict:
    """Each stock XPU op the shim replaces, against the CPU's answer, at several sizes: {op: ok}. All True = the
    shim is no longer needed (drop `xpu_compat.install()` in Router.__init__)."""
    g = torch.Generator().manual_seed(0)
    ok = dict.fromkeys(("nonzero", "bool index", "unique", "repeat_interleave(tensor)"), True)
    for n in sizes:
        m = torch.rand(n, generator=g) < 0.4
        v = torch.randint(0, 50, (n,), generator=g)
        cnt = torch.randint(0, 40, (n // 20 + 3,), generator=g)
        mx, vx = m.to("xpu"), v.to("xpu")
        ok["nonzero"] &= torch.equal(torch.Tensor.nonzero(mx).cpu(), m.nonzero())
        ok["bool index"] &= torch.equal(torch.Tensor.__getitem__(vx, mx).cpu(), v[m])
        ok["unique"] &= torch.equal(torch.unique(vx).cpu(), torch.unique(v))
        ok["repeat_interleave(tensor)"] &= torch.equal(
            torch.repeat_interleave(torch.arange(len(cnt), device="xpu"), cnt.to("xpu")).cpu(),
            torch.repeat_interleave(torch.arange(len(cnt)), cnt))
    return ok


if __name__ == "__main__":  # self-check: patched XPU ops against the CPU's
    import warnings
    warnings.simplefilter("ignore")
    rep = stock_report()
    print("stock XPU ops:", {k: "ok" if v else "WRONG" for k, v in rep.items()})
    print("-> shim", "NOT needed on this stack" if all(rep.values()) else "still needed")
    stock = {n: getattr(torch.Tensor, n) for n in ("nonzero",)}
    g = torch.Generator().manual_seed(0)
    bad_stock = bad = 0
    for n in (4, 10, 100, 1000, 100_000):
        m = torch.rand(n, generator=g) < 0.4
        v = torch.randint(0, 50, (n,), generator=g)
        bad_stock += int(stock["nonzero"](m.to("xpu")).numel() != m.nonzero().numel())
        m2 = torch.rand(7, 9, 11, generator=g) < 0.3
        ref = (m.nonzero(), v[m], torch.unique(v), m2.nonzero(), m2.nonzero(as_tuple=True))
        install()
        mx, vx, m2x = m.to("xpu"), v.to("xpu"), m2.to("xpu")
        got = (mx.nonzero(), vx[mx], torch.unique(vx), m2x.nonzero(), m2x.nonzero(as_tuple=True))
        ok = all(torch.equal(a.cpu(), b) for a, b in zip(got[:4], ref[:4])) and \
            all(torch.equal(a.cpu(), b) for a, b in zip(got[4], ref[4]))
        cnt = torch.randint(0, 40, (n // 20 + 3,), generator=g)  # tensor repeat counts (stock XPU: wrong rows)
        ok &= torch.equal(torch.repeat_interleave(torch.arange(len(cnt), device="xpu"), cnt.to("xpu")).cpu(),
                          torch.repeat_interleave(torch.arange(len(cnt)), cnt))
        w = torch.zeros(n, dtype=torch.long, device="xpu")
        w[mx] = 7
        ok &= torch.equal(w.cpu(), torch.where(m, 7, 0))
        print(n, "ok" if ok else "MISMATCH")
        bad += not ok
    print("stock XPU nonzero wrong in", bad_stock, "of 5 sizes; patched mismatches:", bad)
