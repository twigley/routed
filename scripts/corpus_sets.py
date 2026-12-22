"""Coverage tables and the standard benchmark sets, from the corpus profiles.

    python scripts/corpus_sets.py --profile prof1.csv [prof2.csv ...] --manifest m1.json [m2.json ...] \
        --corpus-names corpus [corpus2] --mentions mentions.json --out docs/design/corpus_sets

Reads the profile CSV of scripts/corpus_profile.py (one per corpus), the mention list of scripts/corpus_mentions.py,
the old lists (old_development_43.txt, old_heldout_25.txt in the output folder) and draws the sets with a fixed seed.
The draw never looks at how a board routes. Writes corpus_table.csv, coverage.md, new_development.txt,
new_heldout.txt, daily_panel.txt and weekly_set.txt. With --check, a board of the second corpus that did not open in
kicad-cli is left out.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

SEED = 20261222
CONN_BANDS = [("<200", 0, 199), ("200-399", 200, 399), ("400-699", 400, 699), ("700-1000", 700, 1000), (">1000", 1001, 10**9)]
LAYER_BANDS = ["2", "4", "6+"]
AI_WORDS = re.compile(r"(\bllm|claude|copperbench|multi-agent|kicad-engine|auto-?generated|language model|ai[- ](?:assisted|generated|designed))", re.I)
AI_OWNERS = {"imike78"}  # the first corpus skipped this designer for AI-assisted work (README of the corpus)
MAX_KB = 40_000  # larger board files ran out of memory in earlier runs
FINE_MM = 0.4


def band(c: int) -> str:
    return next(n for n, lo, hi in CONN_BANDS if lo <= c <= hi)


def lband(n: int) -> str:
    return "2" if n <= 2 else "4" if n <= 4 else "6+"


def load(paths, names, manifests):
    rows = []
    for p, name, man in zip(paths, names, manifests):
        meta = {e["slug"]: e for e in json.loads(Path(man).read_text(encoding="utf-8"))}
        for r in csv.DictReader(open(p, newline="", encoding="utf-8")):
            e = meta.get(r["slug"], {})
            r["corpus"] = name
            r["description"] = e.get("description", "")
            r["size_kb"] = e.get("size_kb", 0)
            r["notes"] = e.get("notes", "")
            r["commit_sha"] = e.get("commit_sha", "")
            r["path_in_repo"] = e.get("path_in_repo", "")
            rows.append(r)
    return rows


def num(r, k, default=0.0):
    try:
        return float(r[k])
    except (KeyError, ValueError):
        return default


def derive(rows, mentions, dev43, held25):
    sigs = {}
    for r in rows:
        r["conn"] = int(num(r, "connections"))
        r["conn_band"] = band(r["conn"])
        r["layer_band"] = lband(int(num(r, "layers", 2)))
        balls, nets, pitch = num(r, "bga_balls"), num(r, "bga_nets"), num(r, "bga_pitch_mm", 9)
        r["is_bga"] = int(balls >= 48 and nets >= 40 and pitch <= 1.27)
        fine = r["fine_pitch_mm"]
        r["is_fine"] = int(fine != "" and float(fine) <= FINE_MM)
        r["dense"] = int(r["is_bga"] or r["is_fine"])
        r["ai_suspect"] = int(bool(AI_WORDS.search(f"{r['slug']} {r['description']} {r['notes']}")) or r["owner"] in AI_OWNERS)
        r["used_set"] = "dev43" if r["slug"] in dev43 else "held25" if r["slug"] in held25 else ""
        r["mentioned"] = ";".join(mentions.get(r["slug"], [])[:3]) if r["corpus"] == "corpus" else ""
        sigs[r["slug"]] = Counter({k: int(v) for k, v in (kv.rsplit(":", 1) for kv in r.pop("sig_parts", "").split("|") if ":" in kv)})
        r["sig_n"] = sum(sigs[r["slug"]].values())
    # exact duplicates: same board file hash
    by_hash = defaultdict(list)
    for r in rows:
        if r["pcb_sha256"]:
            by_hash[r["pcb_sha256"]].append(r)
    for r in rows:
        grp = by_hash[r["pcb_sha256"]] if r["pcb_sha256"] else [r]
        r["exact_dup_of"] = grp[0]["slug"] if grp[0] is not r else ""
    # near duplicates: part multiset Jaccard >= 0.8, same layer count, connections within 15 %
    parent = {r["slug"]: r["slug"] for r in rows}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    order = sorted(rows, key=lambda r: r["sig_n"])
    for i, a in enumerate(order):
        sa = sigs[a["slug"]]
        if a["sig_n"] < 8:
            continue
        for b in order[i + 1:]:
            if b["sig_n"] > a["sig_n"] * 1.4 + 3:
                break
            if a["layers"] != b["layers"] or abs(a["conn"] - b["conn"]) > 0.15 * max(a["conn"], b["conn"]) + 3:
                continue
            sb = sigs[b["slug"]]
            inter = sum((sa & sb).values())
            if inter / max(1, sum((sa | sb).values())) >= 0.8:
                parent[find(a["slug"])] = find(b["slug"])
    groups = defaultdict(list)
    for r in rows:
        groups[find(r["slug"])].append(r["slug"])
    for r in rows:
        g = groups[find(r["slug"])]
        r["near_group"] = find(r["slug"]) if len(g) > 1 else ""
    return rows


def eligible(r) -> bool:
    return (not r["error"] and r["has_pro"] == "1" and r["has_sch"] == "1" and not r["ai_suspect"] and not r["exact_dup_of"]
            and r["conn"] >= 20 and num(r, "tracks") >= 3 * num(r, "parts") and r["licence"] and num(r, "size_kb") <= MAX_KB)


def coverage_tables(rows, pool_name):
    """Markdown: connections by layers by dense, counts used/unused/independent, then function."""
    lines = []
    for dense, label in ((0, "plain"), (1, "BGA or fine pitch (finest <= 0.4 mm)")):
        lines += [f"\n#### {pool_name}: {label}\n", "Each cell shows boards, of which used (68 old set boards), then independent owners.\n",
                  "| connections | " + " | ".join(f"{l} layers" for l in LAYER_BANDS) + " |", "|---|---|---|---|"]
        for n, *_ in CONN_BANDS:
            cells = []
            for l in LAYER_BANDS:
                sel = [r for r in rows if r["conn_band"] == n and r["layer_band"] == l and r["dense"] == dense]
                used = sum(1 for r in sel if r["used_set"])
                cells.append(f"{len(sel)} ({used} used) / {len({r['owner'] for r in sel})} indep." if sel else "0")
            lines.append(f"| {n} | " + " | ".join(cells) + " |")
    return lines


# Wall time of one board in seconds with a 300 s search on the RTX 3070 laptop (BENCHMARK_2026-12-21.md, 43 boards,
# the NEW column), by connection band: mean and highest seen. The band 700-1000 has one board.
TIME = {"<200": (48, 262), "200-399": (105, 351), "400-699": (198, 542), "700-1000": (331, 331), ">1000": (526, 797)}


def set_summary(rows, slugs, title):
    by = {r["slug"]: r for r in rows}
    sel = [by[s] for s in slugs]
    mean = sum(TIME[r["conn_band"]][0] for r in sel)
    worst = sum(TIME[r["conn_band"]][1] for r in sel)
    lines = [f"\n#### {title}: {len(sel)} boards, {len({r['owner'] for r in sel})} owners, {len({r['repo'] for r in sel})} repositories\n",
             f"Time, one run each: about {mean / 3600:.1f} h expected, {worst / 3600:.1f} h if every board took the slowest time seen "
             f"in its band.\n", "| connections | " + " | ".join(f"{l} layers" for l in LAYER_BANDS) + " |", "|---|---|---|---|"]
    for n, *_ in CONN_BANDS:
        cells = []
        for l in LAYER_BANDS:
            c = [r for r in sel if r["conn_band"] == n and r["layer_band"] == l]
            cells.append(f"{len(c)} ({sum(r['dense'] for r in c)} dense)" if c else "0")
        lines.append(f"| {n} | " + " | ".join(cells) + " |")
    lines += ["", "| function | boards |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(Counter(r["category"] for r in sel).items())]
    return lines


def function_table(rows, title):
    lines = [f"\n#### {title}: by function\n", "| function | boards | used | unused | owners (independent) | eligible owners |", "|---|---|---|---|---|---|"]
    for cat in sorted({r["category"] for r in rows}):
        sel = [r for r in rows if r["category"] == cat]
        el = [r for r in sel if r["eligible"]]
        lines.append(f"| {cat} | {len(sel)} | {sum(1 for r in sel if r['used_set'])} | {sum(1 for r in sel if not r['used_set'])} | "
                     f"{len({r['owner'] for r in sel})} | {len({r['owner'] for r in el})} |")
    return lines


def thin_cells(rows, title, limit=5):
    """Cells with fewer than `limit` independent owners among the eligible boards, and whether the likely user is there."""
    out = [f"\n#### {title}: cells with fewer than {limit} independent eligible boards\n",
           "| connections | layers | third split | eligible boards | independent owners | likely user |", "|---|---|---|---|---|---|"]
    for n, *_ in CONN_BANDS:
        for l in LAYER_BANDS:
            for dense, lab in ((0, "plain"), (1, "BGA or fine")):
                sel = [r for r in rows if r["eligible"] and r["conn_band"] == n and r["layer_band"] == l and r["dense"] == dense]
                own = len({r["owner"] for r in sel})
                if own < limit:
                    out.append(f"| {n} | {l} | {lab} | {len(sel)} | {own} | {'yes' if l in ('2', '4') else 'no'} |")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", nargs="+", required=True)
    ap.add_argument("--manifest", nargs="+", required=True)
    ap.add_argument("--corpus-names", nargs="+", required=True)
    ap.add_argument("--mentions", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--check", help="kicad-cli check of corpus2_check.py: a board of a second corpus counts only when it opened")
    ap.add_argument("--target", type=int, default=135)
    ap.add_argument("--held", type=int, default=50)
    a = ap.parse_args(argv)
    out = Path(a.out)
    dev43 = set((out / "old_development_43.txt").read_text().split())
    held25 = set((out / "old_heldout_25.txt").read_text().split())
    mentions = json.loads(Path(a.mentions).read_text(encoding="utf-8"))
    rows = derive(load(a.profile, a.corpus_names, a.manifest), mentions, dev43, held25)
    if a.check:
        opened = {k for k, v in json.loads(Path(a.check).read_text(encoding="utf-8")).items() if v.get("opened")}
        for r in rows:
            if r["corpus"] != a.corpus_names[0] and r["slug"] not in opened:
                r["error"] = "not confirmed in kicad-cli"
    # a corpus2 board is never named in our work
    ok = [r for r in rows if eligible(r)]
    # --- draw -------------------------------------------------------------------------------------------------------
    rng = random.Random(SEED)
    clean = lambda r: not mentions.get(r["slug"]) and not r["used_set"]  # noqa: E731
    cells = defaultdict(list)
    for r in sorted(ok, key=lambda r: r["slug"]):
        cells[(r["conn_band"], r["layer_band"], r["dense"])].append(r)
    for v in cells.values():
        rng.shuffle(v)
    keys = sorted(cells, key=lambda k: (k[0], k[1], k[2]))
    picked, part_of = [], {}
    owner_part, repo_n, dead_groups = {}, Counter(), set()
    held_n = 0

    def can(r, part):
        if r["slug"] in part_of or repo_n[r["repo"]] >= 2:
            return False
        if r["near_group"] and r["near_group"] in dead_groups:
            return False
        if owner_part.get(r["owner"], part) != part:
            return False
        return part == "dev" or clean(r)

    likely = lambda k: k[1] in ("2", "4") and k[0] in ("<200", "200-399", "400-699", "700-1000")  # noqa: E731
    progress = True
    while len(picked) < a.target and progress:
        progress = False
        order = keys[:]
        rng.shuffle(order)
        for k in [x for x in order for _ in range(2 if likely(x) else 1)]:
            if len(picked) >= a.target:
                break
            want = "held" if held_n < a.held * (len(picked) + 1) / a.target else "dev"
            for part in ((want, "dev") if want == "held" else ("dev", "held")):
                r = next((x for x in cells[k] if can(x, part)), None)
                if r:
                    part_of[r["slug"]] = part
                    owner_part[r["owner"]] = part
                    repo_n[r["repo"]] += 1
                    if r["near_group"]:
                        dead_groups.add(r["near_group"])
                    picked.append(r)
                    held_n += part == "held"
                    cells[k].remove(r)
                    progress = True
                    break
    dev = sorted(r["slug"] for r in picked if part_of[r["slug"]] == "dev")
    held = sorted(r["slug"] for r in picked if part_of[r["slug"]] == "held")
    (out / "new_development.txt").write_text("\n".join(dev) + "\n", encoding="utf-8")
    (out / "new_heldout.txt").write_text("\n".join(held) + "\n", encoding="utf-8")
    # --- daily panel: 20 boards of the development part, one for each cell as far as it goes, the cells of the likely
    # user first, and 1.6 times the mean time of each band (TIME) adding to at most 2 hours; no board above 1000 connections ---------------------------------------
    rng2 = random.Random(SEED + 1)
    pool = [r for r in picked if part_of[r["slug"]] == "dev"]
    rng2.shuffle(pool)
    pool.sort(key=lambda r: (not likely((r["conn_band"], r["layer_band"], r["dense"])), r["conn_band"] == ">1000"))
    daily, worst, seen = [], 0, set()
    for second_pass in (False, True):
        for r in pool:
            k = (r["conn_band"], r["layer_band"])
            if len(daily) >= 20 or r["slug"] in daily or (k in seen and not second_pass):
                continue
            if r["conn_band"] == ">1000" or worst + 1.6 * TIME[r["conn_band"]][0] > 7200:
                continue
            seen.add(k)
            daily.append(r["slug"])
            worst += 1.6 * TIME[r["conn_band"]][0]
    (out / "daily_panel.txt").write_text("\n".join(sorted(daily)) + "\n", encoding="utf-8")
    (out / "weekly_set.txt").write_text("\n".join(sorted(dev + held)) + "\n", encoding="utf-8")
    # --- tables -----------------------------------------------------------------------------------------------------
    for r in rows:
        r["new_set"] = part_of.get(r["slug"], "")
        r["eligible"] = int(eligible(r))
    cols = ["slug", "corpus", "repo", "owner", "category", "licence", "kicad_version", "file_version", "layers", "width_mm",
            "height_mm", "parts", "back_parts", "both_sides", "pads", "nets", "connections", "plane_nets", "outer_pours",
            "zones", "tracks", "vias", "fine_pitch_mm", "bga_balls", "bga_nets", "bga_pitch_mm", "grid_parts", "diff_pairs",
            "cutouts", "has_sch", "has_pro", "has_dru", "licence_files", "pcb_sha256", "exact_dup_of", "near_group",
            "conn_band", "layer_band", "is_bga", "is_fine", "ai_suspect", "commit_sha", "path_in_repo", "used_set", "mentioned", "eligible", "new_set", "error"]
    with (out / "corpus_table.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["corpus"], r["slug"])))
    md = []
    for name in a.corpus_names:
        pool = [r for r in rows if r["corpus"] == name]
        md += coverage_tables(pool, name)
    md += coverage_tables(rows, "all corpora")
    for name, pool in [(n, [r for r in rows if r["corpus"] == n]) for n in a.corpus_names] + [("all corpora", rows)]:
        md += function_table(pool, name)
        md += thin_cells(pool, name)
    for title, names in (("New development part", dev), ("New held-out part", held), ("Daily panel", daily)):
        md += set_summary(rows, names, title)
    (out / "coverage.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(len(rows), "boards;", len(ok), "eligible;", len(dev), "development,", len(held), "held-out,", len(daily), "daily")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
