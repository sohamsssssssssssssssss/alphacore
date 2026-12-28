"""archives: old against new, and which answer explains each difference"""
import json, collections, glob
L=lambda t:{s:(r,i,sp) for f in sorted(glob.glob(t+".arc[01]")) for s,r,i,sp in map(json.loads,open(f))}
O,N=L("old"),L("new"); X=sorted(set(O)&set(N)); D=[s for s in X if O[s][0]!=N[s][0]]; C=collections.Counter(); ex={}
print(len(X),"archives, same",len(X)-len(D),"differ",len(D), "| new outcomes",dict(collections.Counter(N[s][0][0] for s in X)))
def show(r): return r[0] if r[0]!="stop" else "stop"
for s in D:
    o,n=O[s][0],N[s][0]; A={tuple(x) for x in o[1]} if o[0]=="stop" else set(); B={tuple(x) for x in n[1]} if n[0]=="stop" else set()
    new=sorted({(a,d.split("->")[0][:0]+("in BZ only" if "in BZ only" in d else d[:48])) for a,_,d in B-A}); gone=sorted({(a,"in BZ only" if "in BZ only" in d else d[:48]) for a,_,d in A-B})
    k=(show(o)+" -> "+show(n),"new: "+str(new),"gone: "+str(gone)); C[k]+=1; ex.setdefault(k,[]).append(s)
for k,v in C.most_common(): print(v,*k,"| e.g.",ex[k][0],N[ex[k][0]][1:])
