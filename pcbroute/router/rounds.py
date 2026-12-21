"""Claude routing rounds for the GPU router: `pcbroute auto --agent`, `pcbroute revise` and `pcbroute plan`.

One round:
  1. Write the run folder: failures.json (one line for each open connection of the last result), board.json (layers,
     outline, nets and pads), guides.current.json and one PNG for each copper layer plus connectivity.png.
  2. Ask Claude (the pcbroute-plan skill, headless, read-only) for a guides patch. The patch schema is
     router/guides.SCHEMA, so it never holds a key that the GPU router refuses.
  3. Merge the patch into the guides. Remove the unlocked tracks and vias of the guided nets from the last result,
     and route that board again with the guides, keeping the other copper (--keep-tracks all).
  4. Keep the result if it is better: fewer open connections, then fewer routing DRC errors.

Nothing here needs the KiCad engine. Without the Claude CLI the rounds are skipped with a message. The evidence for
the rounds is weak (older router: 5 of 58 rounds helped, by 1 or 2 connections), so `auto` runs them only with
--agent.
"""
from __future__ import annotations

import json
import math
import shutil
import time
from pathlib import Path

from ..io import sexpr
from ..io.outputs import COMPANIONS, fresh_attempt
from . import board as bmod
from . import guides as guides_mod

PROMPT = ("Run directory: {run}\nFiles: {files}\nRead failures.json, board.json, guides.current.json and the renders, "
          "then return a guides patch that makes the open connections routable. Keep the patch small and specific.")
NO_CLAUDE = ("the Claude CLI (claude) was not found, so the Claude routing rounds are skipped. Install Claude Code, "
             "or route without --agent")


def available() -> bool:
    from ..agent import planner_agent
    return planner_agent.available()


# --- what Claude reads
def board_json(board: Path) -> dict:
    """Layer names, the board's box, and each net with up to 24 pads [x, y, layer, "REF.pad"] (layer "*" = all)."""
    b = bmod.load(Path(board))
    xs = [e[i] for e in b.edges for i in (0, 2)] or [p.x for p in b.pads]
    ys = [e[i] for e in b.edges for i in (1, 3)] or [p.y for p in b.pads]
    nets: dict[str, dict] = {}
    for p in b.pads:
        if not p.net:
            continue
        n = nets.setdefault(p.net, {"pads": []})
        if len(n["pads"]) < 24:
            lay = "*" if p.drill and len(p.layers) == len(b.copper) else (p.layers[0] if p.layers else "")
            n["pads"].append([round(p.x, 3), round(p.y, 3), lay, f"{p.ref}.{p.num}"])
    return {"copper_layers": list(b.copper), "bbox_mm": [round(min(xs), 3), round(min(ys), 3), round(max(xs), 3),
                                                          round(max(ys), 3)], "nets": nets}


def failures(report: dict, board: Path) -> list[dict]:
    """One packet for each open connection in a GPU router report (open_connections, from KiCad's DRC): the net, the
    two ends [x, y, layer], the straight length, a corridor (the ends' box + 1 mm) and up to 3 nets whose routed tracks
    are longest inside the corridor."""
    from ..verify.si_rules import board_copper
    rows = [r for r in report.get("open_connections") or [] if len(r.get("ends", [])) >= 2]
    if not rows:
        return []
    tracks, _, _ = board_copper(Path(board)) if Path(board).exists() else ([], [], 0)
    out = []
    for r in rows:
        a, c = r["ends"][:2]
        if None in (a.get("x"), a.get("y"), c.get("x"), c.get("y")):
            continue
        box = [min(a["x"], c["x"]) - 1, min(a["y"], c["y"]) - 1, max(a["x"], c["x"]) + 1, max(a["y"], c["y"]) + 1]
        inside: dict[str, float] = {}
        for t in tracks:
            if t.net_name and t.net_name != r["net"] and any(
                    box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in ((t.x1_mm, t.y1_mm), (t.x2_mm, t.y2_mm))):
                inside[t.net_name] = inside.get(t.net_name, 0.0) + math.dist((t.x1_mm, t.y1_mm), (t.x2_mm, t.y2_mm))
        end = lambda e: [round(e["x"], 3), round(e["y"], 3), e.get("layer") or ""]  # noqa: E731
        out.append({"net_name": r["net"], "from": end(a), "to": end(c),
                    "what": [e.get("description", "") for e in (a, c)],
                    "length_mm": round(math.dist((a["x"], a["y"]), (c["x"], c["y"])), 2),
                    "corridor": [round(v, 2) for v in box],
                    "blocking_nets": [n for n, _ in sorted(inside.items(), key=lambda kv: -kv[1])[:3]]})
    return out


def render(board: Path, out_dir: Path, fails: list[dict] | None = None) -> list[Path]:
    """One PNG for each copper layer (pads, tracks, vias) and connectivity.png (the open connections, dashed red,
    with their corridors in orange). Board millimetres, y grows downwards."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Polygon, Rectangle

    from ..verify.si_rules import board_copper, layer_id
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    b = bmod.load(Path(board))
    tracks, vias, _ = board_copper(Path(board))
    xs = [e[i] for e in b.edges for i in (0, 2)] or [p.x for p in b.pads] or [0.0, 1.0]
    ys = [e[i] for e in b.edges for i in (1, 3)] or [p.y for p in b.pads] or [0.0, 1.0]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    size = (10, 10 * max(0.3, (y1 - y0) / max(x1 - x0, 1e-6)))
    colours = {"F.Cu": "#c83737", "B.Cu": "#3768c8"}

    def base(ax):
        for e in b.edges:
            ax.plot([e[0], e[2]], [e[1], e[3]], color="#c8b400", lw=0.8)
        ax.set_xlim(x0 - 1, x1 + 1)
        ax.set_ylim(y1 + 1, y0 - 1)
        ax.set_aspect("equal")
        ax.grid(True, lw=0.2)

    def pad(ax, p, col, alpha):
        c, s = math.cos(math.radians(-p.angle)), math.sin(math.radians(-p.angle))
        pts = [(p.x + dx * c - dy * s, p.y + dx * s + dy * c)
               for dx, dy in ((-p.w / 2, -p.h / 2), (p.w / 2, -p.h / 2), (p.w / 2, p.h / 2), (-p.w / 2, p.h / 2))]
        ax.add_patch(Polygon(pts, closed=True, color=col, alpha=alpha, lw=0))

    paths = []
    for name in b.copper:
        fig, ax = plt.subplots(figsize=size)
        base(ax)
        col = colours.get(name, "#37a837")
        for p in b.pads:
            if name in p.layers:
                pad(ax, p, col, 0.5)
        lid = layer_id(name)
        for t in tracks:
            if t.layer == lid:
                ax.plot([t.x1_mm, t.x2_mm], [t.y1_mm, t.y2_mm], color=col, lw=max(0.5, t.width_mm * 4),
                        solid_capstyle="round")
        for v in vias:
            ax.add_patch(Circle((v.x_mm, v.y_mm), v.width_mm / 2, color="#555555"))
        ax.set_title(f"{Path(board).name} - {name} (mm)")
        path = out_dir / f"layer_{name.replace('.', '_')}.png"
        fig.savefig(path, dpi=110, bbox_inches="tight")
        plt.close(fig)
        paths.append(path)
    fig, ax = plt.subplots(figsize=size)
    base(ax)
    for p in b.pads:
        pad(ax, p, "#999999", 0.4)
    for t in tracks:
        ax.plot([t.x1_mm, t.x2_mm], [t.y1_mm, t.y2_mm], color="#bbbbbb", lw=0.6)
    for i, f in enumerate(fails or []):
        (fx, fy, _), (tx, ty, _) = f["from"], f["to"]
        ax.plot([fx, tx], [fy, ty], color="#e00000", lw=1.5, ls="--")
        cx0, cy0, cx1, cy1 = f["corridor"]
        ax.add_patch(Rectangle((cx0, cy0), cx1 - cx0, cy1 - cy0, fill=False, ec="#e08000", lw=0.8))
        ax.annotate(f"F{i}: {f['net_name']}", ((fx + tx) / 2, (fy + ty) / 2), color="#e00000", fontsize=7)
    ax.set_title(f"{Path(board).name} - open connections (dashed), corridors (orange)")
    path = out_dir / "connectivity.png"
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)
    return paths + [path]


# --- Claude
def ask(run_dir: Path, nets: list[str], model: str = "haiku", budget_usd: float = 0.25, timeout: float = 600,
        retries: int = 1) -> dict:
    """A guides patch from Claude for the run folder. Never raises: {"ok": False, "error": ...} on any problem.
    A patch must pass guides.problems and name only nets of the board."""
    from ..agent import planner_agent
    run_dir = Path(run_dir).resolve()
    if not planner_agent.available():
        return {"ok": False, "error": NO_CLAUDE, "cost_usd": 0.0}
    files = ", ".join(sorted(p.name for p in run_dir.iterdir() if p.suffix in (".json", ".png")))
    prompt = PROMPT.format(run=run_dir, files=files)
    cost, errors = 0.0, []
    for attempt in range(retries + 1):
        p = prompt if not errors else prompt + "\nYour previous patch was invalid:\n" + "\n".join(errors[:10])
        out = planner_agent.run_claude(p, guides_mod.SCHEMA, planner_agent._skill_text(), run_dir, model,
                                       max(0.01, budget_usd - cost), timeout)
        if "error" in out:
            return {"ok": False, "error": out["error"], "cost_usd": cost}
        cost += float(out.get("total_cost_usd") or 0.0)
        patch = out.get("structured_output")
        if out.get("is_error") or not isinstance(patch, dict):
            return {"ok": False, "error": out.get("subtype") or "no structured output", "cost_usd": cost}
        errors = guides_mod.problems(patch, "patch")
        errors += [f'patch: nets."{n}": no such net on the board' for n in (patch.get("nets") or {}) if n not in nets]
        if not errors:
            return {"ok": True, "patch": patch, "cost_usd": cost, "attempts": attempt + 1}
        if cost >= budget_usd:
            break
    return {"ok": False, "error": "invalid patch", "errors": errors, "cost_usd": cost}


# --- routing again
def strip_nets(src: Path, dst: Path, nets) -> int:
    """Copy the board (and its project files) without the unlocked tracks, arcs and vias of `nets`. Returns how many
    items it removed. Locked copper always stays."""
    nets = set(nets)
    text = Path(src).read_text(encoding="utf-8")
    root = sexpr.parse(text)
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    grouped = bmod.locked_group_members(root)
    out, last, n = [], 0, 0
    for head, a, c in sexpr.top_level_spans(text):
        if head not in ("segment", "arc", "via"):
            continue
        node = sexpr.parse(text[a:c])
        nn = node.child("net")
        net = "" if nn is None or len(nn) < 2 else sexpr.unquote(nn[2]) if len(nn) > 2 else codes.get(nn[1], sexpr.unquote(nn[1]))
        uid = node.child("uuid")
        if net in nets and not bmod.is_locked(node) and (uid is None or sexpr.unquote(uid[1]) not in grouped):
            out.append(text[last:a])
            last, n = c, n + 1
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("".join(out) + text[last:], encoding="utf-8")
    for ext in COMPANIONS:
        if Path(src).with_suffix(ext).exists():
            shutil.copy(Path(src).with_suffix(ext), dst.with_suffix(ext))
    return n


def rank(rep: dict) -> tuple:
    """Lower is better: a clean result, then fewer open connections, then fewer routing DRC errors."""
    return (not rep.get("clean_pass"), rep.get("unrouted") or 0, rep.get("drv") or 0)


def run_rounds(best: dict, work: Path, route, budget_s: float, rounds: int = 5, budget_usd: float = 1.0,
               model: str = "haiku", guides: dict | None = None, say=print) -> dict:
    """Claude rounds after a first GPU route. best: that route's result (cli._route_gpu's shape, with "output" and
    "report"). route(board, out_dir, seconds, guides_file) routes a board again and returns the same shape.
    Returns {"best": the best result, "rounds": [...], "cost_usd", "guides": the merged guides}."""
    t0, cost, log = time.monotonic(), 0.0, []
    g = guides or {"version": 1, "nets": {}}
    if not available():
        say(f"pcbroute: {NO_CLAUDE}.")
        return {"best": best, "rounds": [{"skipped": NO_CLAUDE}], "cost_usd": 0.0, "guides": g}
    for a in range(rounds):
        left = budget_s - (time.monotonic() - t0)
        if best.get("clean_pass") or left < 60 or cost >= budget_usd:
            break
        rd = fresh_attempt(Path(work) / f"agent{a}")
        board = Path(best["output"])
        fails = failures(best.get("report") or {}, board)
        if not fails:
            log.append({"round": a, "skipped": "no list of open connections (it comes from KiCad's DRC)"})
            break
        bj = board_json(board)
        (rd / "failures.json").write_text("[\n" + ",\n".join(json.dumps(f) for f in fails) + "\n]\n")
        (rd / "board.json").write_text(json.dumps(bj))
        (rd / "guides.current.json").write_text(json.dumps(g, indent=1))
        render(board, rd, fails)
        ans = ask(rd, list(bj["nets"]), model=model, budget_usd=budget_usd - cost)
        cost += ans.get("cost_usd", 0.0)
        entry = {"round": a, "ok": ans["ok"], "cost_usd": round(ans.get("cost_usd", 0.0), 5), "error": ans.get("error"),
                 "errors": ans.get("errors")}
        if ans["ok"]:
            patch = ans["patch"]
            (rd / "patch.json").write_text(json.dumps(patch, indent=1))
            g = guides_mod.merge(g, patch)
            gfile = rd / "guides.yaml"
            gfile.write_text(json.dumps(g, indent=1))  # (JSON is YAML)
            stripped = rd / "input" / board.name
            removed = strip_nets(board, stripped, set(patch.get("nets") or {}))
            seconds = max(60.0, (budget_s - (time.monotonic() - t0)) / max(1, rounds - a))
            rep = route(stripped, rd / "best", seconds, gfile)
            better = rank(rep) < rank(best)
            entry.update(removed_items=removed, unrouted=rep.get("unrouted"), drv=rep.get("drv"), better=better,
                         notes=patch.get("notes"))
            say(f"Claude round {a + 1}: {rep.get('unrouted')} open connection(s) (was {best.get('unrouted')})"
                + ("; kept" if better else "; not better, discarded"))
            if better:
                best = rep
        else:
            say(f"Claude round {a + 1}: no usable patch ({ans.get('error')})")
        log.append(entry)
        if not ans["ok"] and ans.get("error") == NO_CLAUDE:
            break
    return {"best": best, "rounds": log, "cost_usd": round(cost, 5), "guides": g}
