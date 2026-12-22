"""
Text-only audit of how export PURPOSE strings read (PIT Amendment 5). Opens action exports and index lists;
loads no price and computes no factor.
  python -m experiments.pit.audit --exports nse-2013.csv ... --lists indices_dataApr2013.zip ...
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import actions as ac
from . import monthly_lists as ml
from . import reader
from .reader import Kind

GROUPS = ("readable", "table", "needs document", "unreadable")


def complete(x):
    """Does the text give every term the factor needs? (A premium or at-par price still needs a face value.)"""
    if x.kind is Kind.DIVIDEND:
        return x.amount is not None
    if x.kind is Kind.BONUS:
        return x.a is not None
    if x.kind is Kind.SPLIT:
        return x.old_shares is not None
    if x.kind is Kind.RIGHTS:
        return x.issue_price is not None
    return x.kind is not Kind.REDUCTION


def day_problem(readings):
    """
    Why one (symbol, ex-date) needs a typed record although each row reads on its own: the A2 §3 and A3 §3 rules
    across all its rows. None if it does not.
    """
    events = {r for r in readings if r.kind is not Kind.NO_EFFECT}
    if any(r.kind in (Kind.DEMERGER, Kind.DISTRIBUTION_IN_KIND) for r in events):
        return None  # OPEN/P covers the others (A3 §4)
    dividends = [r for r in events if r.kind is Kind.DIVIDEND]
    others = len(events) - len(dividends)
    if len(dividends) > 1:
        types = [r.component for r in dividends]
        if "" in types:
            return "several dividends and one has no stated type"
        if len(types) != len(set(types)):
            return "two dividends of one type with different amounts"
    if others and len(events) > 1:
        return "same-day events without a documented order"
    return None


def audit(exports, lists):
    symbols = set()
    for path in map(Path, lists):
        month = datetime.strptime(path.stem[-7:], "%b%Y")
        symbols |= set(ml.read_zip(path, month.year, month.month).symbols)
    out = {"rows": 0, "symbols": len(symbols), "types": Counter(), "groups": Counter(dict.fromkeys(GROUPS, 0)),
           "needs document": [], "unreadable": []}
    by_day, rows = {}, []  # (symbol, ex-date) -> readings; (row, group)
    for path in map(Path, exports):
        for r in ac.read_action_export(path.read_text("utf-8-sig")):
            if r["symbol"] not in symbols:
                continue
            out["rows"] += 1
            readings = reader.read_purpose(r["purpose"])
            if readings is None:
                group = "unreadable"
                out["types"]["unreadable"] += 1
            else:
                out["types"].update(x.kind.value for x in readings)
                by_day.setdefault((r["symbol"], r["ex_date"]), set()).update(readings)
                group = "table" if r["purpose"] in reader.TABLE else "readable"
            rows.append((r, group, readings))
    for r, group, readings in rows:
        found = by_day.get((r["symbol"], r["ex_date"]), ())
        # a distribution that day covers every companion's terms except a share-basis one (A3 §4)
        covered = any(x.kind in (Kind.DEMERGER, Kind.DISTRIBUTION_IN_KIND) for x in found)
        short = [x for x in readings or () if not complete(x)
                 and not (covered and x.kind in (Kind.DIVIDEND, Kind.RIGHTS))]
        reason = "a term is not in the text" if short else None
        if short:
            group = "needs document"
        day = day_problem(found)
        if day and group != "unreadable":
            group, reason = "needs document", "; ".join(filter(None, (reason, day)))
        out["groups"][group] += 1
        if group in out:
            out[group].append({"symbol": r["symbol"], "ex_date": r["ex_date"].isoformat(), "purpose": r["purpose"],
                               **({"reason": reason} if reason else {})})
    out["same_day_order_needed"] = [
        {"symbol": s, "ex_date": d.isoformat()} for (s, d), found in sorted(by_day.items())
        for kinds in [{x.kind for x in found}]
        if Kind.DIVIDEND in kinds and kinds & {Kind.SPLIT, Kind.BONUS}
        and not kinds & {Kind.DEMERGER, Kind.DISTRIBUTION_IN_KIND}]
    out["types"], out["groups"] = dict(out["types"]), dict(out["groups"])
    return out


def render(result):
    lines = [f"symbols on the lists: {result['symbols']}; equity rows for them: {result['rows']}",
             "by type: " + ", ".join(f"{k} {v}" for k, v in sorted(result["types"].items())),
             "by group: " + ", ".join(f"{g} {result['groups'][g]}" for g in GROUPS),
             f"same-day dividend + split/bonus needing a documented order: {len(result['same_day_order_needed'])}"]
    for group in GROUPS[2:]:
        lines += [f"\n{group}:"] + [f"  {r['symbol']} {r['ex_date']} {r['purpose']}" + (f"  [{r['reason']}]" if "reason" in r else "")
                                for r in result[group]]
    lines += ["\nsame day:"] + [f"  {r['symbol']} {r['ex_date']}" for r in result["same_day_order_needed"]]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("--exports", type=Path, nargs="+", required=True)
    p.add_argument("--lists", type=Path, nargs="+", required=True)
    args = p.parse_args(argv)
    print(render(audit(args.exports, args.lists)))


if __name__ == "__main__":
    main()
