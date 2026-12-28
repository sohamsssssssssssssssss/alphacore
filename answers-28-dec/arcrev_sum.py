import json,collections,glob
L=lambda t:{s:r for g in sorted(glob.glob(t)) for s,r,_,_ in map(json.loads,open(g))}
O,N=L("old.arc[01]"),L("new.arc[01]"); R={w:L(f"arev{w}.out") for w in("123456",*"123456")}; D=[s for s in O if O[s]!=N[s]]
print("differ",len(D),"| with all six reverted equal to old:",sum(R["123456"][s]==O[s] for s in D))
C=collections.Counter(); K=collections.Counter()
for s in D:
    by="+".join(w for w in "123456" if R[w][s]!=N[s]); C[("number -> stop" if O[s][0]=="ok" else "other or more reasons for the stop"),by or "none alone"]+=1
for k,v in sorted(C.items()): print(v,k)
print([s for s in D if R["123456"][s]!=O[s]][:9],[s for s in D if all(R[w][s]==N[s] for w in "123456")][:9])
