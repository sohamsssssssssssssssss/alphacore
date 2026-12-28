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
    r = random.Random(seed)
    base = r.choice([E1, W, W, E3, E, E, MARK])
    def day(spread=12): return max(5, min(len(S) - 2, base + r.choice([0, 0, 1, 2, 3, 5, 6, 7, 9, r.randint(-spread, spread), r.randint(-spread, 60)])))
    anyday = lambda: r.choice([day(), day(), day(), MARK, MARK + r.randint(1, 9), E3, E2, E3 + 2])
    recs = []; desc = []
    t = lambda: r.choice([DOC, DOC, DOC, None, S[day()], S[max(1, base - 30)]])
    c = lambda: r.choice(["", "", "", "letter"])
    mix = r.choice([None, None, ["red", "red", "cancel"], ["red", "cancel"], ["red", "red", "swap"], ["swap", "red", "cancel"], ["red", "red", "red", "cancel"]])
    for n_ in range(len(mix) if mix else r.choice([1, 2, 2, 3])):
        k = mix[n_] if mix else r.choice(["red", "red", "red", "swap", "swapA", "cash", "cancel", "notice"]); d = anyday()
        if k == "red":
            x = reduction(d, r.choice([30.0, 30.0, 0.0, 10.0]), r.choice([1.0, 0.5, 1.0, 0.0]), r.choice([None, d, max(1, d - 3), anyday(), MARK + 5, MARK + 1]), t(), basis_confirmed=c())
            if r.random() < .05: x = replace(x, effective=None)
            if r.random() < .05: x = replace(x, acquirer="A")
        elif k in ("swap", "swapA"): x = replace(swap(S[d], r.choice([1.0, 2.0]), r.choice([None, S[anyday()], S[MARK + 5]]), acquirer="A" if k == "swapA" and r.random() < .4 else "ACQ", terms_dated=t(), basis_confirmed=c()))
        elif k == "cash": x = Cessation("A", "cash", "s", effective=S[d], cash_per_share=100.0, cash_date=S[r.choice([d, anyday()])], terms_dated=t())
        elif k == "cancel": x = cancelled(d)
        else: x = Cessation("A", "suspension", "n", suspended=S[d])
        recs.append(x)
        if k == "red" and r.random() < .15: recs.append(replace(x, effective=S[anyday()]))
        elif r.random() < .05: recs.append(replace(x, effective=None))
    stop = r.choice([day(), day(), base, base + 1]); gap = r.choice([0, 1, 3, 6, 8, 20, 10_000, 10_000])
    blips = {day() for _ in range(r.choice([0, 0, 1, 1, 2]))}
    after = r.choice([70.0, 70.0, 100.0]); 
    fa = lambda i: 100.0 if i < stop else after if i >= stop + gap or i in blips else None
    recs.append(suspended(S[min(len(S) - 1, r.choice([stop, stop, stop + 1]))]))
    if r.random() < .15: recs.append(suspended(S[anyday()]))
    begin = r.choice([0, 0, 0, day(), MARK + 3]); hole = r.choice([None, day(), day()]); width = r.choice([1, 3, 7, 30])
    fq = lambda i: None if i < begin or hole and hole <= i < hole + width else 50.0 if i < base else 55.0
    link = {}
    for who in ("A", "ACQ"):
        if r.random() < .35: link[who] = {S[r.choice([0, 190, 201, day(), day(), anyday(), base])] for _ in range(r.choice([1, 1, 2]))}
    acts = {}
    if r.random() < .2: j = day(); acts["A"] = [split("A", j)]
    kw = dict(actions=acts) if acts else {}
    r.shuffle(recs)
    m = world(fa, {"ACQ": fq}, recs, **kw)
    m = replace(m, link_dates=link)
    return m, dict(recs=recs, stop=stop, gap=gap, blips=blips, after=after, base=base, begin=begin, hole=(hole, width), link=link, acts=acts)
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
