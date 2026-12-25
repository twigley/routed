"""The Rust core (rust/pcbroute-core) gives bit-identical distances and paths to the Triton kernels in sweep.py."""
import json

import pytest
import torch

from copperway.router import core, sweep
from copperway.router.grid import TIE

pc = core.load() if torch.cuda.is_available() else None
pytestmark = pytest.mark.skipif(pc is None or sweep.triton is None or not sweep.available(torch.zeros(1, device="cuda") if torch.cuda.is_available()
                                                                   else torch.zeros(1)), reason="needs CUDA, Triton and pcbroute_core")


def _search(D, C, CV, rust: bool):
    B, L, H, W = D.shape
    stream = torch.cuda.current_stream().cuda_stream
    cache = {}
    for _ in range(500):
        flag = torch.zeros(5, dtype=torch.int32, device=D.device)  # (the core's kernels read a round state: done = [3])
        if not rust:
            sweep.relax(D, C, flag, cache)
            sweep.via(D, CV)
        else:
            if "T" not in cache:
                cache["T"] = C.transpose(-1, -2).contiguous()
                cache["Dt"] = torch.empty_like(cache["T"])
            Dt, Ct = cache["Dt"], cache["T"]
            Dt.copy_(D.transpose(-1, -2))
            for dx in (1, -1):
                pc.scan(Dt.data_ptr(), Ct.data_ptr(), flag.data_ptr(), B * L, W, H, H, dx, 0, stream)
            D.copy_(Dt.transpose(-1, -2))
            for dy, dx in ((1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                pc.scan(D.data_ptr(), C.data_ptr(), flag.data_ptr(), B * L, H, W, W + H - 1 if dx else W, dy, dx, stream)
            pc.via(D.data_ptr(), CV.data_ptr(), B, H * W, L, flag.data_ptr(), stream)
        if not int(flag[0].item()):
            return


@pytest.mark.parametrize("shape", [(1, 1, 7, 5), (3, 2, 40, 63), (2, 4, 130, 257), (1, 2, 300, 129)])
def test_rust_core_matches_triton(shape):
    B, L, H, W = shape
    g = torch.Generator(device="cuda").manual_seed(1)
    C = torch.rand(B, L, H, W, device="cuda", generator=g) * 3 + 1
    C[torch.rand(C.shape, device="cuda", generator=g) < 0.25] = float("inf")
    CV = torch.rand(B, H, W, device="cuda", generator=g) * 8 + 1
    D0 = torch.full_like(C, float("inf"))
    D0[:, 0, H // 2, W // 3] = 0.0
    start = torch.full((B,), (L - 1) * H * W + (H - 3) * W + (W - 2), dtype=torch.int64, device="cuda")
    maxlen = 4 * (H + W) * L
    Da, Db = D0.clone(), D0.clone()
    _search(Da, C, CV, rust=False)
    _search(Db, C, CV, rust=True)
    assert torch.equal(Da, Db)
    ca, na = sweep.trace(Da, C, CV, start, maxlen)
    cb = torch.empty((B, maxlen), dtype=torch.int64, device="cuda")
    nb = torch.empty((B,), dtype=torch.int64, device="cuda")
    pc.trace(Db.data_ptr(), C.data_ptr(), CV.data_ptr(), start.data_ptr(), cb.data_ptr(), nb.data_ptr(), B, H, W, maxlen,
             float(TIE), L, torch.cuda.current_stream().cuda_stream)
    assert torch.equal(na, nb) and all(torch.equal(ca[b, :na[b]], cb[b, :nb[b]]) for b in range(B))


@pytest.mark.parametrize("hard", [False, True])
@pytest.mark.parametrize("classes", [False, True])
def test_rust_costs_match_torch(monkeypatch, tmp_path, hard, classes):
    # a real board a few rounds in (occupancy, history, footprints, wide power nets): every batch's cost maps equal
    from pathlib import Path

    from copperway.router import board as bmod
    from copperway.router.route import Router
    src = Path(__file__).parent / "fixtures" / "pic_programmer" / "pic_programmer.kicad_pcb"
    if classes:  # a user class: a required track width, a larger clearance and a larger via
        pro = json.loads(src.with_suffix(".kicad_pro").read_text())
        ns = pro["net_settings"]
        ns["classes"].append({"name": "Wide", "clearance": 0.3, "track_width": 0.8, "via_diameter": 2.0, "via_drill": 0.8})
        ns["netclass_patterns"] = [{"netclass": "Wide", "pattern": x} for x in ("*VCC*", "*VPP*", "*PC-CLOCK*")]
        (tmp_path / src.name).write_text(src.read_text())
        src = tmp_path / src.name
        src.with_suffix(".kicad_pro").write_text(json.dumps(pro))
    b = bmod.load(src)
    r = Router(b, 0.1, "cuda")
    r.run(iters=3, budget_s=120, log=lambda *_: None)
    jobs = [j for j in r.jobs if j["path"] is not None]
    assert any(r.extra[j["net"]] for j in jobs), "the fixture should exercise a wider net"
    if classes:
        assert any(r.must[j["net"]] for j in jobs) and any(r.vgrow)
    for n in range(0, len(jobs), 7):
        batch = jobs[n:n + 7]
        monkeypatch.setenv("COPPERWAY_CORE", "0")
        Ca, CVa = r._costs(batch, 3.7, hard)
        monkeypatch.setenv("COPPERWAY_CORE", "1")
        Cb, CVb = r._costs(batch, 3.7, hard)
        assert torch.equal(Ca, Cb) and torch.equal(CVa, CVb)
