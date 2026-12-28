import json,collections
R={v:{(k,s):r for k,s,r,_ in map(json.loads,open(f"rev{v}.out"))} for v in("0","3","4","5","345")}
O={};N={};I={}
for f in("g12","g10","g","aimed"):
    for l in open("old."+f): k,s,r,i=json.loads(l); O[k,s]=r; I[k,s]=i
    for l in open("new."+f): k,s,r,_=json.loads(l); N[k,s]=r
D=[x for x in O if O[x]!=N[x]]; C=collections.Counter()
print("rerun equals new",all(R["0"][x]==N[x] for x in D),"| all three reverted equals old:",sum(R["345"][x]==O[x] for x in D),"of",len(D))
print([ (x,I[x]) for x in D if R["345"][x]!=O[x]][:5])
for x in D:
    by=[v for v in"345" if R[v][x]==O[x]]
    if not by: by=["mixed:"+"".join(v for v in"345" if R[v][x]!=N[x])]
    C["aimed" if x[0]=="aimed" else "general","+".join(by)]+=1
for k,v in sorted(C.items()): print(v,k)
