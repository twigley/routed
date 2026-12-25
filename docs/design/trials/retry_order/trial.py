"""Do connections that failed go first on a retry? One board, one connection order, all variants.

    python docs/design/trials/retry_order/trial.py BOARD.kicad_pcb ORDER [--rounds 5] [--retries 3] [--variants base,first]

It patches the source of copperway/router/route.py in memory. The run up to the first retry is the same for each variant, so
it runs once. Then each variant goes on from that state. Limits are counts of rounds and of retries, not times: the result
does not depend on the speed or the load of the machine. The last line is JSON: the open connections at the start of the
first retry, and for each variant after each retry.
"""
import argparse
import json
import random
import sys
import time
import types
from pathlib import Path

import copperway.router.board as bmod
import copperway.router.route as route

VARIANTS = ("base", "first", "alone")
KEEP = ("path", "win", "grown", "via_level", "src", "dst", "end", "blocked", "tries", "unreachable", "via_end", "fan")


class Fork(Exception):
    """The first retry would start now."""


def patched():
    text = Path(route.__file__).read_text(encoding="utf-8")

    def sub(a, b):
        nonlocal text
        assert text.count(a) == 1, (text.count(a), a)
        text = text.replace(a, b)
    # the open connections of the last result (self.prior) go first in a batch and in the legalisation
    sub('key=lambda j: (j["win"][1] - j["win"][0]) * (j["win"][3] - j["win"][2]))\n        m, L',
        'key=lambda j: (id(j) not in self.prior, (j["win"][1] - j["win"][0]) * (j["win"][3] - j["win"][2])))\n        m, L')
    sub('key=lambda q: len(q["src"]) + len(q["dst"]))', 'key=lambda q: (id(q) not in self.prior, len(q["src"]) + len(q["dst"])))')
    sub('        while True:\n            pres, hist_inc', '        if self.resume:\n            kept, todo = self.retry()\n'
        '        while True:\n            pres, hist_inc')
    start = text.index('            kept = (left, {id(j): j["path"]')
    end = text.index('        if progress:\n            n, total, _, left = settled()')
    text = text[:start] + '            self.lefts.append(left)\n            kept, todo = self.retry()\n' \
        '        self.lefts.append(left)\n        return {}\n' + text[end:]
    mod = types.ModuleType("copperway.router.route_trial")
    mod.__package__, mod.__file__ = "copperway.router", route.__file__
    sys.modules[mod.__name__] = mod
    exec(compile(text, "route_trial.py", "exec"), mod.__dict__)
    return mod


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("board", type=Path)
    ap.add_argument("order", type=int)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--variants", default="base,first", help="of " + ", ".join(VARIANTS))
    a = ap.parse_args()
    R = patched()

    class Trial(R.Router):
        prior, resume, variant = frozenset(), False, "base"

        def retry(self):
            """What `_run` does before it negotiates again, and what the variant adds."""
            if not self.resume:
                raise Fork
            if len(self.lefts) > a.retries:
                raise StopIteration
            left = [j for j in self.jobs if j["path"] is None]
            kept = len(left), {id(j): j["path"] for j in self.jobs}, {id(j): j.get("end") for j in self.jobs}
            self.prior = {id(j) for j in left} if self.variant != "base" else frozenset()
            if self.variant == "alone":
                for j in self.jobs:
                    if id(j) not in self.locked:
                        j["path"] = None
                self._refresh(set(self.by_net))
                for j in sorted(left, key=lambda q: len(q["src"]) + len(q["dst"])):
                    self.route_batch([j], 0.0, hard=True)
                    self._refresh({j["net"]})
            return kept, [j for j in self.jobs if j["path"] is None]

        def _pairs_first(self, *args):
            if not self.resume:
                super()._pairs_first(*args)
                self.after_pairs = set(self.locked)
            else:
                self.locked, self.pre = set(self.was_locked), set()

    b = bmod.load(a.board, "jlcpcb", keep="locked", copper_rules="auto")
    r = Trial(b, b.rules.pitch(), "cpu")
    pair = set(r.follow) | set(r.follow.values())  # another order, as in scripts/compare_versions.py
    at = [n for n, j in enumerate(r.jobs) if j["net"] not in pair]
    jobs = [r.jobs[n] for n in at]
    random.Random(a.order).shuffle(jobs)
    for n, j in zip(at, jobs):
        r.jobs[n] = j
    out = {"board": a.board.stem, "order": a.order, "connections": len(r.jobs), "variants": {}}
    t, r.lefts = time.monotonic(), []
    quiet = {"log": lambda _: None}
    try:
        r.run(a.rounds, 1e9, **quiet)
    except Fork:
        pass
    out.update(start=r.lefts[0], seconds=round(time.monotonic() - t))
    state = [(j, {k: j[k] for k in KEEP if k in j}) for j in r.jobs]
    hist, islands, r.was_locked = r.hist.clone(), set(r._island_pads), set(r.locked)
    for v in a.variants.split(",") if r.lefts[0] else ():
        for j, s in state:
            for k in KEEP:
                j.pop(k, None)
            j.update(s)
        r.jobs[:] = [j for j, _ in state]
        r.by_net = {}
        for j in r.jobs:
            r.by_net.setdefault(j["net"], []).append(j)
        r.hist, r._island_pads = hist.clone(), set(islands)
        r._refresh(set(r.by_net) | set(r.foot))
        assert sum(j["path"] is None for j in r.jobs) == out["start"]
        r.variant, r.resume, r.lefts, t = v, True, [out["start"]], time.monotonic()
        try:
            r.run(a.rounds, 1e9, **quiet)
        except StopIteration:
            pass
        out["variants"][v] = {"open": r.lefts[-1], "each": r.lefts, "seconds": round(time.monotonic() - t)}
        print(v, out["variants"][v], flush=True)
    print(json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
