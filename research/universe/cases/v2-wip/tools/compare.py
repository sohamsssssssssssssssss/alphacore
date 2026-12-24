"""compare.py B01 -> out/referee/B01_in.json: fields where finder != checker, or their agreed value != old cases.json.
compare.py --selftest"""
import json, pathlib, re, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent

def norm(v):
    """None/absent/'not found' -> NF; 'not applicable' -> NA; numbers and strings canonical"""
    if v is None: return "NF"
    s = str(v).strip().casefold()
    if s in ("", "none", "not found", "null"): return "NF"
    if s == "not applicable": return "NA"
    try: return repr(float(s.replace(",", "")))
    except ValueError: return re.sub(r"[^a-z0-9]", "", s)

def old_values(c):
    """old effective values: resolution if any, else finder, else checker"""
    out = {}
    for r in ("checker", "finder"):
        for k, v in ((c.get(r) or {}).get("fields") or {}).items():
            out[k] = v.get("value") if isinstance(v, dict) else v
    for k, v in (c.get("resolutions") or {}).items():
        out[k] = v.get("value") if isinstance(v, dict) else v
    return out

def differs(field, a, b, other=None):
    x, y = norm(a), norm(b)
    if field == "acquirer" and other and norm(other) in (x, y) and "NF" not in (x, y): return False
    if {x, y} <= {"NF", "NA"}: return False
    return x != y

def selftest():
    assert norm(10) == norm("10.0") and norm(None) == norm("not found") and not differs("x", None, "not applicable")
    assert differs("x", "2017-06-30", "2017-07-01") and not differs("acquirer", "UPL", "UPL Limited", other="UPL")
    assert old_values({"finder": {"fields": {"a": {"value": 1}}}, "resolutions": {"a": {"value": 2}}}) == {"a": 2}
    print("selftest ok")

def load(stage, b): return {c["id"]: c for c in map(json.loads, (ROOT / f"out/{stage}/{b}.jsonl").read_text().splitlines())}

def main(b):
    old = {c["id"]: c for c in json.load(open(ROOT / "input/cases.json"))}
    F, C = load("finder", b), load("checker", b)
    out, n = [], 0
    for case in json.load(open(ROOT / f"batches/{b}.json")):
        i = case["id"]; o = old_values(old[i]); diffs = []
        for f in case["fields_to_find"] + ["terms_dated", "basis"]:
            get = lambda R: (R[i].get(f) if f in ("terms_dated", "basis") else R[i]["facts"].get(f)) or {"value": None}
            a, c = get(F), get(C)
            sym = R_sym = (F[i]["facts"].get("acquirer_symbol") or {}).get("value")
            fc = differs(f, a.get("value"), c.get("value"), sym)
            # old value shown only for fields cases.json actually has
            od = f in o and (differs(f, a.get("value"), o[f], sym) or differs(f, c.get("value"), o[f], sym))
            if f == "basis": fc = norm(a.get("value")) != "NF" or norm(c.get("value")) != "NF"
            if fc or od:
                diffs.append(dict(field=f, reading_A=a, reading_B=c, **({"reading_C": o[f]} if f in o else {})))
        key = lambda e: (norm(e.get("symbol")), norm(e.get("type")), norm(e.get("ex_date")))
        ea = {key(e): e for e in F[i].get("share_events") or []}; eb = {key(e): e for e in C[i].get("share_events") or []}
        ev = [e for k, e in ea.items() if k not in eb] + [e for k, e in eb.items() if k not in ea]
        if diffs or ev:
            out.append(dict(id=i, company=case["company"], symbol=case["symbol"], differences=diffs, share_events_listed_by_only_one=ev)); n += len(diffs) + len(ev)
    json.dump(out, open(ROOT / f"out/referee/{b}_in.json", "w"), indent=1, ensure_ascii=False)
    print(b, len(out), "cases,", n, "items for the referee")

if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else main(sys.argv[1])
