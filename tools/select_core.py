"""The list to run, from gen.py's: every structural mutant, and one swapped name per statement line drawn with seed 66."""
import json, random, sys
ms = [json.loads(l) for l in open(sys.argv[1])]
rng = random.Random(66); keep, swaps = [], {}
for m in ms:
    if m["kind"] == "compare":
        i = [x for x in ms if x["kind"] == "compare" and (x["file"], x["a"], x["b"]) == (m["file"], m["a"], m["b"])]
        # for an ordering keep the boundary form only; the negated form is a coarser break of the same comparison
        import ast
        def ops(t): return [type(o).__name__ for c in ast.walk(ast.parse(t, mode="eval")) if isinstance(c, ast.Compare) for o in c.ops]
        try: o, n = ops("(" + m["old"] + ")"), ops(m["new"])
        except SyntaxError: keep.append(m); continue
        neg = {("Lt","GtE"),("LtE","Gt"),("Gt","LtE"),("GtE","Lt")}
        if any(p in neg for p in zip(o, n)): continue
        keep.append(m)
    elif m["kind"] == "condition true": continue
    elif m["kind"] in ("swap name", "swap arguments"): swaps.setdefault((m["file"], m["line"]), []).append(m)
    else: keep.append(m)
for k in sorted(swaps): keep.append(rng.choice(swaps[k]))
keep.sort(key=lambda m: m["id"])
open(sys.argv[2], "w").write("".join(json.dumps(m) + "\n" for m in keep))
from collections import Counter
print(len(keep), Counter(m["kind"] for m in keep), Counter(m["file"].split("/")[-1] for m in keep))
