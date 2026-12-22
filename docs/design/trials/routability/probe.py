"""Route a placed board in memory and list what stays open.

    python docs/design/trials/routability/probe.py BOARD.kicad_pcb OUT.json SECONDS

The script writes no board. OUT.json holds the count of open connections, each open connection with its net, parts
and pads, and the negotiation history of the router in cells of about 1 mm. It uses the same router and rules as
`python -m pcbroute.router.route BOARD OUT --no-drc`, with the default device.

This is the tool of docs/design/PLACEMENT_ROUTABILITY.md. `feedback()` gives the open connections in the shape that
`pcbroute.place.placer.place(feedback=...)` takes.
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np


def probe(path: Path, budget: float, iters: int = 2000, device: str | None = None) -> dict:
    from pcbroute.constraints import rules_file
    from pcbroute.router import board as bmod, mps_env, route as rmod
    path = Path(path)
    t0 = time.monotonic()
    rules = rules_file.inferred(path)
    b = bmod.load(path, "jlcpcb", keep="locked", rules_file=rules, rules_name=rules_file.INFERRED if rules else None)
    r = rmod.Router(b, b.rules.pitch(), device or mps_env.default_device(), None)
    rounds: list[dict] = []
    rep = r.run(iters, budget, log=rounds.append)
    pads = len(b.pads)

    def end(q: int) -> dict:
        xy = [round(v, 3) for v in r.where[q]]
        return {"ref": b.pads[q].ref, "pad": b.pads[q].num, "xy": xy} if q < pads else {"ref": None, "pad": None, "xy": xy}

    fails = [{"net": b.nets[j["net"]], "a": end(j["pads"][0]), "b": end(j["pads"][1]), "fanout": bool(j.get("via_end"))}
             for j in r.jobs if j["path"] is None]
    k = max(1, int(round(1.0 / r.g.pitch)))
    h = r.hist.sum(0).cpu().numpy()
    rows, cols = (h.shape[0] // k) * k, (h.shape[1] // k) * k
    cells = h[:rows, :cols].reshape(rows // k, k, cols // k, k).sum((1, 3))
    negotiation = [x for x in rounds if "iter" in x]
    return {"board": str(path), "connections": rep["connections"], "unrouted": rep["unrouted"], "seconds": rep["seconds"],
            "total_s": round(time.monotonic() - t0, 1), "rounds": len(negotiation), "first_round": negotiation[:1],
            "last_round": negotiation[-1:], "fails": fails,
            "history": {"x0": r.g.x0, "y0": r.g.y0, "cell_mm": k * r.g.pitch, "map": np.round(cells, 1).tolist()}}


def feedback(result: dict) -> dict:
    """{"nets": {net: open connections}, "parts": {reference: open pads}} from a probe result."""
    out: dict = {"nets": {}, "parts": {}}
    for f in result["fails"]:
        out["nets"][f["net"]] = out["nets"].get(f["net"], 0) + 1
        for e in (f["a"], f["b"]):
            if e.get("ref"):
                out["parts"][e["ref"]] = out["parts"].get(e["ref"], 0) + 1
    return out


if __name__ == "__main__":
    warnings.filterwarnings("ignore")
    res = probe(Path(sys.argv[1]), float(sys.argv[3]))
    Path(sys.argv[2]).parent.mkdir(parents=True, exist_ok=True)
    Path(sys.argv[2]).write_text(json.dumps(res))
    print(json.dumps({k: v for k, v in res.items() if k not in ("history", "fails")}), len(res["fails"]))
