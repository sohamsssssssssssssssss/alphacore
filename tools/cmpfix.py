import sys, types
s = open("fsimC.py").read().split('if __name__ == "__main__":')[0].replace("assert old == src", "src_new, src = src, old")
exec(s)
def build(text, n):
    x = types.ModuleType(f"experiments.pit.{n}"); x.__package__ = "experiments.pit"; x.__file__ = "x"; sys.modules[x.__name__] = x
    exec(compile(text, "x", "exec"), x.__dict__); return x
N, P = build(src_new, "simN"), build(old, "simP"); n = d = odd = 0; ab = 0
for seed in range(int(sys.argv[1]), int(sys.argv[1]) + int(sys.argv[2])):
    m, info = make(seed); a, b = run(P, m), run(N, m); n += 1; ab += any(x[:1] == ("ABORT",) for x in b)
    if a != b:
        d += 1; recs = info["recs"]
        red = [i for i in range(len(S)) for c in recs if c.kind == "reduction" and c.cash_per_share and c.effective == S[i]]; can = [i for i in range(len(S)) for c in recs if (c.kind == "cancelled" or c.kind == "reduction" and not c.cash_per_share and not c.ratio) and c.effective == S[i]]
        ok = any(r > MARK and c > r for r in red for c in can); odd += not ok
        if d <= 4 or not ok: print(seed, "expected kind" if ok else "ODD", red, can, MARK, [x for x in zip(a, b) if x[0] != x[1] and x[0][:1] != ("SCOPE",)][:2])
print("markets", n, "stopped", ab, "differ", d, "outside the fixed case", odd)
