"""hunter_input.py : batches/hunt/H1..Hn.json = not-found fields of cases in cases_v2.jsonl not already given to a hunter."""
import json, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
(ROOT / "batches/hunt").mkdir(exist_ok=True); (ROOT / "out/hunter").mkdir(exist_ok=True); (ROOT / "out/override").mkdir(exist_ok=True)
done = {c["id"] for p in (ROOT / "batches/hunt").glob("H*.json") for c in json.load(open(p))}
todo = []
for r in map(json.loads, (ROOT / "cases_v2.jsonl").read_text().splitlines()):
    nf = [f for f, v in r["facts"].items() if str(v.get("value")).lower() == "not found"
          and not (f == "basis" and str(r["facts"]["terms_dated"].get("value")).lower() == "not applicable")]
    if nf and r["id"] not in done:
        todo.append(dict(id=r["id"], company=r["company"], symbol=r["symbol"], not_found=nf, readers_notes=r["missing_line"],
                         places_already_searched=r["searched"]))
k = len(list((ROOT / "batches/hunt").glob("H*.json")))
for n in range(0, len(todo), 12):
    json.dump(todo[n:n + 12], open(ROOT / f"batches/hunt/H{k + n // 12 + 1}.json", "w"), indent=1)
    print(f"H{k + n // 12 + 1}", len(todo[n:n + 12]), "cases", sum(len(c["not_found"]) for c in todo[n:n + 12]), "fields")
