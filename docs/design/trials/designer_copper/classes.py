"""Sort the `no_way` connections into the four classes of README.md, and print the tables.

    python docs/design/trials/designer_copper/classes.py WORK          reads WORK/<board>.jsonl, WORK/<board>/exits.json, WORK/changes.jsonl
                                                                       and writes cases.jsonl beside this file
    python docs/design/trials/designer_copper/classes.py               prints the tables from cases.jsonl
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).parent
BOARDS = "luxdmx hw-pdnode-600-pro ebaz4205 cynthion zynq-som-pinguz glasgow-revc3 ottercast-audio-v2 olimex-gatemate-a1-evb pocketmage-v36-keyboard".split()
COPPER = {"clearance", "hole_clearance", "hole_to_hole", "track_width", "annular_width", "drill_out_of_range", "via_diameter",
          "copper_edge_clearance", "shorting_items", "tracks_crossing", "solder_mask_bridge"}
BUGS = {"plated": "isPlated() not read", "courtyard": "courtyard exception not read", "ring": "ring read as a disc",
        "opening": "mask opening without its pad", "tie": "net tie pads read as obstacles", "via_way": "kept via in a pad is no way"}


def errors(hits: dict, row: dict) -> list[str]:
    return sorted({v["type"] for i in row.get("items", []) for v in hits.get(i["uid"], [])
                   if v["type"] in COPPER and (v["severity"] == "error" or v["excluded"])})


def without_error(work: Path, board: str, rows: list[dict], hits: dict) -> set[int]:
    """The connections among `rows` where one way out of the closed pad has no error, although another one has."""
    from filled import chains, load  # (they load the router)

    from copperway.router import board as bmod
    path = next((work / board).glob("*.kicad_pcb"))
    b, was, out = load(path), bmod.load(path, None, keep="all").kept, set()
    for r in rows:
        q = min((q for q, p in enumerate(b.pads) if f"{p.ref}.{p.num}" == r["pad"]), key=lambda q: abs(b.pads[q].x - r["xy"][0]) + abs(b.pads[q].y - r["xy"][1]))
        for chain in chains(b, [i for i in was if i.net == r["net"] and i.kind != "generated"], q):
            if not errors(hits, dict(items=[dict(uid=i.uid) for i, _ in chain])):
                out.add(r["connection"])
    return out


def one(row: dict, opened: dict, kicad: list[str], meant: list[str]) -> tuple[str, str]:
    """(class, reason) of a connection. meant: KiCad's errors with the luxdmx rules spelled so that KiCad tests them."""
    n, board = row["connection"], row["board"]
    if kicad:
        return "c", ", ".join(kicad)
    for change, why in BUGS.items():
        if n in opened.get(change, ()) and not meant:
            return "a", why
    if board == "luxdmx":
        return "b", "we keep a rule that KiCad does not test"
    if any(i["kind"] == "via" and i["ours"] and not i["own"] for i in row.get("items", [])):
        return "b", "via size of the net class"
    if row["blocked_by"] and any(x["kind"] == "pin escape" for x in row["blocked_by"]):
        return "b", "our stub for the next pin"
    if any(x["kind"] == "copper graphic" for x in row["blocked_by"]):
        return "b", "coarse outline of drawn copper"
    return "b", "margin and grid"


def main(work: Path) -> None:
    opened: dict = defaultdict(dict)
    for line in (work / "changes.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        opened[r["board"]][r["change"]] = r["opened"]
    out = []
    for board in BOARDS:
        hits = json.loads((work / board / "exits.json").read_text(encoding="utf-8"))
        meant = json.loads((work / "luxdmx-netname/exits.json").read_text(encoding="utf-8")) if board == "luxdmx" else {}
        rows = defaultdict(list)
        for line in (work / f"{board}.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            rows[r["connection"]].append(r)
        clean = without_error(work, board, [e[0] for e in rows.values() if errors(hits, e[0])], hits)
        for n, ends in rows.items():
            kicad = [] if n in clean else sorted({e for r in ends for e in errors(hits, r)})
            cls = [one(r, opened[board], kicad, [e for q in ends for e in errors(meant, q)]) for r in ends]
            r = ends[0]
            exits = [dict(kind=i["kind"], layer=i.get("layer"), width=i.get("width") or [i["size"], i["drill"]], at=i.get("at"), in_pad=i.get("in_pad"),
                          refused=[[x["what"], x["rule"], x["gap"], x["need"]] for x in sorted(i["own"] or i["ours"], key=lambda x: x["gap"] - x["need"])[:2]])
                     for i in r.get("items", [])[:4]]
            out.append(dict(board=board, connection=n, net=r["net"], pads=r["pads"], closed=[e["pad"] for e in ends], xy=r["xy"], cls=cls[0][0], reason=cls[0][1],
                            kicad=kicad, opened_by=sorted(c for c, v in opened[board].items() if n in v), pours=[p["kind"] for p in r.get("pours", [])], exit=exits))
    (HERE / "cases.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8", newline="\n")


def tables() -> None:
    rows = [json.loads(x) for x in (HERE / "cases.jsonl").read_text(encoding="utf-8").splitlines()]
    print("| Board | No way | (a) our bug | (b) our choice | (c) the designer broke a rule | (d) |\n|---|---|---|---|---|---|")
    for b in [*BOARDS, "All"]:
        mine = [r for r in rows if b in (r["board"], "All")]
        c = Counter(r["cls"] for r in mine)
        print(f"| {b} | {len(mine)} | {c['a']} | {c['b']} | {c['c']} | {c['d']} |")
    print()
    for (cls, why, board), n in sorted(Counter((r["cls"], r["reason"], r["board"]) for r in rows).items()):
        print(f"| ({cls}) | {why} | {board} | {n} |")
    print()
    kinds = Counter()
    for r in rows:
        k = {("via in the pad" if e["in_pad"] else "via") for e in r["exit"] if e["kind"] == "via"}
        kinds[(r["cls"], " + ".join(sorted(k)) or ("track" if r["exit"] else "pour or drawn copper"))] += 1
    for k, n in sorted(kinds.items()):
        print(k, n)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main(Path(sys.argv[1]))
    tables()
