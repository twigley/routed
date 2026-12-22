"""The table and the decision of the escape experiment: python summary.py VARIANTS RUNS [--jobs 4] [--markdown]

The first call scores each routed board (score.py) and writes RUNS/<name>.score.json. The rule is in README.md."""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).parent))

MIN_OPEN = 5      # a board counts for a variant only if A leaves this many comparable connections open
CUT = 0.5         # the share of them that the variant must close
SHARE = 2 / 3     # on this share of the boards that count
CLEAR = 0.7       # "clearly better": at most this share of the open connections of the other variant
C_LEAST = 0.7     # C is a control only with at least this share of the copper length of B
D_MOST = 0.4      # D stands for "vias only" with at most this share of the copper length of B
CLOSE = 1.3       # "as good as": at most this many times the open connections of the other variant


def score(job) -> str:
    folder, board, out = job
    from score import Ruler
    try:
        res = Ruler(folder).score(board)
    except Exception as e:  # noqa: BLE001: one bad board must not stop the table
        return f"{out.name}: {type(e).__name__}: {e}"
    out.write_text(json.dumps(res))
    return ""


def fair(folder: Path) -> set:
    """Which controls of a board are usable: "C" and "D", by the length of their copper against that of B."""
    v = json.loads((folder / "variants.json").read_text())["variants"]
    b = v["B"]["length_mm"]
    return {x for x, ok in (("C", v["C"]["length_mm"] >= C_LEAST * b), ("D", v["D"]["length_mm"] <= D_MOST * b)) if ok}


def verdict(rows: dict, usable: dict) -> list[str]:
    """rows: board -> variant -> {(view, ruler): median open}. usable: board -> fair(). The decision, for each view."""
    out = []
    for view in ("kicad", "router"):
        cut, better, near = defaultdict(list), [], []
        for board, v in rows.items():
            if set(v) < set("ABCD"):
                continue
            for x in {"B"} | usable[board]:
                base = v["A"][(view, x)]
                if base >= MIN_OPEN:
                    cut[x].append(1 - v[x][(view, x)] / base)
            if v["A"][(view, "all")] >= MIN_OPEN:
                b, c, d = (v[x][(view, "all")] for x in "BCD")
                if "C" in usable[board]:
                    better.append(b <= CLEAR * c and b < c)
                if "D" in usable[board]:
                    near.append(d <= CLOSE * b + 1)
        ok = {x: sum(q >= CUT for q in cut[x]) >= SHARE * len(cut[x]) and len(cut[x]) >= 3 for x in "BCD"}
        most = lambda q: len(q) >= 3 and sum(q) >= SHARE * len(q)  # noqa: E731
        half = sum(q >= CUT for q in cut["B"]) * 2 < len(cut["B"])
        worse = len(better) >= 3 and sum(better) * 2 < len(better)
        say = ("too few boards: run the full form" if min(len(cut["B"]), len(better)) < 3 else
               "fix the via and layer choice only" if ok["B"] and ok["D"] and most(better) and most(near) else
               "build an escape stage" if ok["B"] and most(better) and not ok["D"] and len(cut["D"]) >= 3 else
               "do not build it" if half or worse else "not decided: run the full form")
        out.append(f"{view} count: {say}. Boards where the variant closes half: " + ", ".join(
            f"{x} {sum(q >= CUT for q in cut[x])} of {len(cut[x])}" for x in "BCD")
            + f". B clearly better than C: {sum(better)} of {len(better)}. D as good as B: {sum(near)} of {len(near)}.")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("variants", type=Path)
    ap.add_argument("runs", type=Path)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    checks = json.loads((Path(__file__).parent / "boards.json").read_text())["connects"]
    runs = [json.loads(p.read_text()) for p in sorted(a.runs.glob("*.json")) if not p.name.endswith(".score.json")]
    todo = []
    for r in runs:
        name, folder = f"{r['board']}.{r['variant']}.{r['seed']}", a.variants / r["board"]
        out = a.runs / f"{name}.score.json"
        board = a.runs / name / (json.loads((folder / "variants.json").read_text())["board"] + ".kicad_pcb")
        if not out.exists() and board.exists():
            todo.append((folder, board, out))
    with ProcessPoolExecutor(a.jobs) as pool:
        for said in pool.map(score, todo):
            if said:
                print("warning:", said, file=sys.stderr)
    got = defaultdict(lambda: defaultdict(list))
    for r in runs:
        f = a.runs / f"{r['board']}.{r['variant']}.{r['seed']}.score.json"
        if f.exists():
            got[r["board"]][r["variant"]].append((r, s := json.loads(f.read_text())))
            k = r.get("kicad")
            if k is not None and k < 499 and abs(k - s["kicad"]["raw"]) > max(5, 0.1 * k):
                print(f"warning: {f.name}: the ruler finds {s['kicad']['raw']} open connections and KiCad {k}", file=sys.stderr)
    mid = lambda xs: median(xs) if xs else None  # noqa: E731
    rows, checked = {}, {}
    print("| Board | Variant | Runs | Open (router / KiCad) | Comparable open, own ruler: this / A (KiCad) | (router) | "
          "Common ruler, KiCad: hard + rest | Common ruler, router: hard + rest | Rounds | Routing errors |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for board, vs in got.items():
        med = {}
        for v, rs in vs.items():
            med[v] = {(view, g): mid([s[view][g]["open"] for _, s in rs]) for view in ("kicad", "router") for g in ("B", "C", "D", "all")}
        (checked if board in checks else rows)[board] = med
        for v in "ABCD":
            if v not in vs:
                continue
            rs = vs[v]
            own = [f"{med[v][(w, v)]:g} / {med['A'][(w, v)]:g}" if v != "A" and "A" in med else "-" for w in ("kicad", "router")]
            common = ["{:g} + {:g}".format(*(mid([s[w]["all"][k] for _, s in rs]) for k in ("hard", "rest"))) for w in ("kicad", "router")]
            show = lambda k: ", ".join(str(r.get(k)) for r, _ in rs)  # noqa: E731, B023
            print(f"| `{board}`{' (check)' if board in checks else ''} | {v} | {len(rs)} | {show('unrouted')} / {show('kicad')} | "
                  f"{own[0]} | {own[1]} | {common[0]} | {common[1]} | {show('rounds')} | {show('routing_errors')} |")
    print()
    for board, med in checked.items():
        bad = [v for v in med if med[v][("kicad", "all")] > med.get("A", med[v])[("kicad", "all")] + 1]
        print(f"check board {board}: " + (f"variant {', '.join(bad)} is worse than A: look at its kept copper first" if bad else "all variants as good as A"))
    usable = {b: fair(a.variants / b) for b in rows}
    for x in "CD":
        if out := [b for b in rows if x not in usable[b]]:
            print(f"{x} is not a fair control and does not count on: {', '.join(out)}")
    print("\n".join(verdict(rows, usable)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
