import math

from pcbroute.select import potential


def test_phi_matches_formula():
    per_net = {"A": 2, "B": 1, "C": 0}
    expect = -(3 * math.log(1 + 2 / 2) + math.log(1 + 2 / 2) + math.log(1 + 1 / 2) + 0.002 * 100 + 0.1 * 3)
    assert potential.phi(per_net, 100, 3) == expect


def test_rank_puts_clean_pass_first():
    clean = {"clean_pass": True, "phi": potential.phi({}, 500, 10)}
    dirty = {"clean_pass": False, "phi": potential.phi({"A": 1}, 100, 0)}
    assert dirty["phi"] > clean["phi"]  # Phi alone would pick the violating board
    assert max([dirty, clean], key=potential.rank_key) is clean


def test_pareto():
    c = [{"cp": 1, "drv": 0, "vias": 4, "wirelength_mm": 100}, {"cp": 1, "drv": 0, "vias": 2, "wirelength_mm": 120},
         {"cp": 1, "drv": 0, "vias": 5, "wirelength_mm": 130}, {"cp": 0, "drv": 3, "vias": 0, "wirelength_mm": 50}]
    assert potential.pareto(c) == [c[0], c[1], c[3]]


def test_portfolio_deterministic_across_worker_counts(tmp_path):
    from pathlib import Path

    import pytest

    from pcbroute import portfolio
    from pcbroute.executor.engine_client import engine_paths
    if not (engine_paths()["module_dir"] / "kicad_rl_router.so").exists():
        pytest.skip("engine not built")
    board = Path(__file__).parent / "fixtures/ecc83/ecc83-pp.kicad_pcb"
    key = lambda cs: [(c["candidate"], c["clean_pass"], c["phi"], c["vias"]) for c in cs]
    a = portfolio.run(board, tmp_path / "a", k=3, workers=1, strip=True, seconds=60)
    b = portfolio.run(board, tmp_path / "b", k=3, workers=3, strip=True, seconds=60)
    assert key(a) == key(b) and a[0]["clean_pass"]
