"""Finished cases.json + holidays.json -> the PIT loader's terms files. No prices, no network.

  python3 research/universe/cases/build_terms.py --out ~/alphacore-wt/terms-draft

A case gets all its records or none: a half-written case (a suspension without its payment) would let the
simulator value the name at 0 without stopping. What is left out goes to not_converted.csv with the reason.
"""
import argparse
import csv
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "backend"))
from experiments.pit.reader import read_purpose  # noqa: E402

FILES = ("actions", "cessations", "notices", "isin_links", "reviews", "confirmations")
ABSENT = (None, "not found", "not applicable", "DISPUTED")


class Open(Exception):
    pass


def value(case, name):
    return case["facts"].get(name, {}).get("value")


def need(case, name):
    got = value(case, name)
    if got in ABSENT:
        raise Open(f"{name}: {got or 'not found'}")
    return got


def source(*facts):
    """Every document a record was read from, with its hash."""
    return "; ".join(sorted({f"{x['url']} sha256 {x['sha256']}" for x in facts if x.get("sha256")}))


def record(case, names, **fields):
    fields["source"] = source(*(case["facts"][n] for n in names))
    if not fields["source"]:
        raise Open("no source document")
    return fields


def suspensions(case):
    """[{effective, source}]: the case's listed episodes, else its one documented suspension."""
    episodes = case.get("suspensions") or [case["facts"]]
    return [{"security": case["symbol"], "kind": "suspension", "effective": e["suspended_date"]["value"],
             "source": source(e["suspended_date"])}
            for e in episodes if e.get("suspended_date", {}).get("value") not in ABSENT]


def cessations(case):
    event, outcome = value(case, "event_type"), value(case, "holder_outcome")
    if event in ("no_cessation", "rename"):
        return []
    symbol, out = case["symbol"], suspensions(case)
    # legs a cessation record has no field for: writing the rest would look complete
    for name in ("entity_2", "additional_cash_per_share"):
        if value(case, name) not in ABSENT:
            raise Open(f"{name} is documented and no record can hold it")
    if not case.get("suspensions") and value(case, "suspended_date") in ("not found", "DISPUTED"):
        need(case, "suspended_date")
    # trading again ends a suspension for the loader, so weekly trading needs the later stop as well
    weekly = value(case, "trade_for_trade_end")
    if weekly not in ABSENT and weekly <= "2023-03-31" and not case.get("suspensions"):
        raise Open("traded weekly after the suspension; no document gives the date of the later stop")
    # A4 s10: nothing effective after 31 March 2023 counts, and the date held is often the delisting date
    # a plan cannot cancel before it is approved
    dated = [d for d in (value(case, "effective_date"), value(case, "plan_approved_date")) if d not in ABSENT]
    if outcome == "cancelled" and dated and max(dated) > "2023-03-31":
        return out
    if outcome in ("swap", "cash", "shares_and_cash"):
        cash = {}
        if outcome != "swap" or value(case, "cash_per_share") != "not applicable":
            cash = {"cash_per_share": need(case, "cash_per_share"), "cash_date": need(case, "cash_available_date")}
            if cash["cash_per_share"] <= 0:
                raise Open("cash_per_share: zero")
        used = ["effective_date", "terms_dated", *(["cash_per_share", "cash_available_date"] if cash else [])]
        fields = dict(security=symbol, kind="cash", effective=need(case, "effective_date"),
                      terms_dated=need(case, "terms_dated"), **cash)
        if outcome != "cash":
            used += ["swap_new_shares", "swap_old_shares", "shares_available_date"]
            fields.update(kind="swap" if outcome == "swap" else "reduction",
                          ratio=need(case, "swap_new_shares") / need(case, "swap_old_shares"),
                          share_date=need(case, "shares_available_date"))
        if outcome == "swap":
            used.append("acquirer_symbol")
            fields["acquirer"] = need(case, "acquirer_symbol")
        out.append(record(case, used, **fields))
    elif outcome == "cancelled":
        zero = {"cash_per_share": 0} if value(case, "cash_per_share") == 0 else {}
        out.append(record(case, ["effective_date", "holder_outcome", *(["cash_per_share"] if zero else [])],
                          security=symbol, kind="cancelled", effective=need(case, "effective_date"), **zero))
    elif outcome in ("continues", "none_documented"):
        # the equity is not replaced; a documented change in the holder's own share count is a reduction
        if (value(case, "swap_new_shares") not in ABSENT and value(case, "acquirer_symbol") in ABSENT):
            out.append(record(case, ["effective_date", "swap_new_shares", "swap_old_shares"],
                              security=symbol, kind="reduction", effective=need(case, "effective_date"),
                              ratio=need(case, "swap_new_shares") / need(case, "swap_old_shares")))
        if not out:
            need(case, "suspended_date")
        # a face value or share count the documents change must reach the loader by a record or an export row
        if (event == "capital_reduction" and not case.get("export_row")
                and not any(r["kind"] == "reduction" for r in out)):
            raise Open("capital reduction with no dated ratio and no export row that states it")
    else:
        raise Open(f"holder_outcome: {outcome or 'not found'}")
    return out


def carries(reading, facts):
    """Does the export row's own text already state what the documents state (A5 §4)?"""
    if reading.kind.value == "dividend":
        return reading.amount is not None and reading.amount == facts.get("dividend_per_share", {}).get("value")
    return reading.kind.value != "rights" or reading.issue_price is not None


def actions(case):
    """Typed records for an unclear action row, or none when the row reads correctly by itself."""
    readings = read_purpose(case["purpose"])
    if readings and all(carries(x, case["facts"]) for x in readings):
        return []
    events = str(need(case, "event_type")).split("+")
    if not set(events) <= {"dividend", "rights"}:
        raise Open(f"event_type: {value(case, 'event_type')}")
    documented = value(case, "ex_date")
    if documented not in ABSENT and documented != case["ex_date"]:
        raise Open(f"the documents give ex-date {documented}, the export row {case['ex_date']}")
    base = dict(symbol=case["symbol"], ex_date=case["ex_date"], row=case["purpose"])
    out = []
    if "dividend" in events:
        kind = need(case, "dividend_type")
        out.append(record(case, ["dividend_per_share", "dividend_type"], kind="dividend",
                          amount=need(case, "dividend_per_share"), component="" if kind == "unstated" else kind, **base))
    if "rights" in events:
        out.append(record(case, ["rights_new", "rights_held", "rights_issue_price"], kind="rights",
                          a=need(case, "rights_new"), b=need(case, "rights_held"),
                          issue_price=need(case, "rights_issue_price"), **base))
    return out


def build(cases, holidays):
    """({file name: bytes}, not_converted rows, {case id: "record" | "none" | "open"})."""
    records = {name: [] for name in FILES}
    refused, status = [], {}
    for case in cases:
        try:
            if case.get("open"):
                raise Open(case["open"])
            name, found = "cessations", []
            if case["list"] == 1:
                name, found = "actions", actions(case)
            elif case["list"] == 2:
                found = cessations(case)
            # list 3, schemes of a name that keeps trading: OPEN/P prices them (A5 §1), no record
        except Open as why:
            refused.append([case["id"], case["symbol"], str(why)])
            status[case["id"]] = "open"
            continue
        records[name] += found
        status[case["id"]] = "record" if found else "none"
    assert len(status) == len(cases), "two cases share an id"
    files = {f"{name}.jsonl": "".join(sorted(json.dumps(r, sort_keys=True) + "\n" for r in found)).encode()
             for name, found in records.items()}
    files["holidays.json"] = holidays
    return files, sorted(refused), status


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=HERE / "cases.json")
    parser.add_argument("--holidays", type=Path, default=HERE.parent / "holidays" / "holidays.json")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    files, refused, status = build(json.loads(args.cases.read_text()), args.holidays.read_bytes())
    out = args.out.expanduser()
    out.mkdir(parents=True, exist_ok=True)
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows([["id", "symbol", "reason"], *refused])
    for name, data in {**files, "not_converted.csv": text.getvalue().encode()}.items():
        (out / name).write_bytes(data)
    counts = {kind: sum(v == kind for v in status.values()) for kind in ("record", "none", "open")}
    print(f"{len(status)} cases: {counts['record']} with a record, {counts['none']} need none, {counts['open']} open")


if __name__ == "__main__":
    main()
