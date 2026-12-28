"""fsim.py ids seed0 n: random markets around one company with several records; does a mutant of simulator.py change anything?"""
import json, random, sys, types, re, importlib
from pathlib import Path
from dataclasses import replace
R = Path("/home/user/alphacore/backend"); sys.path.insert(0, str(R)); sys.path.insert(0, str(Path(__file__).parent / "none"))
from experiments.pit import simulator as O
from experiments.pit.aborts import PitAbort
from experiments.pit.inputs import Cessation, Part, Payment
from tests.pit import test_amendment_12 as A
from tests.pit.test_amendment_10 import *
from tests.pit.test_amendment_12 import reduction, split, cancelled, E, E1
S0 = Path(__file__).resolve().parent
ms = {}
for l in open(S0 / "mutants.jsonl"):
    m = json.loads(l); ms[m["id"]] = m
src = (R / "experiments/pit/simulator.py").read_bytes()
import subprocess
old = subprocess.run(["git", "-C", str(R), "show", "7d7f894:backend/experiments/pit/simulator.py"], capture_output=True).stdout
assert old == src
def mod(i):
    m = ms[i]; assert m["file"].endswith("simulator.py")
    text = src[:m["a"]] + m["new"].encode() + src[m["b"]:]
    x = types.ModuleType(f"experiments.pit.sim{i}"); x.__package__ = "experiments.pit"; x.__file__ = "x"; sys.modules[x.__name__] = x
    exec(compile(text, "x", "exec"), x.__dict__); return x
CFG = {'benchmark': SIDES['benchmark']}
class Watch:
    seen = set()
    def hit(self, ids): self.seen.update(ids)
    def cmp(self, ids, first, *others):
        v = first()
        for (i, _), f in zip(ids, others):
            if i in self.seen: continue
            try:
                w = f()
                if type(w) is not type(v) or not (w == v): self.seen.add(i)
            except Exception: self.seen.add(i)
        return v
WATCH = Watch()
def watched():
    text = (S0 / "inst/backend/experiments/pit/simulator.py").read_text().replace("import weakwatch as _W_\n", "\n", 1)
    x = types.ModuleType("experiments.pit.simwatch"); x.__package__ = "experiments.pit"; x.__file__ = "x"; sys.modules[x.__name__] = x; x._W_ = WATCH
    exec(compile(text, "w", "exec"), x.__dict__); return x
def run(M, m):
    out = []
    for name, (cfg, _) in CFG.items():
        try:
            w = M.walk(M.Data(m), cfg); out.append(("SCOPE", tuple(sorted(map(str, w.claims))), tuple(sorted(map(str, w.basis))), str(sorted(w.held.items())), str(w.cases), str(w.uncredited)))
            out.append(tuple(sorted({(p.reason.value, p.symbol, str(p.on), p.detail) for p in w.problems})))
        except PitAbort as e: out.append(("WALKABORT",) + tuple((p.reason.value, p.symbol, str(p.on)) for p in e.problems))
        except Exception as e: out.append(("CRASH", type(e).__name__))
        for kw in ({}, dict(last_close_exit=True)):
            try: out.append(tuple(round(x, 9) for x in M.simulate(m, cfg, **kw).returns))
            except PitAbort as e: out.append(("ABORT",) + tuple((p.reason.value, p.symbol, str(p.on)) for p in e.problems))
            except Exception as e: out.append(("CRASH", type(e).__name__))
    return out
def make(seed):
    """One own reduction around the last rebalance and the mark, and whatever may follow it."""
    r = random.Random(seed); near = lambda i, k=4: max(210, min(len(S) - 2, i + r.randint(-k, k)))
    eff = r.choice([near(E3, 3), near(MARK, 5), r.randint(E3 + 1, MARK), r.randint(E3 + 1, MARK), r.randint(W, E3 - 1)])
    stop = eff + r.choice([0, 1, 1, 1, 2]); back = r.choice([None, None, near(MARK, 9), MARK + r.randint(1, 30), eff + r.randint(6, 14)])
    share = r.choice([eff, eff, max(1, eff - 3), near(MARK, 4), MARK + r.randint(1, 20), MARK + 1])
    c = r.choice(["", "", "letter"]); t = r.choice([DOC, DOC, S[eff], None, S[near(eff)], S[near(MARK)]])
    first = reduction(eff, r.choice([30.0, 30.0, 30.0, 0.0]), r.choice([1.0, 0.5, 2.0]), share, t, basis_confirmed=c)
    recs = [first, suspended(S[min(stop, len(S) - 1)])]
    k = r.choice(["", "", "", "cancel", "cancel", "red", "red", "swap", "cash"]); d = r.choice([near(MARK, 9), near(MARK, 9), near(eff, 9), MARK + r.randint(1, 30)])
    if k == "cancel": recs.append(cancelled(d))
    if k == "red": recs.append(reduction(d, r.choice([30.0, 10.0, 0.0]), r.choice([1.0, 0.0]), r.choice([d, share, MARK + 9]), t))
    if k == "swap": recs.append(swap(S[d], 1.0, S[r.choice([d, share])], terms_dated=t))
    if k == "cash": recs.append(Cessation("A", "cash", "s", effective=S[d], cash_per_share=50.0, cash_date=S[d], terms_dated=t))
    acts = {}; day = lambda: r.choice([near(share, 3), near(MARK, 9), near(back or MARK, 3), near(eff, 3), r.randint(205, len(S) - 5)])
    if r.random() < .5: acts["A"] = [split("A", day()) if r.random() < .6 else Action("A", Kind.DIVIDEND, S[day()], "x", amount=7.0)]
    kw = {"actions": acts} if acts else {}
    if r.random() < .1: kw["scheme_dates"] = {"A": {S[day()]}}
    r.shuffle(recs)
    fa = lambda i: 100.0 if i < stop else 70.0 if back and i >= back else None
    m = world(fa, {"ACQ": flat(50.0, start=r.choice([0, 0, MARK + 3]))}, recs, **kw); link = {}
    if r.random() < .35: link["A"] = {S[day()]}
    return replace(m, link_dates=link), dict(recs=recs, stop=stop, gap=back and back - stop, blips=(), after=70.0, begin=0, hole=0, link=link, acts=[a for v in acts.values() for a in v], base=eff)
if __name__ == "__main__":
    ids = [int(x) for x in sys.argv[1].split(",")]; s0, n = int(sys.argv[2]), int(sys.argv[3])
    out = open(sys.argv[4], "a") if len(sys.argv) > 4 else sys.stdout
    IW = watched(); fixed = set(WATCH.seen); infected = {i: 0 for i in ids}
    M = {i: mod(i) for i in ids}; hits = {i: 0 for i in ids}; stats = {}
    for s in range(s0, s0 + n):
        try: m, d = make(s)
        except Exception as e: stats["bad " + type(e).__name__] = stats.get("bad " + type(e).__name__, 0) + 1; continue
        WATCH.seen = set(fixed); o = run(IW, m); inf = set(WATCH.seen); stats["clean" if any(isinstance(x[0], float) for x in o if x) else "abort"] = stats.get("clean" if any(isinstance(x[0], float) for x in o if x) else "abort", 0) + 1
        for i in [i for i in M if hits[i] < 3 and i in inf]:
            infected[i] += 1
            q = run(M[i], m)
            if q != o:
                num = lambda x: bool(x) and isinstance(x[0], float)
                # hard: with this mutant a number changes, or a stop disappears or appears
                hard = len(o) == len(q) and [(a, b) for a, b in zip(o, q) if a != b and (num(a) or num(b))]
                soft = len(o) != len(q) or [(a, b) for a, b in zip(o, q) if a != b and a[:1] != ("SCOPE",)]
                hits[i] += 1 if hard else 0.1
                print("HARD" if hard else "SOFT" if soft else "SCOPE", i, s, len(d["recs"]), (hard or soft or [0])[0] if soft is not True else "", file=out, flush=True)
        if s % 100 == 0: print("at", s, stats, {i: infected[i] for i, h in hits.items() if not h}, file=out, flush=True)
    print("DONE", s0, n, stats, hits, infected, file=out, flush=True)
