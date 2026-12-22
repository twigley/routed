"""Stage copied KiCad projects for a paired comparison using the public corpus.

python -m pcbroute.bench.paired .work/corpus NEW_DIR [--boards machdyne-werkzeug] [--holdout SLUG ...]
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import yaml

from .corpus import make_frame

# Reconstructed from docs/history/M9_REPORT.md, v5 baseline. Keep the old test set separate.
DEVELOPMENT = """machdyne-werkzeug pmw3360-breakout stereo-hat antmicro-m2-pcie-adapter eurorack-pmod
am32-esc-development-board twistedfields-rp2040-debugger bitaxe-ultra mushak-micromouse
twistedfields-rp2040-base ottercast-audio-v2 pico-ice-rev3 pocketmage-v36-keyboard cm4-baseboard""".split()
SWITCHES = {"capacity": "PCBROUTE_PLACE_CAPACITY", "align": "PCBROUTE_PLACE_ALIGN",
            "power": "PCBROUTE_PLACE_POWER_ANCHORS", "feedback": "PCBROUTE_PLACE_FEEDBACK",
            "oneroute": "PCBROUTE_PLACE_ONE_ROUTE", "nearpins": "PCBROUTE_PLACE_NEAR_PINS",
            "regions": "PCBROUTE_PLACE_REGIONS"}
# Arms that set more than one switch. `routeaware`: the two switches of docs/design/PLACEMENT_ROUTABILITY.md, which
# act on different boards (feedback where a second attempt has time, one route where it has not).
COMBINED = {"routeaware": ("feedback", "oneroute")}
# The placer tries seeds s, s+1, s+2, s+3 (placer.place: restarts=4) and keeps the best. Benchmark seeds 0 and 1 would
# share three of four candidates. Space them by the restart count so that no two benchmark seeds share a candidate.
SEED_STRIDE = 4
SEEDS = [k * SEED_STRIDE for k in range(4)]  # 0, 4, 8, 12


def build(corpus: Path, out: Path, boards: list[str], held: list[str], budget: str, timeout: int) -> Path:
    historical = Path(__file__).with_name("heldout.txt").read_text().split()
    overlap = set(held) & (set(boards) | set(DEVELOPMENT) | set(historical))
    if overlap:
        raise ValueError(f"Choose previously unseen holdout cases, overlap with {sorted(overlap)}")
    manifest = {m["slug"]: m for m in json.loads((corpus / "manifest.json").read_text())}
    if len(set(boards + held)) != len(boards + held):
        raise ValueError("Duplicate boards in the experiment")
    if out.resolve().is_relative_to(corpus.resolve()):
        raise ValueError("Stage the benchmark outside the source corpus")
    for slug in boards + held:
        if slug not in manifest or Path(slug).name != slug:
            raise ValueError(f"Unknown board {slug}")
        pcb = (corpus / slug / manifest[slug]["local_pcb"]).resolve()
        if not pcb.is_relative_to((corpus / slug).resolve()) or not pcb.is_file() or not pcb.with_suffix(".kicad_sch").is_file():
            raise ValueError(f"Missing or invalid PCB and schematic pair for {slug}")
    out = out.resolve()
    out.mkdir(parents=True)
    cases, frames = [], {}
    for slug in boards + held:
        meta = manifest[slug]
        project = out / "corpus" / slug
        shutil.copytree(corpus / slug, project, ignore=shutil.ignore_patterns(".git", "*.kicad_prl", "*.lck"))
        pcb = project / meta["local_pcb"]
        frame = out / f"{slug}_fixed.kicad_pcb"
        replay = out / f"{slug}_replay.kicad_pcb"
        info = make_frame(pcb, frame, ics=True)
        original = make_frame(pcb, replay, replay=True)
        frames[slug] = dict(info, designer_parts=len(original["pinned"]), revision=meta.get("commit_sha"),
                            layers=meta.get("copper_layers"), category=meta.get("category"))
        args = ["--fp-board", str(pcb), "--fab", "jlcpcb"]
        if info["both_sides"]:
            args.append("--both-sides")
        arm = {name: ["--frame", str(frame)] for name in ("fixed", *SWITCHES, *COMBINED, "feedbackroom")}
        arm.update(replay=["--frame", str(replay)], hint=["--frame", str(replay), "--hint"])
        files = [str(p) for p in sorted(project.rglob("*")) if p.suffix in
                 {".kicad_sch", ".kicad_mod", ".kicad_sym", ".kicad_pro", ".kicad_dru"}]
        cases.append(dict(name=slug, split="holdout" if slug in held else "development",
                          input=str(pcb.with_suffix(".kicad_sch")), args=args, budget=budget,
                          variant_args=arm, files=files, env={k: "0" for k in SWITCHES.values()}))
    variants = [dict(name="replay", seeds=[0]), dict(name="fixed"), dict(name="hint")]
    variants += [dict(name=name, env={key: "1"}) for name, key in SWITCHES.items()]
    variants += [dict(name=name, env={SWITCHES[k]: "1" for k in keys}) for name, keys in COMBINED.items()]
    variants.append(dict(name="feedbackroom", env={SWITCHES["feedback"]: "room"}))  # the feedback without net weights
    cfg = out / "paired.yaml"
    cfg.write_text(yaml.safe_dump(dict(seeds=SEEDS, timeout=timeout, strict=True,
                                       cases=cases, variants=variants), sort_keys=False))
    (out / "frames.json").write_text(json.dumps(frames, indent=2))
    return cfg


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("corpus", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--boards", nargs="+", default=DEVELOPMENT)
    p.add_argument("--holdout", nargs="+", default=[])
    p.add_argument("--budget", default="300s")
    p.add_argument("--timeout", type=int, default=600)
    a = p.parse_args()
    print(build(a.corpus, a.out, a.boards, a.holdout, a.budget, a.timeout))


if __name__ == "__main__":
    main()
