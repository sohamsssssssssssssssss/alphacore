"""audit_input.py : tmp/audit/A1..A3.jsonl = every changed value (from build's rules) + 40 random other facts. No old values."""
import json, pathlib, random, re, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
rows = {r["id"]: r for r in map(json.loads, (ROOT / "cases_v2.jsonl").read_text().splitlines())}
changed = [tuple(x.strip() for x in l.split("|")[1:3]) for l in (ROOT / "CHANGES.md").read_text().splitlines() if l.startswith("| L")]
pool = sorted((i, f) for i, r in rows.items() for f, v in r["facts"].items() if v.get("quote") and (i, f) not in set(changed))
pick = random.Random(17).sample(pool, 40)
items, absent = [], []
for why_in, keys in (("changed", changed), ("random", pick)):
    for i, f in keys:
        v = rows[i]["facts"][f]
        d = {k: v[k] for k in ("value", "url", "page", "quote", "why", "readings") if k in v}
        if not d.get("quote") and d.get("value") != "DISPUTED": absent.append([i, f, d.get("value")]); continue
        items.append(dict(id=i, field=f, company=rows[i]["company"], set=why_in, **d))
assert all(c in rows for c, _ in changed) and len(pick) == 40
out = ROOT / "tmp/audit"; out.mkdir(exist_ok=True)
items.sort(key=lambda x: (x["id"], x["field"]))
ids = sorted({x["id"] for x in items})
for n in range(3):
    part = set(ids[n * len(ids) // 3:(n + 1) * len(ids) // 3])
    sel = [x for x in items if x["id"] in part]
    (out / f"A{n+1}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in sel))
    print(f"A{n+1}", len(sel))
(out / "no_quote.json").write_text(json.dumps(absent))
print("changed", len(changed), "random", len(pick), "no quote to open", len(absent))
