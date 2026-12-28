"""seedmap.py K N: one random market at a time under the watch: its result, and which mutants ever see a different value in it."""
import sys, os, pickle, contextlib, io
from pathlib import Path
S = Path(__file__).resolve().parent; T = S / "covtree/backend"; os.chdir(T); sys.path.insert(0, str(T))
import weakwatch as W
from tests.pit import test_fuzz as F, test_vs_reference as V, test_fuzz_files as A
k, n = map(int, sys.argv[1:]); jobs = [("f", g, s) for g in ("generate", "generate10", "generate12") for s in range(200)]
jobs += [("r", v, s) for v, c in ((None, 260), ("no_source", 60), ("all_no_open", 60), ("few_targets", 60)) for s in range(c)] + [("a", None, s) for s in range(60)]
out = {}
for j in jobs[k::n]:
    W.start(repr(j))
    with contextlib.redirect_stdout(io.StringIO()):
        if j[0] == "f": r = F.run([j[2]], getattr(F, j[1]))
        elif j[0] == "r": r = V.compare(j[2], j[1])
        else: r = A.check(j[2])
    out[j] = r, sorted(W.seen[repr(j)])
at_import = sorted(W.seen.get("", ()))
pickle.dump((out, at_import), open(S / f"seed{k}.pkl", "wb"))
