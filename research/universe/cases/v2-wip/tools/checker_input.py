"""checker_input.py B01 : case, fields and document URLs only (no values, quotes or pages)."""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
b = sys.argv[1]
found = {c["id"]: c for c in map(json.loads, (ROOT / f"out/finder/{b}.jsonl").read_text().splitlines())}
def urls(x):
    if isinstance(x, dict):
        if x.get("url"): yield x["url"]
        for v in x.values(): yield from urls(v)
    elif isinstance(x, list):
        for v in x: yield from urls(v)
out = []
for c in json.load(open(ROOT / f"batches/{b}.json")):
    d = sorted(set(c.pop("lead_urls")) | set(urls(found.get(c["id"], {}))))
    out.append(dict(c, documents=d))
(ROOT / "batches/check").mkdir(exist_ok=True)
json.dump(out, open(ROOT / f"batches/check/{b}.json", "w"), indent=1)
print(b, sum(len(c["documents"]) for c in out), "document links")
