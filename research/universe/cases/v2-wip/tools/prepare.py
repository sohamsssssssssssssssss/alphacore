import json, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
old = {c["id"]: c for c in json.load(open(ROOT / "input/cases.json"))}
lst = {c["id"]: c for c in json.load(open(ROOT / "input/case_list.json"))}
ids = sorted(old); assert len(ids) == 147 and set(ids) == set(lst)
STD = {1: "event_type dividend_type dividend_per_share dividend_percent face_value record_date ex_date",
       2: "event_type announced_date effective_date holder_outcome trading_resumed suspended_date last_trade_date old_face_value cash_per_share cash_available_date acquirer acquirer_face_value swap_new_shares swap_old_shares record_date shares_available_date",
       3: "scheme_effect what_holder_got entity new_shares old_shares record_date effective_date ex_date"}
def readings(c): return [c.get(r) or {} for r in ("finder", "checker")]
def fields(c):
    f = STD[c["list"]].split()
    for r in readings(c): f += [k for k in (r.get("fields") or {}) if k not in f]
    return f
NEW = "effective_date record_date allotment_date listing_date cash_payment_date".split()
def all_fields(c):
    f = fields(c) + NEW + (["acquirer_symbol"] if c["list"] == 2 else [])
    return list(dict.fromkeys(f))
def urls(c): return sorted({s["url"] for r in readings(c) for s in r.get("sources") or [] if s.get("url")})
for n in range(0, 147, 10):
    b = f"B{n//10+1:02d}"
    json.dump([dict(lst[i], fields_to_find=all_fields(old[i]), lead_urls=urls(old[i])) for i in ids[n:n+10]],
              open(ROOT / f"batches/{b}.json", "w"), indent=1)
    print(b, ids[n], "..", ids[min(n+9, 146)])
json.dump(sorted({u for c in old.values() for u in urls(c)}), open(ROOT / "batches/lead_urls.json", "w"))
