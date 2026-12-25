"""Compare two versions of the router on rented GPUs (modal.com): many boards at the same time, with a limit on the cost.

    modal run scripts/modal_trial.py --old OLD --new NEW --corpus CORPUS --out OUT --boards a,b --orders 3 --max-usd 5

OLD, NEW: folders with the source of each version, with the compiled core in `site` (see docs/design/BENCHMARK_PROTOCOL.md).
CORPUS: folders with the boards and a manifest.json, separated by commas. OUT gets rows.jsonl, and a report, a log and the routed board for each run.
The same command starts again where it stopped. With `modal run --detach`, the jobs also go on if this computer sleeps or loses its
network: the same command then collects their results (OUT/calls.json has their names).

One job is one board with one order of the connections. It runs both versions on the same machine, one after the other, and the
version that starts changes with the order. The sources and the board go to your Modal account.
The first job runs alone. If it gives no result, nothing else starts.
The limit on the cost holds for one start of the command, not for the ones before it.
Without --go, the command only prints the runs and the highest cost."""
import gzip
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

import modal

GPU, CORES, MEMORY_MB = "A10", 4.0, 16384
USD_S = 0.000275 + CORES * 0.0000131 + MEMORY_MB / 1024 * 0.00000222  # for each second (modal.com/pricing, 2026-12-24)
START_S = 30  # seconds to start a machine: paid, but not in the time of a run
LONGEST_S = int(os.environ.get("COPPERWAY_JOB_S", "1500"))  # a job ends here at the latest

app = modal.App("copperway-trial")
image = (
    modal.Image.from_registry("runpod/pytorch:2.2.0-cu1320-torch2150-ubuntu2404")
    .env({"PIP_BREAK_SYSTEM_PACKAGES": "1", "DEBIAN_FRONTEND": "noninteractive"})
    .run_commands(
        "pip install --no-cache-dir numpy==2.5.4 scipy==1.18.1 matplotlib==3.11.2 pyyaml jsonschema",
        "apt-get update && apt-get install -y --no-install-recommends software-properties-common",
        "add-apt-repository -y ppa:kicad/kicad-10.0-releases && apt-get update && apt-get install -y --no-install-recommends kicad",
        "kicad-cli version && python -c 'import torch, triton; print(torch.__version__, triton.__version__)'"))


def row_of(report: dict) -> dict:
    """The numbers of one run, with the names that the trials in docs/design/trials use."""
    k = report.get("kicad_drc") or {}
    return dict(pitch=report["pitch"], conn=report["connections"], router=report["unrouted"], errors=k.get("routing_errors"),
                by_type=k.get("routing_by_type"),
                open=max(k["unconnected"], report["unrouted"]) if k.get("unconnected_capped") else k.get("unconnected"),
                why=(report.get("open_reasons") or {}).get("by_category"), profile=report["profile"], search=report["seconds"],
                setup=report["setup_s"], timing=report.get("timing_s"), vias=report["vias"], length=report["quality"].get("length_mm"),
                device=report["device"], pairs=[v["held"] for v in (report["quality"].get("pair_gap") or {}).values()],
                joined=report.get("joined_by_smaller_vias", 0), small=(report.get("small_vias") or {}).get("count", 0))


# (block_network would also stop the results: Modal sends them back through a file store)
@app.function(image=image, gpu=GPU, cpu=CORES, memory=MEMORY_MB, timeout=LONGEST_S, retries=0, scaledown_window=5)
def job(sources: dict, board: bytes, pcb: str, slug: str, order: int, budget: int, longest: int) -> dict:
    """Both versions on one board. sources: {"old" / "new": a tar file}. Returns the seconds and one result for each version."""
    t0, out = time.time(), []
    host = subprocess.run("nvidia-smi --query-gpu=name --format=csv,noheader; nproc", shell=True, capture_output=True, text=True).stdout.split("\n")
    with tempfile.TemporaryDirectory() as td:
        for name, data in (*sources.items(), ("board", board)):
            tarfile.open(fileobj=io.BytesIO(data)).extractall(Path(td) / name, filter="data")
        for arm in ("old", "new") if order % 2 else ("new", "old"):
            src, dst, t = Path(td) / arm, Path(td) / f"out-{arm}", time.time()
            cmd = [sys.executable, "-P", str(src / "scripts/compare_versions.py"), "--child", str(order), "0",
                   str(Path(td) / "board" / pcb), str(dst), "--budget", str(budget), "--plain"]
            env = {**os.environ, "PYTHONPATH": f"{src / 'site'}:{src}"}
            left = max(1, longest - 60 - (time.time() - t0))
            try:
                p = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=left)
                code, log = p.returncode, p.stdout
            except subprocess.TimeoutExpired as e:
                code, log = "timeout", (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else e.stdout or ""
            f = dst / "report.json"
            out.append(dict(row=dict(board=slug, arm=arm, order=order, code=code, wall=round(time.time() - t, 1), host=host[:2]),
                            log=log, report=f.read_text() if f.exists() else None,
                            pcb=next((gzip.compress(b.read_bytes()) for b in dst.glob("*.kicad_pcb")), None)))
    return {"seconds": round(time.time() - t0, 1), "runs": out}


# (pcbroute: the name of the package before 2026-12-25, for a comparison with an older version)
def pack(folder: Path, names) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for n in names:
            if (folder / n).exists():
                t.add(folder / n, arcname=n, filter=lambda i: None if "__pycache__" in i.name else i)
    return buf.getvalue()


def stages(log: str) -> dict:
    out: dict = {}
    for line in log.splitlines():
        if line.startswith("STAGE "):
            out.update(json.loads(line[6:]))
    out.pop("nets", None)
    return out


@app.local_entrypoint()
def main(old: str, new: str, corpus: str, out: str, boards: str, orders: int = 3, budget: int = 300, max_usd: float = 1.0,
         parallel: int = 8, go: bool = False):
    where = {}
    for c in map(Path, corpus.split(",")):
        for e in json.loads((c / "manifest.json").read_text(encoding="utf-8")):
            where.setdefault(e["slug"], (c / e["slug"], e["local_pcb"]))
    dst = Path(out)
    dst.mkdir(parents=True, exist_ok=True)
    rows = dst / "rows.jsonl"
    have = {(r["board"], r["arm"], r["order"]) for r in map(json.loads, rows.read_text().splitlines()) if "error" not in r} if rows.exists() else set()
    names = [b.split(":") for b in boards.split(",")]  # "board" or "board:1" (its own number of orders)
    if missing := [b[0] for b in names if b[0] not in where]:
        raise SystemExit(f"not in the corpus: {', '.join(missing)}")
    todo = [(b[0], o) for o in range(1, max(orders, *(int(b[1]) for b in names if len(b) > 1), 0) + 1) for b in names
            if o <= (int(b[1]) if len(b) > 1 else orders) and not {(b[0], a, o) for a in ("old", "new")} <= have]
    most = lambda n: n * (LONGEST_S + START_S) * USD_S  # noqa: E731
    print(f"{len(todo)} jobs, {2 * len(todo)} runs. About {len(todo) * (2 * (budget + 60) + START_S) * USD_S:.2f} USD, never more than "
          f"{min(max_usd, most(len(todo))):.2f} USD")
    if not go:
        print("Nothing started. Add --go to start.")
        return
    sources = {a: pack(Path(p), ("copperway", "pcbroute", "scripts", "docs", "pyproject.toml", "site")) for a, p in (("old", old), ("new", new))}
    for a, p in (("old", old), ("new", new)):
        if not (Path(p) / "site").exists():
            raise SystemExit(f"{p}: no `site` folder with the compiled core")
    spent, running, good, failed = 0.0, {}, False, 0
    calls = dst / "calls.json"  # the jobs that were started and have no result here yet
    note = lambda: calls.write_text(json.dumps([[c.object_id, *w] for c, w in running.items()]))  # noqa: E731
    for name, slug, order in json.loads(calls.read_text()) if calls.exists() else ():
        if (slug, order) in todo:
            todo.remove((slug, order))
            running[modal.FunctionCall.from_id(name)] = slug, order
    while todo or running:
        while todo and len(running) < (parallel if good else 1) and spent + most(len(running) + 1) <= max_usd:
            slug, order = todo.pop(0)
            folder, pcb = where[slug]
            beside = (folder / pcb).parent  # (the board can be in a folder of its own)
            data = pack(folder, [f.relative_to(folder).as_posix() for f in beside.iterdir()
                                 if f.is_file() and f.stem == Path(pcb).stem or f.name in ("fp-lib-table", "sym-lib-table")])
            running[job.spawn(sources, data, pcb, slug, order, budget, LONGEST_S)] = slug, order
            note()
        if not running:
            print(f"Stopped: the next job could pass the limit of {max_usd:.2f} USD. Spent about {spent:.2f}. Not run: {len(todo)} jobs")
            return
        for call, (slug, order) in list(running.items()):
            try:
                r = call.get(timeout=2)
            except TimeoutError:
                continue
            except Exception as e:  # noqa: BLE001: one failed job must not end the others
                spent += most(1)
                if isinstance(e, (OSError, modal.exception.ConnectionError)):
                    print(f"No connection: {type(e).__name__}. Start the same command again: it collects the jobs that still run", flush=True)
                    return
                print(f"{slug} {order}: the job failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
                del running[call]
                note()
                failed += 1
                if not good or failed >= 3:
                    print(f"Stopped after {failed} failed job(s). Spent about {spent:.2f} USD. Running jobs end by themselves or with the app")
                    return
                continue
            del running[call]
            spent += (r["seconds"] + START_S) * USD_S
            good, failed = good or any(x["report"] for x in r["runs"]), 0
            for x in r["runs"]:
                row, o = x["row"], dst / slug
                o.mkdir(exist_ok=True)
                (o / f"{x['row']['arm']}-{order}.log").write_text(x["log"], encoding="utf-8")
                row["stages"] = stages(x["log"])
                if x.get("pcb"):
                    (o / f"{x['row']['arm']}-{order}.kicad_pcb").write_bytes(gzip.decompress(x["pcb"]))
                if x["report"]:
                    (o / f"{x['row']['arm']}-{order}.json").write_text(x["report"], encoding="utf-8")
                    row.update(row_of(json.loads(x["report"])))
                else:
                    row["error"] = "no report"
                with rows.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
                if not good:
                    todo.clear()
                print(time.strftime("%H:%M:%S"), slug, row["arm"], order, "open", row.get("open"), "errors", row.get("errors"), row["wall"],
                      row.get("error", ""), f"| about {spent:.2f} USD", flush=True)
            note()  # (after the rows: a stop before this line only collects the same result again)
    if not good:
        print("The first job gave no report: see its log. Nothing else started")
        return
    (dst / "DONE").write_text(f"{spent:.2f}\n")
