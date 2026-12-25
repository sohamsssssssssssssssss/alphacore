"""every (id, field) seen in override, referee, finder or checker facts must be in cases_v2.jsonl"""
import json, glob
R = {r["id"]: r["facts"] for r in map(json.loads, open("cases_v2.jsonl"))}
seen = set()
for p in glob.glob("out/override/*.jsonl") + glob.glob("out/referee/*.jsonl"):
    seen |= {(l["id"], l["field"]) for l in map(json.loads, open(p)) if l.get("field") not in (None, "share_event")}
for p in glob.glob("out/finder/*.jsonl") + glob.glob("out/checker/*.jsonl"):
    for c in map(json.loads, open(p)): seen |= {(c["id"], f) for f in c.get("facts") or {}}
lost = sorted((i, f) for i, f in seen if f not in R[i])
print("lost", len(lost), lost[:20])
