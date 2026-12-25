"""The queue of the comparison: runq.py [--smoke]. Host Python, standard library only. Start it again to resume.
Each finished run is one line of results/runs.jsonl. A file ~/krt_test/STOP ends the queue after the current runs. results/DONE is the end marker."""
import json, os, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
K = Path.home() / "krt_test"; sys.path.insert(0, str(K / "kit"))
import judge
SMOKE = "--smoke" in sys.argv
RES = K / ("results-smoke" if SMOKE else "results"); RES.mkdir(exist_ok=True)
SEEN = ["bitaxe-ultra", "starlighteye", "ottercast-audio-v2", "cynthion", "zynq-som-pinguz", "cm4-baseboard"]
FRESH = ["loadshed", "atmos-sense", "sparkfun-gnss-zed-x20p", "racer", "tinygo-keyboard-sgh60", "arduinonmr-arduino-nmr-5-2", "falera", "espuino"]
BOARDS = ["usbc_uart"] if SMOKE else FRESH + SEEN
SHORT, LONG = (20, 60) if SMOKE else (300, 1800)          # the time limits, equal for both tools
KRT_MAX = 300 if SMOKE else 10800                          # order 0 of KRT may go on, to see what more time gives
ARMS = {"krt-default": [], "krt-project": ["--board-rules", "--keep-placement"]}
AT_ONCE, MEM = 3, "4G"
log = (RES / "runs.jsonl"); done = {}
if log.exists():
    for line in log.read_text().splitlines():
        r = json.loads(line); done[r["id"]] = r
def say(*a): print(time.strftime("%m-%d %H:%M:%S"), *a, flush=True)
def save(r):
    done[r["id"]] = r
    with log.open("a") as f: f.write(json.dumps(r) + "\n")
    c, o = r.get("judge", {}).get("count", {}), r.get("judge", {}).get("original", {})
    say(r["id"], f"{r.get('seconds')} s, open {c.get('open')} of {c.get('connections')}, routing errors at the project's rules {o.get('routing')}", r.get("error", ""))
def stop(): return (K / "STOP").exists()
def judged(r, board, slug, inp):
    try: r["judge"] = judge.main(board, inp, slug, RES / (r["id"].replace("/", "_") + ".json"))
    except Exception as e: r["error"] = f"judge: {type(e).__name__}: {e}"[:600]
    save(r)
def ours(slug, order, budget):
    i = f"{slug}/o{order}/copperway-{budget}"
    if i in done or stop(): return
    out = K / "out" / RES.name / i; shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True); inp = K / "in/boards" / f"{slug}-o{order}"
    t = time.time()
    with (out / "log.txt").open("w") as f:
        try: code = subprocess.run(["bash", str(K / "kit/ours.sh"), str(K / "copperway/.work/mamba/envs/pcbroute/bin/python"), "-m", "copperway.cli", "auto", str(inp / f"{slug}.kicad_pcb"), "-o", str(out / "r"), "--budget", f"{budget}s"],
                                   stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=2 * budget + 1800).returncode
        except subprocess.TimeoutExpired: code = "timeout"
    judged(dict(id=i, slug=slug, order=order, arm="copperway", limit=budget, seconds=round(time.time() - t, 1), code=code), out / "r/best" / f"{slug}.kicad_pcb", slug, inp)
def at(events, T, final, end):
    """The board that KRT's chain held at the time T: its shipped board, or the board of the last finished and kept step."""
    if end <= T and final.exists(): return final, "shipped"
    cur, tag, run = None, None, None
    for e in events:
        if e["t"] > T: break
        if e["state"] == "running": cur, tag, run = e["input"], f"before {e['tag']}", e
        elif e["state"] == "done" and e.get("board") and e.get("kept") is not False and run and e["tag"] == run["tag"]: cur, tag = e["board"], f"after {e['tag']}"
    return (final.parent / Path(cur).relative_to("/out") if cur else None), tag
def krt(slug, order, arm, mem=MEM, again=False):
    i = f"{slug}/o{order}/{arm}"
    if (i in done and not again) or stop(): return
    out = K / "out" / RES.name / i; shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True); inp = K / "in/boards" / f"{slug}-o{order}"
    # the same wall time that copperway really took, where its set-up and checks went over its budget
    lim = {b: max(b, done.get(f"{slug}/o{order}/copperway-{b}", {}).get("seconds") or 0) for b in (SHORT, LONG)}
    wall = KRT_MAX if order == 0 else int(lim[LONG]) + 5
    env = dict(os.environ, MEM=mem, LIMIT=str(wall + 60), TASKS="200", INPUT=str(inp)); t = time.time()
    with (out.parent / f"{arm}.log").open("w") as f:
        code = subprocess.run(["bash", str(K / "kit/seal.sh"), f"{slug}-o{order}-{arm}", str(out), "timeout", "-k", "20", str(wall), "/opt/tool/bin/python", "-u", "/krt/py_router/autoroute.py",
                               f"/in/{slug}.kicad_pcb", f"/out/{slug}.kicad_pcb", *ARMS[arm]], stdout=f, stderr=subprocess.STDOUT, env=env).returncode
    end = time.time(); events, summary = [], None
    for line in (out.parent / f"{arm}.log").read_text(errors="replace").splitlines():
        try:
            if line.startswith("AUTOROUTE_STEP: "): events.append(json.loads(line[16:]))
            if line.startswith("AUTOROUTE_SUMMARY: "): summary = json.loads(line[19:])
        except ValueError: pass
    events = [e for e in events if isinstance(e.get("t"), (int, float)) and e.get("state") in ("running", "done", "failed")]
    base = dict(slug=slug, order=order, arm=arm, seconds=round(end - t, 1), code=code, finished=summary is not None, memory=mem, summary={k: (summary or {}).get(k) for k in ("open", "drc", "relaxed_rules", "note", "error", "frame", "steps", "seconds")})
    if summary is None and end - t < wall - 5 and mem == MEM: base["retry"] = True    # it died: memory? once more, alone, below
    final = out / f"{slug}.kicad_pcb"
    for name, T in ((SHORT, lim[SHORT]), (LONG, lim[LONG]), ("end", 1e9)):
        b, tag = at(events, t + T, final, end if summary else 1e18)
        judged(dict(base, id=i if name == "end" else f"{i}@{name}", limit=name, cut_s=None if name == "end" else round(T, 1), state=tag), b or inp / f"{slug}.kicad_pcb", slug, inp)
def main():
    (RES / "DONE").unlink(missing_ok=True); say("start, pid", os.getpid())
    for order in (0, 1):
        for slug in BOARDS:
            if stop(): break
            if f"{slug}/input" not in done: judged(dict(id=f"{slug}/input", slug=slug, arm="input", seconds=0), K / f"in/boards/{slug}-o0/{slug}.kicad_pcb", slug, K / f"in/boards/{slug}-o0")
            for b in (SHORT, LONG): ours(slug, order, b)
        with ThreadPoolExecutor(AT_ONCE) as ex:      # KRT after our runs, three at once, so the GPU runs are alone
            list(ex.map(lambda x: krt(*x), [(s, order, a) for s in BOARDS for a in ARMS]))
        for s in BOARDS:
            for a in ARMS:
                if done.get(f"{s}/o{order}/{a}", {}).get("retry"): krt(s, order, a, "11G", True)
    say("stopped by the STOP file" if stop() else "all done")
    (RES / ("STOPPED" if stop() else "DONE")).write_text(time.ctime() + "\n")
if __name__ == "__main__": main()
