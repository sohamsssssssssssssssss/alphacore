"""arc.py START N OUT: outcome of each random archive with the code of the current directory. Extra variety aimed at answers 1, 2, 4 and 6."""
import sys, json, random, tempfile; sys.path.insert(0, ".")
from pathlib import Path
from tests.pit import test_fuzz_files as W
from experiments.pit import loader, runner, simulator
from experiments.pit.aborts import PitAbort
a, n, out = int(sys.argv[1]), int(sys.argv[2]), open(sys.argv[3], "w")
def world(seed):
    w = W.World(seed); r = random.Random(seed * 7 + 5); info = []
    if r.random() < .25:  # a company in BZ from before the first ranking year, under a new ISIN; linked or not
        c = r.choice([c for c in w.companies if len(c.isins) == 1 and c.first == 0 and c.end > 60 and not c.bz < len(W.DAYS)] or [None])
        if c:
            i = c.bz = r.randint(3, 60); c.isins.append((i, c.isins[0][1][:-1] + "B")); info.append("early BZ ISIN")
            if r.random() < .3: w.docs.append(["link", dict(old=c.isins[0][1], new=c.isins[1][1], effective=W.iso(i), kind="face_value", source="l", count_unchanged="circular"), ()]); info.append("linked")
    for d in w.docs:
        if d[0] in ("cessations", "actions") and "isin" not in d[1] and r.random() < .25: d[1]["isin"] = None; info.append("no ISIN " + d[0])  # never states one
        if d[0] == "cessations" and d[1]["kind"] == "cancelled" and r.random() < .3: d[1]["cash_per_share"] = r.choice((0.0, 5.0)); info.append("cancelled with cash %s" % d[1]["cash_per_share"])
    for d in [d for d in w.docs if d[0] == "cessations" and d[1]["kind"] == "swap"]:
        if r.random() < .15:
            g = min(d[1]["on"] + r.choice((0, 3, 20, 60)), len(W.DAYS) - 1); info.append("swap and cancelled")
            w.docs.append(["cessations", dict(of=d[1]["of"], on=d[1]["on"], kind="cancelled", source="x", effective=W.iso(g)), ()])
    return w, info
for seed in range(a, a + n):
    w, info = world(seed); f = w.files(); res = None
    with tempfile.TemporaryDirectory() as tmp:
        W.write(Path(tmp) / "a", f); final = sorted({c.symbols[-1][1] for c in w.companies if c.listed})
        try:
            l = loader.load(Path(tmp) / "a", W.universe_file(Path(tmp), final), W.WINDOW); p = runner.Prepared(l, W.CONFIGS[0]); stop, _ = p.gate()
        except PitAbort as x: stop = x.problems
        except Exception as x: stop, res = [], ["crash", type(x).__name__ + str(x)[:100]]
    if stop: res = ["stop", sorted({(q.reason.value, str(q.symbol), q.detail[:70]) for q in stop})]
    elif res is None:
        try: res = ["ok", [round(v, 9) for arm in runner.ARMS for c in W.CONFIGS for v in simulator.simulate(p.data[arm].m, c, data=p.data[arm]).returns]]
        except PitAbort as x: res = ["late stop", [q.reason.value for q in x.problems]]
    out.write(json.dumps([seed, res, sorted(set(info)), w.spoiled]) + "\n"); out.flush()
