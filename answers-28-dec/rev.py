"""which answer explains each difference: revert that answer's code alone and see the old outcome come back"""
import sys, json, os, subprocess, importlib
R="/tmp/claude-0/s/945936323661/scratchpad/cmp"; P=R+"/rev/experiments/pit/simulator.py"
base=open("/home/user/alphacore/backend/experiments/pit/simulator.py").read()
def sub(t,a,b): assert t.count(a)==1,a; return t.replace(a,b)
V={"3":lambda t:sub(t,"        if record.acquirer != s:  # its own new shares are no purchase of its holder (A12, answer 3)\n            entered[record.acquirer] = day\n","        entered[record.acquirer] = day\n"),
   "4":lambda t:sub(t,'if any(c.kind == "swap" for c in records) and (ends','if False and (ends'),
   "5":lambda t:sub(t,"            if not self.first_close_is_ex(record, s):\n                return None","            if True:\n                return None")}
V["345"]=lambda t:V["5"](V["4"](V["3"](t))); V["0"]=lambda t:t
which=sys.argv[1]
os.makedirs(f"{R}/v{which}",exist_ok=True); subprocess.run(f"cp -r {R}/rev/. {R}/v{which}/",shell=True,check=True)
open(f"{R}/v{which}/experiments/pit/simulator.py","w").write(V[which](base)); os.chdir(f"{R}/v{which}")
src=open(R+"/mk.py").read().split("for seed in range(a, a + n):")
seeds=[(json.loads(o)[0],json.loads(o)[1]) for f in("g12","g10","g","aimed") for o,n in zip(open(f"{R}/old.{f}"),open(f"{R}/new.{f}")) if json.loads(o)[2]!=json.loads(n)[2]]
body="for kind, seed in SEEDS:"+src[1].split('print("done"')[0]
sys.argv=["mk","aimed","0","0",f"{R}/rev{which}.out"]
exec(compile(src[0]+"SEEDS="+repr(seeds)+"\n"+body,"mk","exec"),{"__name__":"x"})
