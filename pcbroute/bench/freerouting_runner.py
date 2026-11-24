"""Local Freerouting baseline under the same protocol as pcbroute (§2.1 note: compare against our own runs).

Freerouting 2.1.0 (sha256-pinned), `-mp 10`, 4 GiB heap — PCBWorld's settings. Input: PCBWorld's DSN export of
each D3 board; output SES is injected into the unrouted board and judged by the same engine evaluator as
pcbroute (engine DRC: 0 unrouted + 0 violations).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from ..executor.worker import evaluate_file
from . import pcbworld_bench, ses_to_kicadpcb

JAR = Path(os.environ.get("PCBROUTE_FREEROUTING_JAR",
                          pcbworld_bench.ROOT / ".work" / "freerouting" / "freerouting-2.1.0.jar"))
STEM = "processed_v9_guide_v3_unrouted"


def _java() -> str:
    return os.environ.get("PCBROUTE_JAVA") or str(Path(sys.executable).with_name("java"))


def _one(args) -> dict:
    bid, out_dir, timeout_s, max_passes = args
    src = pcbworld_bench.data_root() / "pcbench" / "exacad_sorted_dsn" / bid
    d = Path(out_dir) / bid
    d.mkdir(parents=True, exist_ok=True)
    ses, routed = d / f"{bid}.ses", d / f"{STEM}.kicad_pcb"
    for ext in (".kicad_pro", ".kicad_dru"):
        if (src / f"{STEM}{ext}").exists():
            shutil.copy(src / f"{STEM}{ext}", routed.with_suffix(ext))
    cmd = [_java(), "-Djava.awt.headless=true", f"-Djava.io.tmpdir={d}", "-Xmx4g", "-jar", str(JAR),
           "-de", str(src / f"{STEM}.dsn"), "-do", str(ses), "-mp", str(max_passes)]
    t0 = time.monotonic()
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
        status = "ok"
    except subprocess.TimeoutExpired:
        status = "timeout"
    secs = round(time.monotonic() - t0, 2)
    if not ses.exists() or ses.stat().st_size == 0:
        return {"board_id": bid, "status": status if status != "ok" else "no_output", "seconds": secs, "clean_pass": False}
    try:
        ses_to_kicadpcb.convert(ses, src / f"{STEM}.kicad_pcb", routed)
        m = evaluate_file(routed, python=sys.executable)
    except Exception as e:  # noqa: BLE001
        return {"board_id": bid, "status": f"error: {e}", "seconds": secs, "clean_pass": False}
    return {"board_id": bid, "status": status, "seconds": secs, **m}


def run(split: str, out_dir: Path, workers: int = 1, limit: int | None = None, timeout_s: float = 600,
        max_passes: int = 10, part: str = "test") -> dict:
    if not JAR.exists():
        raise FileNotFoundError(f"Freerouting jar not found: {JAR}")
    out_dir = Path(out_dir) / (f"{split}-freerouting" if part == "test" else f"{split}-{part}-freerouting")
    out_dir.mkdir(parents=True, exist_ok=True)
    ids = [b for b, _ in pcbworld_bench.boards(split, part)][:limit]
    rows, t0 = [], time.monotonic()
    with ProcessPoolExecutor(max_workers=max(1, workers)) as ex, open(out_dir / "results.jsonl", "w") as f:
        for fut in as_completed([ex.submit(_one, (b, str(out_dir), timeout_s, max_passes)) for b in ids]):
            row = fut.result()
            rows.append(row)
            f.write(json.dumps(row) + "\n")
            f.flush()
    n = len(rows)
    ok = [r for r in rows if "drv" in r]
    summ = {"split": split, "router": "freerouting-2.1.0", "boards": n,
            "cp": sum(r["clean_pass"] for r in rows) / n if n else 0.0,
            "routability": sum(r.get("unrouted", 1) == 0 for r in rows) / n if n else 0.0,
            "drv_mean": sum(r["drv"] for r in ok) / len(ok) if ok else None,
            "vias_mean": sum(r["vias"] for r in ok) / len(ok) if ok else None,
            "wirelength_mean_mm": sum(r["wirelength_mm"] for r in ok) / len(ok) if ok else None,
            "board_seconds_mean": sum(r["seconds"] for r in rows) / n if n else None,
            "status": {s: sum(r["status"] == s for r in rows) for s in {r["status"] for r in rows}},
            "wall_seconds": round(time.monotonic() - t0, 1), "workers": workers, "max_passes": max_passes}
    (out_dir / "summary.json").write_text(json.dumps(summ, indent=2))
    return summ
