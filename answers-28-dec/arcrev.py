"""archives: revert one answer at a time (and all) on every archive that differs"""
import sys, json, os, subprocess, glob, re
R="/tmp/claude-0/s/945936323661/scratchpad/cmp"; H="/home/user/alphacore/backend/experiments/pit/"; which=sys.argv[1]
def sub(t,a,b): assert t.count(a)==1,a; return t.replace(a,b)
old=open("/tmp/claude-0/s/945936323661/scratchpad/old5/backend/experiments/pit/loader.py").read()
oldh=old[old.index("    def holders(self, symbol):"):old.index("    def __call__(self, symbol, on):")]
def one(f): f["runner.py"]=sub(f["runner.py"],"        for found in d.only_bz:","        for found in ():")
def two(f):
    t=f["loader.py"]; f["loader.py"]=t[:t.index("    def holders(self, symbol):")]+oldh+"    def names(self, symbol):\n        return [symbol]\n\n"+t[t.index("    def __call__(self, symbol, on):"):]
def six(f): f["loader.py"]=sub(f["loader.py"],'if raw.get("kind") == "cancelled" and (raw.get("cash_per_share") or 0) > 0:','if False:')
def three(f): f["simulator.py"]=sub(f["simulator.py"],"        if record.acquirer != s:  # its own new shares","        if True:  # its own new shares")
def four(f): f["simulator.py"]=sub(f["simulator.py"],'if any(c.kind == "swap" for c in records) and (ends','if False and (ends')
def five(f): f["simulator.py"]=sub(f["simulator.py"],"            if not self.first_close_is_ex(record, s):","            if True:")
V={"1":one,"2":two,"3":three,"4":four,"5":five,"6":six}
f={n:open(H+n).read() for n in("runner.py","loader.py","simulator.py")}
for c in which: V[c](f)
D=f"{R}/a{which}"; os.makedirs(D,exist_ok=True); subprocess.run(f"cp -r {R}/rev/. {D}/; cp /home/user/alphacore/backend/tests/pit/*.py {D}/tests/pit/",shell=True,check=True)
for n,t in f.items(): open(f"{D}/experiments/pit/{n}","w").write(t)
os.chdir(D)
L=lambda t:{s:r for g in sorted(glob.glob(f"{R}/{t}.arc[01]")) for s,r,_,_ in map(json.loads,open(g))}
O,N=L("old"),L("new"); seeds=[s for s in O if s in N and O[s]!=N[s]]
src=open(R+"/arc.py").read().replace("for seed in range(a, a + n):","for seed in SEEDS:")
sys.argv=["arc","0","0",f"{R}/arev{which}.out"]; exec(compile("SEEDS="+repr(seeds)+"\n"+src,"arc","exec"),{"__name__":"x"})
