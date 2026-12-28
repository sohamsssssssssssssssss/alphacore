"""mk.py KIND START N OUT: outcome of each random market with the code of the current directory"""
import sys, json, random; sys.path.insert(0, ".")
from tests.pit import test_fuzz as F
from tests.pit import test_amendment_10 as T
from experiments.pit import simulator as M
from experiments.pit.aborts import PitAbort
from experiments.pit.inputs import Cessation
from tests.pit.test_amendment_12 import reduction, split, cancelled, suspended, swap, world, flat, SIDES, S, MARK, E3, W, DOC, E1, E2
from experiments.pit.actions import Action, Kind
kind, a, n, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), open(sys.argv[4], "w")
def aimed(seed):
    r = random.Random(seed); near = lambda i, k=6: max(210, min(len(S) - 2, i + r.randint(-k, k)))
    eff = r.choice([near(E3), near(MARK), r.randint(E3 + 1, MARK - 1), r.randint(MARK + 1, MARK + 25), r.randint(W, E3 - 1)])
    stop = min(eff + r.choice([-9, -3, 0, 1, 1, 1]), eff + 1); back = r.choice([None, None, near(MARK, 9), eff + r.randint(1, 5), eff + r.randint(6, 14), eff + r.randint(6, 30)])
    k = r.choice(["red"] * 5 + ["swap", "cash", "redcancel", "redcancel", "swapcancel", "swapcancel", "cashcancel", "cancel"]); t = r.choice([DOC, DOC, DOC, None, S[near(eff)]])
    c, d = r.choice(["", "letter"]), near(r.choice([eff, eff, E3, MARK, MARK + 12]), 7)
    ratio, cash = r.choice([1.0, 0.5, 0.8, 2.0]), r.choice([30.0, 30.0, 10.0]); recs = [suspended(S[max(stop, 0)])]
    if k.startswith("red"): recs.append(reduction(eff, cash, ratio, r.choice([eff, eff, near(eff), eff + 9 if eff + 9 < len(S) else eff]), t, basis_confirmed=c))
    if k.startswith("swap"): recs.append(swap(S[eff], 2.0, S[r.choice([eff, eff, near(eff), min(len(S) - 1, eff + 15)])], terms_dated=t, basis_confirmed=c))
    if k.startswith("cash"): recs.append(Cessation("A", "cash", "s", effective=S[eff], cash_per_share=90.0, cash_date=S[eff], terms_dated=t))
    if k.endswith("cancel"): recs.append(cancelled(d))
    r.shuffle(recs); px = r.choice([(100.0 - cash) / ratio, (100.0 - cash) / ratio, 60.0, 100.0]) if k.startswith("red") else 70.0
    one = r.random() < .8 and k.startswith("red"); early = near(MARK + 3, 2) if r.random() < .15 else None
    fa = lambda i: 100.0 if i < stop else px if (one and i == eff) or (back and i >= back) else 100.0 if i == early else None
    acts = {"A": [split("A", near(eff, 9))]} if r.random() < .1 else {}
    return world(fa, {"ACQ": flat(50.0)}, recs, **({"actions": acts} if acts else {})), dict(kind=k, eff=eff, stop=stop, back=back, gone=d if k.endswith("cancel") else None, early=early, one=one, ratio=ratio, cash=cash, px=px, split=bool(acts))
def go(f):
    try: return ["ok", f()]
    except PitAbort as x: return ["stop", sorted({(p.reason.value, str(p.symbol)) for p in x.problems})]
    except Exception as x: return ["crash", type(x).__name__ + str(x)[:80]]
for seed in range(a, a + n):
    if kind == "aimed": m, info = aimed(seed); cfg = {k: v[0] for k, v in SIDES.items()}
    else:
        spec = {"g": F.generate, "g10": F.generate10, "g12": F.generate12}[kind](seed); m = F.build(spec); cfg = dict(benchmark=F.FREE, basket=F.BASKET)
        info = dict(kind=sorted({(e["k"], e["n"]) for e in spec["events"]}))
    data = go(lambda: M.Data(m)); res = [data[:1]]
    if data[0] == "ok":
        for c in cfg.values():
            for lc in (False, True): res.append(go(lambda: [round(x, 10) for x in M.simulate(m, c, last_close_exit=lc, data=data[1]).returns]))
    out.write(json.dumps([kind, seed, res, info]) + "\n")
print("done", kind, a, n)
