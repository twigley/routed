import pytest

torch = pytest.importorskip("torch")
pytestmark = pytest.mark.skipif(not (hasattr(torch, "xpu") and torch.xpu.is_available()), reason="no Intel GPU (XPU)")


def test_shim_ops_match_cpu_on_xpu():
    # stock XPU (torch 2.15+xpu, Lunar Lake, WSL2): nonzero, bool masks, unique, repeat_interleave(tensor) are wrong
    from copperway.router import xpu_compat
    xpu_compat.install()
    g = torch.Generator().manual_seed(0)
    m = torch.rand(5000, generator=g) < 0.4
    cnt = torch.randint(0, 40, (300,), generator=g)
    assert torch.equal(m.to("xpu").nonzero().cpu(), m.nonzero())
    assert torch.equal(torch.repeat_interleave(torch.arange(300, device="xpu"), cnt.to("xpu")).cpu(),
                       torch.repeat_interleave(torch.arange(300), cnt))
    assert torch.equal(torch.arange(5000, device="xpu")[m.to("xpu")].cpu(), torch.arange(5000)[m])
