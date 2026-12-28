import json, collections
MARK=368; E3=347
C=collections.Counter(); ex={}
def sig(o,n): # change of outcomes headline benchmark
    return "->".join(("number" if x[0]=="ok" else x[0]+" "+"/".join(sorted({a for a,_ in x[1]}))) if x[0]!="crash" else "crash" for x in (o,n))
for fam in ("g12","g10","g","aimed"):
    O=[json.loads(l) for l in open("old."+fam)]; N=[json.loads(l) for l in open("new."+fam)]; assert [x[1] for x in O]==[x[1] for x in N]
    same=0; assert not [x for x in N if any(r[0]=="crash" for r in x[2])],[x for x in N if any(r[0]=="crash" for r in x[2])][:2]
    for o,n in zip(O,N):
        assert o[3]==n[3]
        if o[2]==n[2]: same+=1; continue
        lc = (o[2][2],o[2][4])!=(n[2][2],n[2][4])
        k=(fam if fam=="aimed" else "general", o[3]["kind"] if fam=="aimed" else "+".join(sorted({a for a,_ in o[3]["kind"] if a in("cancel","swap","cash","ownred")})), sig(o[2][1],n[2][1]), "lastclose differs" if lc else "")
        C[k]+=1; ex.setdefault(k,[]).append((n[1],o[3],o[2][1],n[2][1]))
    print(fam,len(O),"same",same,"differ",len(O)-same)
for k,v in sorted(C.items()): print(v,k,str(ex[k][0])[:330])
json.dump([[k,v] for k,v in ex.items()],open("ex.json","w"))
