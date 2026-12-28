import sys; from fsim import *
import fsim
I={d:i for i,d in enumerate(S)}
def nm(d): 
    i=I.get(d); 
    for n,v in (("MARK",MARK),("E3",E3),("W",W),("E2",E2),("E1",E1)):
        if i is not None and i>=v: return f"{n}+{i-v}"
    return f"S{i}"
for a in sys.argv[1:]:
    i,s=map(int,a.split(":")); m,d=make(s)
    print("==",i,s,"stop",nm(S[d["stop"]]),"gap",d["gap"],"after",d["after"],"blips",[nm(S[b]) for b in d["blips"]],"ACQ from",d["begin"],"hole",d["hole"],"link",{k:[nm(x) for x in v] for k,v in d["link"].items()},"acts",[(nm(S[0])) for _ in d["acts"]])
    for r in d["recs"]: print("  ",r.kind,{k:(nm(v) if hasattr(v,"year") else v) for k,v in vars(r).items() if v not in(None,"",(),0.0) and k not in("security","source","kind")})
    for x,y in zip(run(O,m),run(mod(i),m)):
        if x!=y: print("   O",str(x).replace('datetime.date','')[:420],"\n   M",str(y).replace('datetime.date','')[:420])
