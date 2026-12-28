"""New numbers of the aimed markets that differ: cash + new shares x what one new share is worth at the mark (MARK=368)."""
import json, collections
MARK=368; C=collections.Counter(); bad=[]
O=[json.loads(l) for l in open("old.aimed")]; N=[json.loads(l) for l in open("new.aimed")]
for o,n in zip(O,N):
    if o[2]==n[2]: continue
    i=n[3]; eff,back=i["eff"],i["back"]
    def close(d): # one share's close on session d
        if d<i["stop"]: return 100.
        if (i["one"] and d==eff) or (back is not None and d>=back): return i["px"]
        return 100. if d==i["early"] else None
    for j,(was,r) in enumerate(zip(o[2][1:],n[2][1:])):
        if r[0]!="ok" or was==r: continue
        lc=j%2==1
        if i["split"]: C["with a split, left to the suite"]+=1; continue
        dead=i["gone"] is not None
        later=next((close(d) for d in range(MARK,600) if close(d) is not None),None)
        final=close(MARK)
        if final is not None: share=final
        elif dead: share=0.
        elif later is not None: share=later
        elif lc: share=next(close(d) for d in range(MARK,0,-1) if close(d) is not None)
        else: share=0.
        v=i["cash"]+i["ratio"]*share; w=(.199,.4975)[j//2]; want=w*(v/100-1)
        ok=abs(r[1][2]-want)<2e-6
        C["agrees" if ok else "DIFFERS"]+=1
        if not ok: bad.append((n[1],j,i,"got",r[1][2],"want",round(want,5)))
print(C); [print(b) for b in bad[:14]]
