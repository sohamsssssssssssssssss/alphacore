"""build.py : merge finder + checker + referee (+ out/override/*.jsonl: consistency, hunters, auditor) into
cases_v2.jsonl, CHANGES.md, OPEN.md and summary.json. Batches without both readings and a referee file are skipped and listed."""
import collections, glob, json, pathlib, re, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from compare import norm, old_values
from fetch import key

def jl(p): return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []
man = {}
for r in jl(ROOT / "sources/MANIFEST.jsonl"):
    if r["status"] == 200 or r["key"] not in man: man[r["key"]] = r

def sourced(f):
    """attach sha256 / time from the manifest"""
    if f and f.get("url") and key(f["url"]) in man:
        r = man[key(f["url"])]; f.update(sha256=r["sha256"], retrieved_utc=r["retrieved_utc"], file=r["file"])
    return f

old = {c["id"]: c for c in json.load(open(ROOT / "input/cases.json"))}
TOP = ("terms_dated", "basis")
rows, changes, skipped = [], [], []
overrides = collections.defaultdict(dict)   # (id) -> field -> line ; later files win
for p in sorted(glob.glob(str(ROOT / "out/override/*.jsonl"))):
    for l in jl(pathlib.Path(p)): overrides[l["id"]][l["field"]] = dict(l, by=pathlib.Path(p).stem)

PLACED = collections.defaultdict(list)   # events with no ex-date, dated by effective/record date
for l in jl(ROOT / "out/placed.jsonl"): PLACED[l["id"]].append(l)
for n in range(1, 16):
    b = f"B{n:02d}"
    F = {c["id"]: c for c in jl(ROOT / f"out/finder/{b}.jsonl")}
    C = {c["id"]: c for c in jl(ROOT / f"out/checker/{b}.jsonl")}
    R = jl(ROOT / f"out/referee/{b}.jsonl")
    batch = json.load(open(ROOT / f"batches/{b}.json"))
    if len(F) < len(batch) or len(C) < len(batch) or not R: skipped.append(b); continue
    ref = {(l["id"], l["field"]): l for l in R if l["field"] != "share_event"}
    for case in batch:
        i = case["id"]; o = old_values(old[i]); facts = {}; refereed = set()
        base = case["fields_to_find"] + list(TOP)
        extra = sorted((set(F[i].get("facts") or {}) | set(C[i].get("facts") or {}) | set(overrides[i]) | {f for (j, f) in ref if j == i}) - set(base))
        for f in base + extra:
            a = (F[i].get(f) if f in TOP else F[i]["facts"].get(f)) or {"value": "not found"}
            c = (C[i].get(f) if f in TOP else C[i]["facts"].get(f)) or {"value": "not found"}
            x = overrides[i].get(f) or ref.get((i, f))
            if x:
                if x["verdict"] == "DISPUTED":
                    v = dict(value="DISPUTED", why=x.get("why"), readings=[sourced(dict(a)), sourced(dict(c))])
                else:
                    v = {k: x[k] for k in ("value", "url", "page", "quote", "why") if k in x}
                    if not x.get("equivalent") and norm(a.get("value")) != norm(c.get("value")): refereed.add(f)
                v["decided_by"] = x.get("by", "referee")
                if str(x.get("by", "")).startswith("2_hunters"): refereed.add(f); v["single_reading"] = True
            else:
                ha = f in (F[i].get("facts") or {}) or f in TOP; hc = f in (C[i].get("facts") or {}) or f in TOP
                if ha and hc and norm(a.get("value")) == norm(c.get("value")): v = dict(a, decided_by="finder = checker")
                elif ha and hc and {norm(a.get("value")), norm(c.get("value"))} <= {"NF", "NA"}:
                    v = dict(a, decided_by="finder; checker: " + str(c.get("value")))
                elif ha and hc:
                    v = dict(value="DISPUTED", why="not refereed; the two readings differ", readings=[sourced(dict(a)), sourced(dict(c))], decided_by="not refereed")
                else:
                    v = dict(a if ha else c, decided_by="finder only" if ha else "checker only", single_reading=True)
                    refereed.add(f)
            facts[f] = sourced(v)
        k = lambda e: (norm(e.get("symbol")), norm(e.get("type")), norm(e.get("ex_date"))) + (() if norm(e.get("ex_date")) != "NF" else (norm(e.get("company")),))
        ea = {k(e): e for e in F[i].get("share_events") or []}; eb = {k(e): e for e in C[i].get("share_events") or []}
        ev = {x: ea[x] for x in ea if x in eb}
        for l in R:
            if l["id"] == i and l["field"] == "share_event" and isinstance(l.get("value"), dict) and "DUPLICATE" not in str(l.get("why")):
                ev[k(l["value"])] = dict(l["value"], referee_note=l.get("why"))
        done = {(norm(e.get("company")), norm(e.get("type"))) for e in PLACED.get(i, [])}
        ev = {x: e for x, e in ev.items() if not (norm(e.get("ex_date")) == "NF" and (norm(e.get("company")), norm(e.get("type"))) in done)}
        for e in PLACED.get(i, []): ev[(norm(e.get("company")), norm(e.get("type")), norm(e.get("date")), "placed")] = e
        docs = {(d.get("url"), d.get("date")): d for d in (F[i].get("terms_documents") or []) + (C[i].get("terms_documents") or [])}
        events = {(e.get("date"), e.get("url")): e for e in (F[i].get("events") or []) + (C[i].get("events") or [])}

        orig = [f for f in o if f in facts]
        disputed = [f for f in orig if facts[f]["value"] == "DISPUTED"]
        missing = [f for f in orig if norm(facts[f]["value"]) == "NF"]
        status = "DISPUTED" if disputed else "NOT FOUND" if missing else "RESOLVED" if refereed & set(orig) else "CONFIRMED"
        for f in orig:
            new = facts[f]["value"]
            alias = (facts.get("acquirer_symbol") or {}).get("value")
            if norm(new) == norm(o[f]) or {norm(new), norm(o[f])} <= {"NF", "NA"}: continue
            if f == "acquirer" and norm(alias) == norm(o[f]): continue
            changes.append(dict(id=i, field=f, old=o[f], new=new, why=facts[f].get("why", "finder and checker both read the new value"),
                                url=facts[f].get("url"), page=facts[f].get("page"), quote=facts[f].get("quote")))
        rows.append(dict(id=i, list=case["list"], symbol=case["symbol"], company=case["company"],
                         status_before=old[i]["status"], status_after=status, disputed_fields=disputed, missing_fields=missing,
                         new_fields_not_found=[f for f in facts if f not in o and norm(facts[f]["value"]) == "NF"],
                         new_fields_disputed=[f for f in facts if f not in o and facts[f]["value"] == "DISPUTED"],
                         facts=facts, terms_documents=[sourced(d) for d in docs.values()], events=[sourced(e) for e in events.values()],
                         share_events=[sourced(e) for e in ev.values()], share_events_window=F[i].get("share_events_window"),
                         missing_line=[F[i].get("missing", ""), C[i].get("missing", "")], searched=sorted(set(map(str, (F[i].get("searched") or []) + (C[i].get("searched") or []))))))

DATE = re.compile(r"^\d{4}-\d\d-\d\d$")
def iso(s):
    s = str(s).strip()
    if DATE.match(s): return s
    m = re.match(r"^(\d{1,2})-([A-Za-z]{3})[a-z]*-(\d{4})$", s)
    if m: return f"{m[3]}-{'jan feb mar apr may jun jul aug sep oct nov dec'.split().index(m[2].lower())+1:02d}-{int(m[1]):02d}"
between, unknown, placed_between = [], [], []
for r in rows:
    val = lambda f: iso((r["facts"].get(f) or {}).get("value"))
    t = val("terms_dated")
    if not t: continue
    ends = [d for d in map(val, "effective_date allotment_date listing_date shares_available_date cash_payment_date cash_available_date".split()) if d]
    end = max(ends) if ends else None
    for e in r["share_events"]:
        x = iso(e.get("ex_date"))
        if not x and e.get("date_kind") and iso(e.get("date")) and end:
            if t <= iso(e["date"]) <= end: placed_between.append((r["id"], e.get("company"), e.get("type"), iso(e["date"]), e["date_kind"]))
            continue
        if not x or not end: unknown.append((r["id"], e.get("company"), e.get("type"), e.get("ex_date"), t, end))
        elif t <= x <= end: between.append((r["id"], e.get("company"), e.get("type"), x, t, end))

with open(ROOT / "cases_v2.jsonl", "w") as f:
    for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")
cell = lambda s: str(s).replace("|", "/").replace("\n", " ")
(ROOT / "CHANGES.md").write_text("# Values that differ from cases.json (origin/main c05b0b8)\n\n| case | field | old | new | why | source (page) |\n|---|---|---|---|---|---|\n" +
    "".join(f"| {c['id']} | {c['field']} | {cell(c['old'])} | {cell(c['new'])} | {cell(c['why'])} | {cell(c['url'])} ({c['page']}) |\n" for c in changes))
o = ["# Still missing or disputed, by category", ""]
for title, pick in [("Disputed (original fields)", "disputed_fields"), ("Not found (original fields)", "missing_fields"),
                    ("Not found (fields added in this pass)", "new_fields_not_found"), ("Disputed (fields added in this pass)", "new_fields_disputed")]:
    by = collections.defaultdict(list)
    for r in rows:
        for f in r[pick]: by[f].append(r["id"])
    o += [f"## {title}", ""] + [f"- **{f}** ({len(v)}): {', '.join(v)}" for f, v in sorted(by.items(), key=lambda x: -len(x[1]))] + [""]
o += ["## Found by a hunter only (one reading; audit before use)", ""] + [f"- {r['id']}: {f}" for r in rows for f, v in r["facts"].items() if v.get("single_reading")] + [""]
o += ["## Per case, in the readers' words", ""] + [f"- {r['id']}: {' // '.join(x for x in r['missing_line'] if x)}" for r in rows if any(r["missing_line"])]
o += ["", "## Share events with no ex-date or no delivery date (cannot be placed against terms_dated)", ""] + [f"- {' | '.join(map(str, u))}" for u in unknown]
(ROOT / "OPEN.md").write_text("\n".join(o) + "\n")
S = dict(cases=len(rows), batches_skipped=skipped, before=collections.Counter(r["status_before"] for r in rows),
         after=collections.Counter(r["status_after"] for r in rows),
         terms_dated=collections.Counter("found" if iso((r["facts"]["terms_dated"]).get("value")) else str(r["facts"]["terms_dated"].get("value")) for r in rows),
         changes=len(changes), events_between=between, placed_between=placed_between, events_unplaceable=len(unknown))
(ROOT / "summary.json").write_text(json.dumps(S, indent=1))
print(json.dumps({k: v for k, v in S.items() if k not in ("events_between", "placed_between")}), "between:", len(between))

aud = [a for p in sorted(glob.glob(str(ROOT / "out/audit/*.jsonl"))) for a in jl(pathlib.Path(p))]
na = ROOT / "tmp/audit/no_quote.json"
with open(ROOT / "OPEN.md", "a") as f:
    f.write("\n## Audit: errors and weak items (verdict on the value as it stood at audit time)\n\n" +
        "".join(f"- {a['result']}: {a['id']} {a['field']}: {cell(a.get('note'))}\n" for a in sorted(aud, key=lambda a: (a["result"], a["id"])) if a["result"] != "ok"))
    f.write("\n## Changes with no quote to reopen (not audited)\n\n" + "".join(f"- {' | '.join(map(str, x))}\n" for x in (json.loads(na.read_text()) if na.exists() else [])))
