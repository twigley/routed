"""Collect public KiCad boards for the second corpus (corpus2), in the way of the first one (.work/corpus/README.md).

    python3 scripts/corpus2_collect.py search  OUT/candidates.json [--known corpus/manifest.json]
    python3 scripts/corpus2_collect.py trees   OUT/candidates.json OUT/trees.json [--limit N]
    python3 scripts/corpus2_collect.py fetch   OUT/trees.json OUT/DIR --repo owner/name --pcb path/in/repo.kicad_pcb

Rules, the same as for the first corpus:
  - public repository, a clear open licence file (no non-commercial or no-derivatives terms), the commit pinned
  - the licence files from the repository root down to the project folder are kept
  - files are untrusted data: they are downloaded and parsed, never run; each board has its own folder
  - no project or personal details go into a request: only the repository names of other people's public projects
    and generic search terms
  - fetched files only: .kicad_pro, every .kicad_sch of the hierarchy, .kicad_pcb, lib tables, .kicad_dru, licence files
Uses the `gh` CLI for the GitHub API (search, trees, commits) and `curl` for raw files at the pinned commit.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
import time
from urllib.parse import quote
from collections import Counter
from pathlib import Path

TOPICS = ["kicad", "pcb", "kicad-pcb", "open-hardware", "kicad8", "kicad7", "kicad9", "pcb-design", "oshw", "kicad6"]
LICENSES = ["mit", "apache-2.0", "gpl-3.0", "gpl-2.0", "agpl-3.0", "lgpl-3.0", "bsd-3-clause", "bsd-2-clause",
            "cc-by-4.0", "cc-by-sa-4.0", "cc0-1.0", "unlicense", "mpl-2.0", "isc", "other"]
AI_WORDS = re.compile(r"\b(ai[- ]generated|generated (?:by|with|using) (?:ai|claude|chatgpt|gpt|an llm|llm)|claude code|"
                      r"copilot|chatgpt|llm|mcp server|vibe[- ]cod)", re.I)
BAD_LICENCE = re.compile(r"non[- ]?commercial|\bNC\b|no[- ]?deriv|\bND\b", re.I)
GOOD_SPDX = {"MIT", "Apache-2.0", "GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-3.0", "LGPL-2.1", "BSD-2-Clause", "BSD-3-Clause",
             "CC-BY-4.0", "CC-BY-SA-4.0", "CC0-1.0", "Unlicense", "MPL-2.0", "ISC", "0BSD", "BSD-1-Clause", "CC-BY-3.0"}


def gh(path: str, *extra: str, retries: int = 3):
    for k in range(retries):
        r = subprocess.run(["gh", "api", path, *extra], capture_output=True, text=True, errors="replace")
        if r.returncode == 0:
            return json.loads(r.stdout) if r.stdout.strip() else None
        if "rate limit" in r.stderr.lower() or "secondary" in r.stderr.lower():
            time.sleep(30 * (k + 1))
            continue
        if "404" in r.stderr or "409" in r.stderr or "451" in r.stderr:
            return None
        time.sleep(2)
    return None


def raw(owner_repo: str, sha: str, path: str, dest: Path, max_bytes: int = 150_000_000) -> bool:
    url = f"https://raw.githubusercontent.com/{owner_repo}/{sha}/" + quote(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["curl", "-sSL", "--fail", "--max-time", "300", "--max-filesize", str(max_bytes), "-o", str(dest), url],
                       capture_output=True, text=True)
    if r.returncode != 0:
        dest.unlink(missing_ok=True)
        return False
    return True


def cmd_search(a) -> int:
    known = set()
    if a.known:
        for e in json.loads(Path(a.known).read_text()):
            known.add("/".join(e["source_repo"].rstrip("/").split("/")[-2:]).lower())
    out = json.loads(Path(a.out).read_text()) if Path(a.out).exists() else {}
    done = set(out.get("_done", []))
    cands = out.get("repos", {})
    combos = [(f"topic:{t}", lic) for t in TOPICS for lic in LICENSES] if not a.terms else \
        [(f"{t.replace(' ', '+')}+kicad+in:name,description,readme", lic) for t in a.terms for lic in (a.licences or LICENSES)]
    for topic, lic in combos:
        if True:
            key = f"{topic}|{lic}"
            if key in done:
                continue
            for page in range(1, 4 if a.terms else 11):
                res = gh(f"search/repositories?q={topic}+license:{lic}+fork:false&per_page=100&page={page}&sort=updated")
                time.sleep(2.2)
                if not res or not res.get("items"):
                    break
                for it in res["items"]:
                    n = it["full_name"].lower()
                    if n in known or it.get("fork") or it.get("size", 0) < 60:
                        continue
                    text = f"{it.get('description') or ''} {' '.join(it.get('topics') or [])}"
                    if AI_WORDS.search(text):
                        continue
                    cands[it["full_name"]] = {"license": (it.get("license") or {}).get("spdx_id"), "size_kb": it["size"],
                                              "pushed": it["pushed_at"][:10], "stars": it["stargazers_count"],
                                              "branch": it["default_branch"], "desc": (it.get("description") or "")[:160],
                                              "topics": it.get("topics") or []}
                if len(res["items"]) < 100:
                    break
            done.add(key)
            Path(a.out).write_text(json.dumps({"_done": sorted(done), "repos": cands}))
            print(key, len(cands), flush=True)
    return 0


def cmd_trees(a) -> int:
    cands = json.loads(Path(a.cands).read_text())["repos"]
    out = json.loads(Path(a.out).read_text()) if Path(a.out).exists() else {}
    todo = [n for n in sorted(cands, key=lambda n: -cands[n]["size_kb"]) if n not in out][: a.limit]
    for i, n in enumerate(todo):
        t = gh(f"repos/{n}/git/trees/{cands[n]['branch']}?recursive=1")
        if not t:
            out[n] = {"pcbs": [], "error": "no tree"}
            continue
        files = {e["path"]: e.get("size", 0) for e in t.get("tree", []) if e["type"] == "blob"}
        pcbs = []
        for p, s in files.items():
            if p.endswith(".kicad_pcb") and "/backup" not in p.lower() and "/.history/" not in p and "-backups/" not in p:
                d = p.rsplit("/", 1)[0] + "/" if "/" in p else ""
                stem = p[: -len(".kicad_pcb")]
                pcbs.append({"path": p, "size": s, "sch": f"{stem}.kicad_sch" in files, "pro": f"{stem}.kicad_pro" in files})
        out[n] = {"pcbs": pcbs, "truncated": t.get("truncated", False),
                  "licence_files": [p for p in files if re.match(r"(?i)(licen[sc]e|copying|unlicense)[^/]*$", p.rsplit("/", 1)[-1])],
                  "legacy": any(p.endswith((".sch", ".brd")) for p in files)}
        if i % 25 == 0:
            Path(a.out).write_text(json.dumps(out))
            print(i, len(todo), flush=True)
        time.sleep(0.3)
    Path(a.out).write_text(json.dumps(out))
    return 0


def sheet_files(sch_text: str) -> list[str]:
    return re.findall(r'\(property "Sheetfile" "([^"]+)"', sch_text) + re.findall(r'\(property "Sheet file" "([^"]+)"', sch_text)


def licence_name(text: str, spdx: str | None) -> str:
    if spdx and spdx not in ("NOASSERTION", "other"):
        return spdx
    t = text[:4000]
    m = re.search(r"CERN Open Hardware Licen[cs]e Version 2 *[- ]*(Strongly|Weakly|Permissive)", t, re.I)
    if m:
        return {"s": "CERN-OHL-S-2.0", "w": "CERN-OHL-W-2.0", "p": "CERN-OHL-P-2.0"}[m.group(1)[0].lower()]
    if re.search(r"TAPR Open Hardware", t, re.I):
        return "TAPR-OHL-1.0"
    return ""


def cmd_fetch(a) -> int:
    trees = json.loads(Path(a.trees).read_text())
    n = a.repo
    info = trees[n]
    cands = json.loads(Path(a.cands).read_text())["repos"][n]
    commit = gh(f"repos/{n}/commits/{cands['branch']}")
    sha = commit["sha"] if commit else None
    if not sha:
        print("no commit", file=sys.stderr)
        return 1
    slug = a.slug or (n.replace("/", "-").lower() + "-" + Path(a.pcb).stem.lower().replace("_", "-"))[:80]
    slug = re.sub(r"[^a-z0-9.-]+", "-", slug)
    dest = Path(a.dest) / slug
    if dest.exists():
        print("exists", slug)
        return 1
    pdir = a.pcb.rsplit("/", 1)[0] if "/" in a.pcb else ""
    files_all = [p["path"] for p in info["pcbs"]]  # only used for context
    got = []
    # the project root: the pcb's folder (files keep their repo-relative layout below it)
    root = pdir
    def keep(path: str) -> bool:
        rel = path[len(root) + 1:] if root and path.startswith(root + "/") else path
        ok = raw(n, sha, path, dest / rel)
        if ok:
            got.append({"repo_path": path, "local": rel, "bytes": (dest / rel).stat().st_size})
        return ok
    if not keep(a.pcb):
        print("pcb fetch failed", file=sys.stderr)
        return 1
    stem = a.pcb[: -len(".kicad_pcb")]
    keep(stem + ".kicad_pro")
    keep(stem + ".kicad_dru")
    for t in ("fp-lib-table", "sym-lib-table"):
        keep((root + "/" if root else "") + t)
    sheets, seen = [], set()
    queue = [stem + ".kicad_sch"]
    while queue:
        p = queue.pop()
        if p in seen:
            continue
        seen.add(p)
        if keep(p):
            sheets.append(p)
            txt = (dest / (p[len(root) + 1:] if root else p)).read_text(errors="replace")
            for s in sheet_files(txt):
                queue.append((p.rsplit("/", 1)[0] + "/" if "/" in p else "") + s)
    # licence files, repository root down to the project folder
    parts = pdir.split("/") if pdir else []
    dirs = ["/".join(parts[:i]) for i in range(len(parts) + 1)]
    lic = []
    for lf in info.get("licence_files", []):
        d = lf.rsplit("/", 1)[0] if "/" in lf else ""
        if d in dirs:
            name = lf.rsplit("/", 1)[-1]
            ok = raw(n, sha, lf, dest / "_licence" / (d.replace("/", "_") + "_" + name))
            if ok:
                lic.append(lf)
    ltext = "".join((p.read_text(errors="replace")[:4000] for p in sorted((dest / "_licence").glob("*"))[:1]))
    guess = licence_name(ltext, cands.get("license"))
    (dest / "SOURCE.json").write_text(json.dumps({
        "repo": n, "url": f"https://github.com/{n}", "sha": sha, "pcb": a.pcb, "project_dir": pdir, "local_root": root,
        "pcb_local": a.pcb[len(root) + 1:] if root else a.pcb, "sheet_files": sheets, "licence_files": lic,
        "licence_guess": guess, "github_licence": cands.get("license"), "description": cands.get("desc"),
        "topics": cands.get("topics"), "files": got, "collected": time.strftime("%Y-%m-%d")}, indent=1))
    print(slug, guess, len(got), "files")
    return 0


CATEGORY = [("keyboard", r"keyboard|keypad|macropad|qmk|zmk|keycap"), ("fpga", r"fpga|zynq|cyclone|artix|ice40|ecp5|spartan|xilinx"),
            ("motor-driver", r"motor|\besc\b|bldc|stepper|servo|h-bridge|gate ?driver"),
            ("power", r"power supply|psu|buck|boost|charger|bms|battery|converter|regulator|inverter|\bpower\b"),
            ("rf-wireless", r"\brf\b|radio|lora|sdr|antenna|bluetooth|\bble\b|wifi|gps|gnss|zigbee|meshtastic|amplifier.*ghz"),
            ("audio-analog", r"audio|synth|eurorack|guitar|preamp|\bdac\b|\badc\b|amp\b|oscillator|analog|filter|pedal"),
            ("usb", r"\busb\b"), ("sbc-carrier", r"carrier|\bsom\b|raspberry pi|\bcm4\b|\bcm5\b|jetson|hat\b|backplane"),
            ("robotics-drone", r"drone|flight controller|quadcopter|robot|rover|\buav\b"),
            ("test-debug", r"jtag|swd|programmer|debugger|logic analy|tester|probe|oscilloscope|scope\b"),
            ("high-speed", r"pcie|ddr|hdmi|ethernet|sfp|gigabit|high[- ]speed|usb3|lvds"),
            ("sensor", r"sensor|imu|camera|thermo|temperature|spectro|lidar|accelerometer|gyro"),
            ("mcu-devboard", r"esp32|stm32|rp2040|arduino|\bavr\b|atmega|attiny|devboard|dev board|breakout|pico|microcontroller|nrf5|samd")]


def guess_category(text: str) -> str:
    t = text.lower()
    return next((c for c, rx in CATEGORY if re.search(rx, t)), "other")


def cmd_batch(a) -> int:
    """Fetch candidate boards one at a time, profile each, keep those that fill a thin cell, delete the rest."""
    import csv
    import random
    import shutil
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import corpus_profile
    import corpus_sets
    cands = json.loads(Path(a.cands).read_text())["repos"]
    trees = json.loads(Path(a.trees).read_text())
    dest = Path(a.dest)
    dest.mkdir(parents=True, exist_ok=True)
    base = list(csv.DictReader(open(a.base)))
    for r in base:
        r["conn"] = int(float(r["connections"] or 0))
        r["conn_band"] = corpus_sets.band(r["conn"])
        r["layer_band"] = corpus_sets.lband(int(float(r["layers"] or 2)))
        balls, nets, pitch = (float(r[k] or d) for k, d in (("bga_balls", 0), ("bga_nets", 0), ("bga_pitch_mm", 9)))
        r["dense"] = int((balls >= 48 and nets >= 40 and pitch <= 1.27) or (r["fine_pitch_mm"] != "" and float(r["fine_pitch_mm"]) <= 0.4))
    mpath = dest / "manifest.json"
    manifest = json.loads(mpath.read_text()) if mpath.exists() else []
    kept_rows = []
    owners_base = {r["owner"] for r in base}
    tried = {e["source_repo"] + "|" + e["path_in_repo"] for e in manifest}
    log = dest / "batch_log.jsonl"
    tried_slugs = {json.loads(x)["slug"] for x in log.read_text().splitlines()} if log.exists() else set()

    def cell_owners(k):
        rows = [r for r in base + kept_rows if (r["conn_band"], r["layer_band"], r["dense"]) == k]
        return {r["owner"] for r in rows}

    def need(k):
        return len(cell_owners(k)) < a.want and k[1] in ("2", "4") or len(cell_owners(k)) < 3

    todo = []
    for n, t in trees.items():
        if n not in cands or n.split("/")[0].lower() in owners_base or t.get("truncated") or t.get("error"):
            continue
        for p in t["pcbs"]:
            if p["sch"] and p["pro"] and a.min_kb * 1024 <= p["size"] <= a.max_kb * 1024 and t.get("licence_files"):
                todo.append((n, p))
    random.Random(7).shuffle(todo)
    seen_owner, tries = Counter(), Counter()
    for n, p in todo:
        if len(manifest) >= a.limit or time.time() > a.deadline:
            break
        owner = n.split("/")[0].lower()
        if f"https://github.com/{n}|{p['path']}" in tried or seen_owner[owner] >= 1 or tries[owner] >= 3:
            continue
        tries[owner] += 1
        c = cands[n]
        if c["license"] in (None, "NOASSERTION") and False:
            continue
        if c["license"] not in (None, "NOASSERTION", "other") and c["license"] not in GOOD_SPDX:
            continue
        rd = subprocess.run(["curl", "-sL", "--max-time", "30", "--max-filesize", "20000",
                             f"https://raw.githubusercontent.com/{n}/{c['branch']}/README.md"], capture_output=True, text=True,
                            errors="replace").stdout[:6000]
        if AI_WORDS.search(rd) or re.search(r"(?i)\b(assisted by|written by|made with|built with) (ai|claude|gpt)", rd):
            continue
        slug0 = re.sub(r"[^a-z0-9.-]+", "-", (n.replace("/", "-").lower() + "-" + Path(p["path"]).stem.lower())[:80])
        if slug0 in tried_slugs:
            continue
        ns = argparse.Namespace(cands=a.cands, trees=a.trees, dest=str(dest), repo=n, pcb=p["path"], slug=slug0)
        rc = cmd_fetch(ns)
        if rc != 0:
            continue
        src = json.loads((dest / slug0 / "SOURCE.json").read_text())
        lic = src["licence_guess"] or ""
        reason = ""
        if not lic or lic not in GOOD_SPDX and not lic.startswith(("CERN-OHL", "TAPR")):
            reason = f"licence {lic!r}"
        entry = {"slug": slug0, "name": slug0, "source_repo": src["url"], "path_in_repo": p["path"], "local_pcb": src["pcb_local"],
                 "commit_sha": src["sha"], "licence": lic, "licence_files": [Path(x).name for x in src["licence_files"]],
                 "category": guess_category(f"{c['desc']} {' '.join(c['topics'])} {p['path']}"), "description": c["desc"],
                 "notes": "corpus2, " + time.strftime("%Y-%m-%d")}
        row = {}
        if not reason:
            row = corpus_profile.profile((str(dest), entry))
            fv = int(row["file_version"] or 0)
            row["conn"] = int(row["connections"] or 0)
            row["conn_band"] = corpus_sets.band(row["conn"])
            row["layer_band"] = corpus_sets.lband(int(row["layers"] or 2))
            balls, nets, pitch = (float(row[k] or d) for k, d in (("bga_balls", 0), ("bga_nets", 0), ("bga_pitch_mm", 9)))
            row["dense"] = int((balls >= 48 and nets >= 40 and pitch <= 1.27) or (row["fine_pitch_mm"] != "" and float(row["fine_pitch_mm"]) <= 0.4))
            if row["error"]:
                reason = row["error"]
            elif fv < 20211014:
                reason = "old file format"
            elif not row["has_sch"] or not row["has_pro"]:
                reason = "no schematic or project"
            elif int(row["tracks"] or 0) < 3 * int(row["parts"] or 1):
                reason = "not routed"
            elif row["conn"] < 20:
                reason = "tiny"
            elif not need((row["conn_band"], row["layer_band"], row["dense"])):
                reason = "cell full"
        with log.open("a") as f:
            f.write(json.dumps({"slug": slug0, "keep": not reason, "reason": reason, "conn": row.get("conn"), "layers": row.get("layers")}) + "\n")
        if reason:
            shutil.rmtree(dest / slug0, ignore_errors=True)
            continue
        seen_owner[owner] += 1
        manifest.append(entry)
        kept_rows.append(row)
        mpath.write_text(json.dumps(manifest, indent=1))
        print("keep", slug0, row["conn"], row["layers"], row["dense"], flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("out")
    s.add_argument("--known")
    s.add_argument("--licences", nargs="*", default=[])
    s.add_argument("--terms", nargs="*", default=[], help="free-text terms instead of topics, to find boards of a kind")
    t = sub.add_parser("trees")
    t.add_argument("cands")
    t.add_argument("out")
    t.add_argument("--limit", type=int, default=100000)
    f = sub.add_parser("fetch")
    f.add_argument("cands")
    f.add_argument("trees")
    f.add_argument("dest")
    f.add_argument("--repo", required=True)
    f.add_argument("--pcb", required=True)
    f.add_argument("--slug")
    b = sub.add_parser("batch")
    b.add_argument("cands")
    b.add_argument("trees")
    b.add_argument("dest")
    b.add_argument("--base", required=True, help="profile CSV of the first corpus")
    b.add_argument("--limit", type=int, default=100)
    b.add_argument("--want", type=int, default=6, help="stop filling a cell at this many independent owners")
    b.add_argument("--min-kb", type=int, default=800)
    b.add_argument("--max-kb", type=int, default=30000)
    b.add_argument("--deadline", type=float, default=time.time() + 7200)
    a = ap.parse_args(argv)
    return {"search": cmd_search, "trees": cmd_trees, "fetch": cmd_fetch, "batch": cmd_batch}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
