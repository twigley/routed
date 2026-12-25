"""The runs and the table of the grid trial (README.md in this folder).

    trial.py run OLD NEW CORPUS OUT --boards a,b [--orders 3]    one run at a time, starts again where it stopped
                                                             (OLD, NEW: the sources, with the compiled core in `site`)
    trial.py table ROWS...                                   the table and the decision"""
import argparse, json, os, runpy, statistics as st, subprocess, sys, time
from pathlib import Path


def child(src, order, board, out, budget):
    try:
        from copperway.router import route  # noqa: F401  (first: it loads torch in the right order)
    except ModuleNotFoundError:
        from pcbroute.router import route  # noqa: F401  (the name of the package before 2026-12-25)
    sys.argv = ["compare_versions.py", "--child", order, "0", board, out, "--budget", budget, "--plain"]
    runpy.run_path(str(Path(src) / "scripts/compare_versions.py"), run_name="__main__")


def run(a):
    man = {}
    for c in a.corpus.split(","):
        for e in json.loads((Path(c) / "manifest.json").read_text(encoding="utf-8")):
            man.setdefault(e["slug"], Path(c) / e["slug"] / e["local_pcb"])
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); rows = out / "rows.jsonl"
    done = {(r["board"], r["arm"], r["order"]) for r in map(json.loads, rows.read_text().splitlines()) if "error" not in r} if rows.exists() else set()
    for order in range(1, a.orders + 1):
        for slug in a.boards.split(","):
            for arm in ("old", "new") if order % 2 else ("new", "old"):  # the order swaps: heat hits both
                if (slug, arm, order) in done:
                    continue
                o = out / slug / f"{arm}-{order}"; o.parent.mkdir(parents=True, exist_ok=True); t = time.time()
                with o.with_suffix(".log").open("w") as f:
                    try:
                        code = subprocess.run([sys.executable, "-P", __file__, "child", getattr(a, arm), str(order), str(man[slug]), str(o), "300"],
                                              stdout=f, stderr=subprocess.STDOUT, timeout=1800,
                                              env={**os.environ, "PYTHONPATH": f"{getattr(a, arm)}/site:{getattr(a, arm)}"}).returncode
                    except subprocess.TimeoutExpired:
                        code = "timeout"
                row = dict(board=slug, arm=arm, order=order, code=code, wall=round(time.time() - t, 1))
                try:
                    p = json.loads((o / "report.json").read_text()); k = p.get("kicad_drc") or {}
                    row.update(pitch=p["pitch"], conn=p["connections"], router=p["unrouted"], errors=k.get("routing_errors"), by_type=k.get("routing_by_type"),
                               open=max(k["unconnected"], p["unrouted"]) if k.get("unconnected_capped") else k.get("unconnected"),
                               why=(p.get("open_reasons") or {}).get("by_category"), profile=p["profile"], search=p["seconds"], setup=p["setup_s"],
                               vias=p["vias"], length=p["quality"].get("length_mm"), device=p["device"],
                               pairs=[v["held"] for v in (p["quality"].get("pair_gap") or {}).values()])
                except (OSError, ValueError) as e:
                    row["error"] = type(e).__name__
                with rows.open("a") as f:
                    f.write(json.dumps(row) + "\n")
    (out / "DONE").write_text("0")


def table(files):
    d = {}
    for f in files:
        for r in map(json.loads, Path(f).read_text().splitlines()):
            d.setdefault(r["board"], {}).setdefault(r["arm"], {})[r["order"]] = r
    tot = {"old": 0.0, "new": 0.0}; err = {"old": 0.0, "new": 0.0}; rise = []; bad = []
    for b, arms in sorted(d.items()):
        q = sorted(set(arms.get("old", {})) & set(arms.get("new", {})))
        q = [k for k in q if all(arms[a][k].get("open") is not None for a in tot)]
        if not q:
            print(b, "no pair with a result"); continue
        v = {(a, x): [arms[a][k][x] for k in q] for a in tot for x in ("open", "errors")}
        for a in tot:
            tot[a] += st.mean(v[a, "open"]); err[a] += st.mean(v[a, "errors"])
        note = []
        if not any(v["old", "open"]) and sum(x > 0 for x in v["new", "open"]) >= 2: note.append("LOST")
        for x in ("open", "errors"):
            up = st.mean(v["new", x]) - st.mean(v["old", x])
            if up > max(0.5, max(v["old", x]) - min(v["old", x])): note.append("WORSE " + x)
            elif up > 0 and x == "open": rise.append(b)
        if note: bad.append((b, note))
        p = [arms[a][q[0]]["pitch"] for a in tot]
        print(f"{b:34} cell {p[0]}->{p[1]} open {v['old','open']}->{v['new','open']} errors {v['old','errors']}->{v['new','errors']}", *note)
    print(f"open in total {tot['old']:.1f} -> {tot['new']:.1f} ({100 * (tot['new'] / max(tot['old'], 1e-9) - 1):+.1f} %)", "rises within the limit:", rise, "fails:", bad)
    print(f"routing errors in total {err['old']:.1f} -> {err['new']:.1f}")
    share = {a: [st.mean(x for r in arms[a].values() for x in r.get("pairs") or []) for arms in d.values()
                 if all(any(r.get("pairs") for r in arms.get(k, {}).values()) for k in tot)] for a in tot}
    if share["old"]:
        print(f"pairs at their gap, mean of {len(share['old'])} boards: {st.mean(share['old']):.2f} -> {st.mean(share['new']):.2f}")


if __name__ == "__main__":
    if sys.argv[1] == "child":
        child(*sys.argv[2:])
    elif sys.argv[1] == "table":
        table(sys.argv[2:])
    else:
        ap = argparse.ArgumentParser(); ap.add_argument("mode"); [ap.add_argument(x) for x in ("old", "new", "corpus", "out")]
        ap.add_argument("--boards", required=True); ap.add_argument("--orders", type=int, default=3); run(ap.parse_args())
