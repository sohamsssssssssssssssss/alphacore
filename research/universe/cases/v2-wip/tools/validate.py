"""validate.py out/finder/B01.jsonl : every cited URL is cached and the quote is on the cited page. Adds sha256 + retrieved_utc in place. Run with the venv python."""
import json, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from doc import text, ROOT
from fetch import key
man = {}
for l in open(ROOT / "sources/MANIFEST.jsonl"):
    r = json.loads(l); man[r["key"]] = r if r["status"] == 200 else man.get(r["key"], r)
norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower().replace("\\n", " "))

def items(c):
    yield from ((f"facts.{k}", v) for k, v in c.get("facts", {}).items())
    for k in ("terms_dated", "basis"):
        if isinstance(c.get(k), dict): yield k, c[k]
    for k in ("terms_documents", "events", "share_events"):
        yield from ((f"{k}[{i}]", v) for i, v in enumerate(c.get(k) or []))

def check(v):
    r = man.get(key(v["url"]))
    if not r: return "url not in cache"
    v["sha256"], v["retrieved_utc"] = r["sha256"], r["retrieved_utc"]
    if r["status"] != 200 or r.get("suspect"): return f"bad document status={r['status']}"
    q = norm(v.get("quote", ""))
    if not q: return "no quote"
    page = str(v.get("page", "1"))
    m = re.search(r"(\d+)$", page)
    pages = text(ROOT / r["file"], {int(m[1])} if m else None)
    return "" if any(q in norm(t) for t in pages.values()) else f"quote not on page {page}"

def main(path):
    path = pathlib.Path(path); out, bad, n, seen = [], [], 0, set()
    want = {c["id"]: c["fields_to_find"] for c in json.load(open(ROOT / f"batches/{path.stem}.json"))}
    for line in path.read_text().splitlines():
        if not line.strip(): continue
        c = json.loads(line); seen.add(c["id"])
        for f in want[c["id"]]:
            if f not in c.get("facts", {}): bad.append((c["id"], f, "field absent"))
        for name, v in items(c):
            val = str(v.get("value", "x")).lower()
            if val in ("not found", "not applicable") or not v.get("url"):
                if val not in ("not found", "not applicable", "none_documented"): bad.append((c["id"], name, "value without source"))
                continue
            n += 1; e = check(v); v["quote_verified"] = not e
            if e: bad.append((c["id"], name, e))
        out.append(json.dumps(c, ensure_ascii=False))
    path.write_text("\n".join(out) + "\n")
    for i in set(want) - seen: bad.append((i, "-", "case absent"))
    print(f"{path}: {len(seen)} cases, {n} cited facts, {len(bad)} problems")
    for b in bad: print("  ", *b)

if __name__ == "__main__": main(sys.argv[1])
