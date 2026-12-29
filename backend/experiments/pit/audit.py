"""
Text-only audit of how export PURPOSE strings read (PIT Amendment 5). Opens action exports, their manifest,
index lists and the symbol-change file; loads no price. The loader's own record rules are applied, with a
placeholder price so that a factor function can only fail for a missing term or order.
  python -m experiments.pit.audit --exports nse-2013.csv ... --chain nse-2024.csv ... --manifest MANIFEST.json
      --lists indices_dataApr2013.zip ... --symbolchange symbolchange.csv --excluded
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import actions as ac
from . import identity as idn
from . import monthly_lists as ml
from . import reader
from .reader import Kind

GROUPS = ("readable", "table", "needs document", "decided in phase 1", "unreadable")
PLACEHOLDER = 1e12  # rupees: no real dividend, rights price or basis gap comes near it
WINDOW_END = ac.COVERAGE[1]


def _manifest(path, exports):
    """{export path: (from, to, retrieval date)} from the pit-universe manifest."""
    out = {}
    files = json.loads(path.read_text())["files"] if path else {}
    for export in exports:
        for name, entry in files.items():
            if export.as_posix().endswith(name):
                query = parse_qs(urlparse(entry["url"]).query)
                first, last = (datetime.strptime(query[k][0], "%d-%m-%Y").date() for k in ("from_date", "to_date"))
                out[export] = (first, last, date.fromisoformat(entry["retrieved_utc"][:10]))
    return out


def _day_reasons(payments, others, clash):
    """Why the terms of one (security, date) cannot be computed, from the simulator's own rules."""
    records = [a for a in [*others, *payments] if a.kind is not Kind.NO_EFFECT]
    if clash:
        return [clash]
    try:
        records = ac.resolve_records(records)
        if records:
            ac.combine(records, PLACEHOLDER, PLACEHOLDER)
    except ac.PitError as exc:
        return [exc.problem.detail]
    return []


def audit(exports, lists, chain=(), manifest=None, symbolchange=None, excluded=()):
    changes = idn.SymbolChanges(
        idn.read_symbol_changes(Path(symbolchange).read_text("utf-8-sig")) if symbolchange else ())
    symbols = set()
    for path in map(Path, lists):
        month = datetime.strptime(path.stem[-7:], "%b%Y")
        symbols |= set(ml.read_zip(path, month.year, month.month).symbols)
    exports, chain = list(map(Path, exports)), list(map(Path, chain))
    known = _manifest(Path(manifest) if manifest else None, exports + chain)
    spans = [(a, b) for a, b, _ in known.values()]
    read = {p: ac.read_action_export(p.read_text("utf-8-sig")) for p in exports + chain}
    every = [{**r, "source": p.name, "file": p.as_posix(), "retrieved": known[p][2] if p in known else None}
             for p, rows in read.items() for r in rows if r["ex_date"]]
    history = ac.RowHistory(every, changes)

    def key(symbol, on):
        return idn.untagged(idn.canonical(symbol, on, changes))

    wanted = {key(s, ac.COVERAGE[0]) for s in symbols}
    left_out = {key(s, ac.COVERAGE[0]) for s in excluded}
    out = {"rows": 0, "symbols": len(symbols), "types": Counter(), "groups": Counter(dict.fromkeys(GROUPS, 0)),
           "needs document": [], "unreadable": []}
    days, rows = {}, []  # (security, ex-date) -> {PURPOSE: (row, readings)}
    for r in (r for r in every if Path(r["source"]).name in {p.name for p in exports}):
        security = key(r["symbol"], r["ex_date"])
        if r["symbol"] not in symbols and security not in wanted:
            continue
        out["rows"] += 1
        readings = reader.read_purpose(r["purpose"])
        out["types"].update(["unreadable"] if readings is None else [x.kind.value for x in readings])
        rows.append((security, r))
        r["security"] = security
        days.setdefault((security, r["ex_date"]), {}).setdefault(r["purpose"], (r, readings))

    times = ac.occurrences([r for _, r in rows])
    reasons, records, faces, twice = {}, {}, [], []  # (security, ex-date) -> [why]
    for (security, on), purposes in days.items():
        others, payments = {}, []
        for purpose, (r, readings) in sorted(purposes.items()):
            mine = []
            for x in readings or ():
                action, log = ac.text_action(x, r, history, spans)
                faces += [log] if log else []
                mine.append((x, action))
            for x, action in ac.linked_reduction(mine):
                if x.kind is Kind.DIVIDEND:
                    payments += [((purpose, i), action) for i in range(times[security, on, purpose])]
                else:
                    others.setdefault(x, action)
        dividends, _, clash = ac.day_dividends(payments)
        twice += [{"symbol": security, "ex_date": on.isoformat(), "amount": v}
                  for a in dividends for v in a.listed_twice]
        reasons[security, on] = _day_reasons(dividends, list(others.values()), clash)
        records.setdefault(security, []).extend(a for a in [*others.values(), *dividends] if a.kind is not Kind.NO_EFFECT)
    for security, found in records.items():
        resolved = []
        for on in {a.ex_date for a in found}:
            try:
                resolved += ac.resolve_records([a for a in found if a.ex_date == on])
            except ac.PitError:
                pass  # already a reason for that day
        for problem in ac.moved_ex_dates(resolved)[1]:
            reasons[security, problem.on].append(f"same terms within 60 days (A3 §11): {problem.detail}")

    same_day = []
    for (security, on), purposes in sorted(days.items()):
        kinds = {x.kind for _, readings in purposes.values() for x in readings or ()}
        if (Kind.DIVIDEND in kinds and kinds & {Kind.SPLIT, Kind.BONUS, Kind.RIGHTS}
                and not kinds & {Kind.DEMERGER, Kind.DISTRIBUTION_IN_KIND}):
            same_day.append({"symbol": security, "ex_date": on.isoformat()})
    decided = {(x["symbol"], x["ex_date"]) for x in same_day + twice}
    for security, r in rows:
        on = r["ex_date"]
        why = list(dict.fromkeys(reasons.get((security, on), [])))
        if reader.read_purpose(r["purpose"]) is None:
            group = "unreadable"
        elif why:
            group = "needs document"
        elif (security, on.isoformat()) in decided:
            group = "decided in phase 1"
        else:
            group = "table" if r["purpose"] in reader.TABLE else "readable"
        out["groups"][group] += 1
        if group in out:
            tag = ("never eligible: excluded name" if security in left_out
                   else "after 31 March 2023" if on > WINDOW_END else None)
            out[group].append({"symbol": r["symbol"], "ex_date": on.isoformat(), "purpose": r["purpose"],
                               **({"reason": "; ".join(why)} if why else {}), **({"tag": tag} if tag else {})})
    for group in ("needs document", "unreadable"):
        out[group].sort(key=lambda r: (r["symbol"], r["ex_date"], r["purpose"]))
    out["same_day"], out["listed_twice"] = same_day, twice
    out["repeated_export_rows"] = [{"symbol": security, "kind": kind, "ex_dates": [a.isoformat(), b.isoformat()]}
                                   for security, found in sorted(records.items())
                                   for kind, a, b in ac.export_repeats(found)]
    out["face_values"] = faces
    out["types"], out["groups"] = dict(out["types"]), dict(out["groups"])
    return out


def render(result):
    faces = result["face_values"]
    lines = [f"symbols on the lists: {result['symbols']}; equity rows for them: {result['rows']}",
             "by type: " + ", ".join(f"{k} {v}" for k, v in sorted(result["types"].items())),
             "by group: " + ", ".join(f"{g} {result['groups'][g]}" for g in GROUPS),
             f"face values needed: {len(faces)}; not derivable: {sum(x['face_value'] is None for x in faces)}",
             f"same-day dividend + split/bonus/rights: {len(result['same_day'])}",
             f"one payment listed twice: {len(result['listed_twice'])}",
             f"repeated export rows within 60 days: {len(result['repeated_export_rows'])}"]
    for group in ("needs document", "unreadable"):
        lines.append(f"\n{group}:")
        lines += [f"  {r['symbol']} {r['ex_date']} {r['purpose']}" + (f"  [{r['reason']}]" if "reason" in r else "")
                  + (f"  ({r['tag']})" if "tag" in r else "") for r in result[group]]
    lines += ["\nface value not derivable:"] + [f"  {x['symbol']} {x['ex_date']} {x['row']}  [{x['why']}]"
                                              for x in faces if x["face_value"] is None]
    lines += ["\nsame day:"] + [f"  {r['symbol']} {r['ex_date']}" for r in result["same_day"]]
    lines += ["\nlisted twice:"] + [f"  {r['symbol']} {r['ex_date']} {r['amount']:g}" for r in result["listed_twice"]]
    lines += ["\nrepeated within 60 days:"] + [f"  {r['symbol']} {r['kind']} {' '.join(r['ex_dates'])}"
                                              for r in result["repeated_export_rows"]]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("--exports", type=Path, nargs="+", required=True, help="rows to audit")
    p.add_argument("--lists", type=Path, nargs="+", required=True)
    p.add_argument("--chain", type=Path, nargs="*", default=[], help="further exports, for split history only")
    p.add_argument("--manifest", type=Path, help="pit-universe MANIFEST.json, for retrieval dates")
    p.add_argument("--symbolchange", type=Path)
    p.add_argument("--excluded", action="store_true", help="mark the 49 excluded names and omitted lines")
    args = p.parse_args(argv)
    excluded = []
    if args.excluded:
        from . import simulator  # noqa: F401  (puts backend/ paths in place)
        from universe import UNIVERSE_49
        excluded = [*UNIVERSE_49, *idn.OMITTED_SYMBOLS]
    print(render(audit(args.exports, args.lists, args.chain, args.manifest, args.symbolchange, excluded)))


if __name__ == "__main__":
    main()
