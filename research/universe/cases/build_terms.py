"""Finished cases.json + holidays.json -> the PIT loader's terms files. No prices, no network.

  python3 research/universe/cases/build_terms.py --out ~/alphacore-wt/terms-draft

A case gets all its records or none: a half-written case (a suspension without its payment) would let the
simulator value the name at 0 without stopping. What is left out goes to not_converted.csv with the reason.
"""
import argparse
import csv
import io
import json
import operator
import re
import sys
from datetime import date
from decimal import Decimal
from fractions import Fraction
from math import isfinite
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "backend"))
from experiments.pit.aborts import PitAbort  # noqa: E402
from experiments.pit.identity import CAPITAL_EVENTS  # noqa: E402
from experiments.pit.loader import read_parts  # noqa: E402
from experiments.pit.actions import Action, unnamed  # noqa: E402
from experiments.pit.reader import Kind, read_all, read_purpose  # noqa: E402

FILES = ("actions", "cessations", "notices", "isin_links", "reviews", "confirmations", "open_cases")
ABSENT = (None, "not found", "not applicable", "DISPUTED")


class Open(Exception):
    pass


CASE_KEYS = set("""company disputed_fields events ex_date excluded_49 export_row facts id list list_symbols
missing_fields on_lists open purpose share_events status suspensions symbol terms_documents parts computed no_effect
isin_links first_admission""".split())
FACT_KEYS = set("""value url page quote sha256 retrieved_utc quote_verified decided_by file document date date_basis
readings why single_reading verified_by part""".split())
FIELDS = set("""
acquirer acquirer_face_value acquirer_face_value_change acquirer_symbol additional_cash_per_share
aggregate_exit_price_rs_crore allotment_date allotment_date_2 announced_date basis cash_available_date
cash_payment_date cash_per_share default_option demerger_entity demerger_new_shares demerger_old_shares
dividend_per_share dividend_percent dividend_share_basis dividend_type effective_date entity entity_2 entity_3
event_type ex_date exchange_offer_per_resulting_shares exchange_offer_wipro_shares face_value
first_suspended_date first_suspension_revoked_date holder_outcome last_trade_date listed_on_retrieval_date
listing_date listing_date_2 new_face_value new_shares new_shares_2 new_shares_3 old_face_value old_shares
old_shares_2 old_shares_3 other_ex_date plan_approved_date preference_alternative record_date resumed_date
retained_percent_of_capital_value rights_held rights_issue_price rights_new rights_premium same_dividend
scheme_effect shares_available_date suspended_date swap_new_shares swap_old_shares terms_dated
trade_for_trade_end trading_resumed what_holder_got
offer_paid_by withdrawn_date holders_get_nothing basis_confirmed count_unchanged open_from
""".split())
NUMBERS = set("""
acquirer_face_value additional_cash_per_share aggregate_exit_price_rs_crore cash_per_share demerger_new_shares
demerger_old_shares dividend_per_share dividend_percent exchange_offer_per_resulting_shares
exchange_offer_wipro_shares face_value new_face_value new_shares new_shares_2 new_shares_3 old_face_value
old_shares old_shares_2 old_shares_3 retained_percent_of_capital_value rights_held rights_issue_price
rights_new rights_premium swap_new_shares swap_old_shares
amount units
""".split())
DATES = {k for k in FIELDS if ("_date" in k and k != "listed_on_retrieval_date")} | {
    "terms_dated", "trade_for_trade_end", "open_from", "offer_paid_by", "paid", "row_ex_date"}
OPS = {"add": ("+", operator.add), "subtract": ("-", operator.sub),
       "multiply": ("*", operator.mul), "divide": ("/", operator.truediv)}
FORMS = {"cash": ("amount", "paid"), "security": ("units", "isin", "series"),
         "dividend": ("amount", "paid", "ex_date"), "redemption": ("amount", "paid")}


def check_keys(obj, allowed, path):
    if not isinstance(obj, dict):
        raise ValueError(f"{path}: expected object")
    if "verified_by" in obj and "verified_by" in allowed and obj["verified_by"] not in ("text", "page image"):
        raise ValueError(f"{path}.verified_by invalid")
    extra = obj.keys() - set(allowed)
    if extra:
        raise ValueError(f"{path}: unknown field {min(extra)}")


def check_value(key, v, path):
    if key in DATES:
        try:
            if date.fromisoformat(v).isoformat() != v:
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError(f"{path}: invalid date {v}") from None
    elif key in NUMBERS:
        if type(v) not in (int, float) or not isfinite(v) or v < 0 or (key in {
                "units", "swap_old_shares", "rights_held"} and v == 0):
            raise ValueError(f"{path}: invalid amount {v}")
    elif not isinstance(v, str) or not v.strip():
        raise ValueError(f"{path}: expected text")


def check_fact(key, fact, path):
    check_keys(fact, FACT_KEYS, path)
    for i, reading in enumerate(fact.get("readings", [])):
        check_fact(key, reading, f"{path}.readings[{i}]")
    if "date" in fact and fact["date"] not in ABSENT:
        check_value("ex_date", fact["date"], f"{path}.date")
    if "quote_verified" in fact and fact["quote_verified"] is not True:
        raise ValueError(f"{path}.quote_verified must be true")
    if "part" in fact:
        check_value("part", fact["part"], path)
    if key == "holder_outcome" and fact.get("value") == "none_documented" and not fact.get("quote"):
        return
    if fact.get("value") in ABSENT:
        return
    check_value(key, fact["value"], path)
    if fact.get("quote_verified") is not True:
        raise ValueError(f"{path}.quote_verified must be true")
    for attr in ("url", "sha256"):
        if not isinstance(fact.get(attr), str) or not fact[attr].strip():
            raise ValueError(f"{path}.{attr} missing")


def check_part(item, path, payment=False):
    kind = item.get("type") if isinstance(item, dict) else None
    if kind not in (("dividend", "redemption") if payment else ("security", "cash")):
        raise ValueError(f"{path}.type invalid")
    check_keys(item, {"type", *FORMS[kind]} | ({"payments"} if kind == "security" else set()), path)
    for k in FORMS[kind]:
        if k in item:
            check_fact(k, item[k], f"{path}.{k}")
    if not isinstance(item.get("payments", []), list):
        raise ValueError(f"{path}.payments: expected list")
    for i, child in enumerate(item.get("payments", [])):
        check_part(child, f"{path}.payments[{i}]", True)


def integers(quote):
    return {int(x) for x in re.findall(r"\d+", quote.replace(",", ""))}


def dated_in(day, quote):
    """Does the quote give this date in words, as in "January 22, 2019" or "15th September, 2015"?"""
    d = date.fromisoformat(day)
    return bool(re.search(rf"\b(0?{d.day}(st|nd|rd|th)? {d:%B}|{d:%B} 0?{d.day}(st|nd|rd|th)?),? {d.year}\b", quote, re.I))


def circular(fact):
    """An NSE circular. shortcut: BSE notices do not count, add them if a case rests on one."""
    return bool(re.match(r"https://(nse)?archives\.nseindia\.(in|com)/content/circulars/", fact["url"]))


def evidence(path, obj, keys, needed=()):
    """Each key is a documented fact with its own quote and page, and the quote states the value (A13, 3)."""
    check_keys(obj, keys, path)
    for k in needed:
        if k not in obj:
            raise ValueError(f"{path}.{k} missing")
    for k, fact in obj.items():
        where, kind = f"{path}.{k}", keys[k]
        check_fact("effective_date" if kind == "date" else k, {**fact, "value": "count"} if kind == "count" else fact, where)
        v, quote = fact.get("value"), fact.get("quote")
        if v in ABSENT or not isinstance(quote, str) or not str(fact.get("page") or "").strip():
            raise ValueError(f"{where} needs a value, a quote and a page")
        said = {"isin": lambda: re.fullmatch(r"INE[0-9A-Z]{9}", v) and v in quote, "date": lambda: dated_in(v, quote),
                "count": lambda: type(v) is int and v > 0 and v in integers(quote), "name": lambda: v.lower() in quote.lower(),
                "kind": lambda: v in CAPITAL_EVENTS and v.replace("_", " ") in quote.lower(), "text": lambda: True}[kind]
        if not said():
            raise ValueError(f"{where}: the quote does not state {v}")


COUNTS = {"before": "count", "step_before": "count", "step_after": "count", "after": "count"}
HOLDER = {"holder": "name", "shares": "count"}


def check_link(x, path):
    part_a = {"old": "isin", "new": "isin", "effective": "date", "kind": "kind"}
    check_keys(x, {*part_a, "count"}, path)
    evidence(path, {k: v for k, v in x.items() if k != "count"}, part_a, part_a)
    if x["old"]["value"] == x["new"]["value"]:
        raise ValueError(f"{path}: the ISIN does not change")
    count = x.get("count", {})
    check_keys(count, {*COUNTS, "cancelled"}, f"{path}.count")
    evidence(f"{path}.count", {k: v for k, v in count.items() if k != "cancelled"}, COUNTS)
    if not isinstance(count.get("cancelled", []), list):
        raise ValueError(f"{path}.count.cancelled: expected list")
    for i, one in enumerate(count.get("cancelled", [])):
        evidence(f"{path}.count.cancelled[{i}]", one, HOLDER)


def unchanged(x):
    """The words for `count_unchanged`, or Open with the part of Amendment 13, point 3 that is not shown."""
    count = x.get("count", {})
    if not {"step_before", "step_after"} <= count.keys() or count["step_before"]["value"] != count["step_after"]["value"]:
        raise Open("part b: the count before and after the step")
    for one in count.get("cancelled", [{}]):
        who = one.get("holder", {}).get("quote", "").lower()
        if (not one.keys() >= HOLDER.keys() or not circular(one["shares"])
                or one["shares"]["value"] not in integers(who) or re.search(r"\bpublic\b|\bnon.promoter", who)
                or not re.search(r"\bpromoter|\bgroup compan", who)):
            raise Open("part c: cancelled shares of a named group entity, not of public holders")
    if not {"before", "after"} <= count.keys():
        raise Open("part d: the counts before and after")
    before, after, gone = count["before"], count["after"], count["cancelled"]
    for fact, isin in ((before, x["old"]), (after, x["new"])):
        if not circular(fact) or isin["value"] not in fact["quote"]:
            raise Open("part d: a count the exchange lists under the ISIN")
    if before["value"] != count["step_before"]["value"]:
        raise Open("part b: the step starts from another count than the exchange lists")
    shares = [one["shares"]["value"] for one in gone]
    if before["value"] - sum(shares) != after["value"]:
        raise Open("part d: the counts do not add up")
    used = [before, after, count["step_before"], count["step_after"], *(f for one in gone for f in one.values())]
    return (f"combined reading (A13, 3): {before['value']} shares before and after the step; "
            f"{' - '.join(map(str, [before['value'], *shares]))} = {after['value']} listed after the cancellation of shares of "
            f"{', '.join(one['holder']['value'] for one in gone)} ({source(*used)})")


def links(case):
    """(isin_links records, why a share count is not cleared)."""
    out, left = [], []
    for x in case.get("isin_links", []):
        row = {k: x[k]["value"] for k in ("old", "new", "effective", "kind")}
        row.update(continuing=True, source=source(*(x[k] for k in ("old", "new", "effective", "kind"))))
        try:
            row["count_unchanged"] = unchanged(x)
        except Open as why:
            left.append([case["id"], case["symbol"], f"ISIN link {row['new']}, share count not cleared: {why}"])
        out.append(row)
    return out, left


def check_first_admission(c):
    """
    The listing date is the company's first: the exchange admitted all the shares it has, numbered from 1, and the
    company says that it was not listed before. The whole capital alone also fits a company that comes back.
    """
    x, path = c["first_admission"], "first_admission"
    keys = {"date": "date", "circular": "count", "capital": "count", "status": "text"}
    evidence(path, x, keys, keys)
    day, admitted, capital, status = (x[k] for k in keys)
    n, text, words = admitted["value"], admitted["quote"].replace(",", ""), status["quote"].lower()
    if not (circular(admitted) and day["url"] == admitted["url"] and day["sha256"] == admitted["sha256"]):
        raise ValueError(f"{path}: the date and the count need one exchange circular")
    if day["value"] != value(c, "listing_date") or str(value(c, "acquirer_symbol")) not in text.split():
        raise ValueError(f"{path}: another date or symbol")
    if capital["value"] != n or "paid up capital" not in capital["quote"].lower() or not re.search(rf"\b1 to {n}\b", text, re.I):
        raise ValueError(f"{path}: not the whole share capital")
    if (status["value"] != "first listed" or "was an unlisted" not in words or "became listed" not in words
            or not dated_in(day["value"], status["quote"])):
        raise ValueError(f"{path}: the company does not say that it was unlisted before")


def validate(c):
    check_keys(c, CASE_KEYS, "case")
    for key in ("id", "symbol"):
        check_value(key, c.get(key), key)
    if type(c["list"]) is not int or c["list"] not in (1, 2, 3):
        raise ValueError("list must be 1, 2 or 3")
    if c.get("open"):
        check_value("open", c["open"], "open")
    if "ex_date" in c:
        check_value("ex_date", c["ex_date"], "ex_date")
    for name in ("parts", "no_effect", "computed", "suspensions", "events", "share_events", "terms_documents",
                 "isin_links"):
        if not isinstance(c.get(name, []), list):
            raise ValueError(f"{name}: expected list")
    for name, allowed in [("events", {"event"}), ("terms_documents", {"document"}),
                          ("share_events", set("company symbol type ex_date id date_kind verdict referee_note field".split()))]:
        for i, obj in enumerate(c.get(name, [])):
            path = f"{name}[{i}]"
            check_keys(obj, allowed | set("date url page quote sha256 retrieved_utc quote_verified verified_by file".split()), path)
            if obj.get("quote_verified", True) is not True:
                raise ValueError(f"{path}.quote_verified must be true")
            for k in ("date", "ex_date"):
                if k in obj and obj[k] not in ABSENT:
                    check_value("ex_date", obj[k], f"{path}.{k}")
    check_keys(c["facts"], FIELDS, "facts")
    for k, fact in c["facts"].items():
        check_fact(k, fact, k)
    for i, episode in enumerate(c.get("suspensions", [])):
        check_keys(episode, ("suspended_date", "resumed_date"), f"suspensions[{i}]")
        for k, fact in episode.items():
            check_fact(k, fact, f"suspensions[{i}].{k}")
    if c.get("parts") and (c["list"] != 2 or value(c, "holder_outcome") not in ("swap", "cash")):
        raise ValueError("parts need a swap or cash record")
    for i, item in enumerate(c.get("parts", [])):
        check_part(item, f"parts[{i}]")
    if c.get("no_effect") and c["list"] != 1:
        raise ValueError("no_effect requires a dividend row")
    for row in c.get("no_effect", []):
        check_keys(row, ("row_ex_date", "row_purpose", "reason", "fact"), "no_effect")
        if "row_ex_date" in row:
            check_value("row_ex_date", row["row_ex_date"], "no_effect.row_ex_date")
        for key in ("row_purpose", "reason"):
            if key in row:
                check_value(key, row[key], f"no_effect.{key}")
        if "fact" in row:
            check_fact("fact", row["fact"], "no_effect.fact")
    for i, x in enumerate(c.get("isin_links", [])):
        check_link(x, f"isin_links[{i}]")
    if "first_admission" in c:
        check_first_admission(c)
    seen = set()
    for calc in c.get("computed", []):
        check_keys(calc, ("field", "op", "result", "inputs"), "computed")
        key = calc.get("field")
        if key not in NUMBERS & FIELDS or key in seen:
            raise ValueError(f"computed.field invalid or repeated: {key}")
        seen.add(key)
        if calc.get("op") not in OPS:
            raise ValueError(f"computed.{key}.op invalid")
        if "result" in calc:
            check_value(key, calc["result"], f"computed.{key}.result")
        if not isinstance(calc.get("inputs", []), list):
            raise ValueError(f"computed.{key}.inputs: expected list")
        for i, fact in enumerate(calc.get("inputs", [])):
            check_fact("amount", fact, f"computed.{key}.inputs[{i}]")


def computed(c):
    facts = c["facts"].copy()
    for calc in c.get("computed", []):
        key, inputs = calc["field"], calc.get("inputs", [])
        if len(inputs) != 2 or any(x.get("value") in ABSENT for x in inputs) or "result" not in calc:
            raise Open(f"{key} needs a result and two documented figures")
        a, b = (x["value"] for x in inputs)
        sign, operation = OPS[calc["op"]]
        result = calc["result"]
        if sign == "/" and b == 0:
            raise ValueError(f"{key}: division by zero")
        if (operation(Fraction(str(a)), Fraction(str(b))) != Fraction(str(result))
                or value(c, key) not in (*ABSENT, result)):
            raise ValueError(f"{key}: inconsistent result")
        facts[key] = dict(value=result, calculation=f"{a} {sign} {b} = {result} ({source(*inputs)})")
    return {**c, "facts": facts}


def part(item):
    kind = item["type"]
    fields = {key: need({"facts": item}, key) for key in FORMS[kind]}
    out = dict(type=kind, source=source(*(item[k] for k in fields)), **fields)
    if kind == "security":
        if "payments" not in item:
            raise Open("payment list for the second security")
        out["payments"] = [part(x) for x in item["payments"]]
    return out


def value(case, name):
    return case["facts"].get(name, {}).get("value")


def need(case, name):
    got = value(case, name)
    if got in ABSENT:
        raise Open(f"{name}: {got or 'not found'}")
    return got


def source(*facts):
    """Every document a record was read from, with its hash."""
    docs = {f"{x['url']} sha256 {x['sha256']}" for x in facts if x.get("sha256")}
    return "; ".join(sorted(docs | {x["calculation"] for x in facts if "calculation" in x}))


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
    if outcome == "cash":
        need(case, "event_type")
    if {"withdrawn_date", "holders_get_nothing"} & case["facts"].keys() and outcome != "cancelled":
        raise Open("confirmation of cancellation under the plan")
    if event in ("no_cessation", "rename"):
        return []
    symbol, out = case["symbol"], suspensions(case)
    parts = [part(x) for x in case.get("parts", [])]
    if parts:
        try:
            read_parts(parts)
        except PitAbort as exc:
            raise ValueError(f"parts: {exc}") from exc
    for episode in case.get("suspensions", []):
        need({"facts": episode}, "suspended_date")
    if "entity_2" in case["facts"] and value(case, "entity_2") != "not applicable":
        need(case, "entity_2")
        if not any(p["type"] == "security" for p in parts):
            raise Open("terms of the second security")
    extra = "additional_cash_per_share"
    if extra in case["facts"] and value(case, extra) != "not applicable":
        amount = need(case, extra)
        if not any(p.get("amount") == amount for p in parts):
            raise Open("amount and payment date of the additional cash")
    if not case.get("suspensions") and value(case, "suspended_date") in ("not found", "DISPUTED"):
        need(case, "suspended_date")
    # trading again ends a suspension for the loader, so weekly trading needs the later stop as well
    weekly = value(case, "trade_for_trade_end")
    if weekly not in ABSENT and weekly <= "2023-03-31" and not case.get("suspensions"):
        raise Open("traded weekly after the suspension; no document gives the date of the later stop")
    # A4 s10: nothing effective after 31 March 2023 counts, and the date held is often the delisting date
    # a plan cannot cancel before it is approved
    plan = event == "insolvency_resolution" or bool({"withdrawn_date", "holders_get_nothing"} & case["facts"].keys())
    when = "withdrawn_date" if plan else "effective_date"
    cutoff = when if when in case["facts"] else "effective_date"
    dated = [d for d in (value(case, cutoff), value(case, "plan_approved_date")) if d not in ABSENT]
    if outcome == "cancelled" and dated and max(dated) > "2023-03-31":
        return out
    if event == "voluntary_delisting" and outcome != "cash":
        raise Open("documented exit offer terms")
    if outcome in ("swap", "cash", "shares_and_cash"):
        effective = need(case, "effective_date")
        payment = "offer_paid_by" if event == "voluntary_delisting" else "cash_available_date"
        cash = {}
        if outcome != "swap" or value(case, "cash_per_share") != "not applicable":
            paid = need(case, payment)
            cash = {"cash_per_share": need(case, "cash_per_share"),
                    "cash_date": max(effective, paid) if payment == "offer_paid_by" else paid}
            if cash["cash_per_share"] <= 0:
                raise Open("cash_per_share: zero")
        used = ["effective_date", "terms_dated", *(["cash_per_share", payment] if cash else [])]
        fields = dict(security=symbol, kind="cash", effective=effective,
                      terms_dated=need(case, "terms_dated"), **cash)
        if outcome != "cash":
            used.append("shares_available_date")
            if "count_unchanged" in case["facts"]:
                quote = case["facts"]["count_unchanged"].get("quote")
                if need(case, "count_unchanged") != "yes" or not isinstance(quote, str) or not quote.strip():
                    raise Open("count_unchanged requires a quoted yes")
                used.append("count_unchanged")
                ratio = 1
            else:
                used += ["swap_new_shares", "swap_old_shares"]
                ratio = need(case, "swap_new_shares") / need(case, "swap_old_shares")
            fields.update(kind="swap" if outcome == "swap" else "reduction", ratio=ratio,
                          share_date=need(case, "shares_available_date"))
        if outcome == "swap":
            used.append("acquirer_symbol")
            fields["acquirer"] = need(case, "acquirer_symbol")
            listing = value(case, "listing_date")
            if "listing_date" in case["facts"] and listing != "not applicable":
                need(case, "listing_date")
            if listing not in ABSENT and listing > max([effective] + [r["effective"] for r in out]):
                fact = case["facts"]["listing_date"]
                # Further admissions of shares of an existing issuer are not first listings.
                quote = fact.get("quote", "").lower()
                admission = case.get("first_admission", {})
                if (admission or fact["url"].endswith("/EQUITY_L.csv") or "first listing" in quote
                        or quote.startswith("the company got listed and started trading on ")):
                    fields.update(listing_date=listing, listing_source=source(fact, *admission.values()))
        if parts:
            fields["parts"] = parts
        if "basis_confirmed" in case["facts"]:
            words = need(case, "basis_confirmed")
            fields["basis_confirmed"] = f"{words} ({source(case['facts']['basis_confirmed'])})"
        out.append(record(case, used, **fields))
    elif outcome == "cancelled":
        used = [when, "holder_outcome"]
        if plan:
            if need(case, "holders_get_nothing") != "yes" or value(case, "cash_per_share") not in (*ABSENT, 0):
                raise Open("confirmation that holders get nothing")
            used.append("holders_get_nothing")
        zero = {"cash_per_share": 0} if value(case, "cash_per_share") == 0 else {}
        out.append(record(case, used + (["cash_per_share"] if zero else []),
                          security=symbol, kind="cancelled", effective=need(case, when), **zero))
    elif outcome in ("continues", "none_documented"):
        # A2 §§1–2 keep the suspension as carry evidence even without documented consideration.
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


def named_parts(rows, facts):
    purpose = rows[0]["row"]
    read = read_all(purpose)
    typed = []
    for row, fact in zip(rows, facts, strict=True):
        kind = Kind(row["kind"])
        words = fact.get("part", "")
        if words:
            one = read_purpose(words)
            if kind != Kind.NO_EFFECT and one and not any(x.kind == kind for x in one):
                raise Open("part names another event")
            row["part"] = words
        elif read is None or len(read[0]) + read[1] > 1:
            raise Open("missing documented part")
        typed.append(Action(row["symbol"], kind, date.fromisoformat(row["ex_date"]), row["source"], part=words))
    if unnamed(purpose, typed) is None:
        raise Open("invalid part or unreadable remainder")
    return rows


def actions(case):
    """Typed records for an unclear action row, or none when the row reads correctly by itself."""
    if case.get("no_effect"):
        seen, out = set(), []
        for row in case["no_effect"]:
            key = row.get("row_ex_date"), row.get("row_purpose")
            if not all(key) or key in seen:
                raise Open("distinct dated dividend rows for the no-effect decision")
            seen.add(key)
            if not row.get("reason") or row.get("fact", {}).get("value") in ABSENT:
                raise Open("documented reason for no dividend payment on this row")
            out.extend(named_parts([dict(symbol=case["symbol"], kind="no_effect_scheme", ex_date=row["row_ex_date"],
                            row=row["row_purpose"], source=f"{row['reason']} ({source(row['fact'])})")], [row["fact"]]))
        if (case["ex_date"], case["purpose"]) not in seen:
            raise Open("exact dividend row for the no-effect decision")
        return out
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
    keys = {"dividend": "dividend_per_share", "rights": "rights_issue_price"}
    return named_parts(out, [case["facts"][keys[r["kind"]]] for r in out])


def build(cases, holidays):
    """({file name: bytes}, not_converted rows, {case id: "record" | "none" | "open"})."""
    records = {name: [] for name in FILES}
    refused, status, outcomes = [], {}, {}
    for case in cases:
        try:
            validate(case)
            case = computed(case)
            if "count_unchanged" in case["facts"]:
                if (case["list"] != 2 or value(case, "event_type") != "capital_reduction"
                        or value(case, "holder_outcome") != "shares_and_cash"
                        or any(value(case, k) not in ABSENT for k in ("swap_new_shares", "swap_old_shares"))):
                    raise ValueError("count_unchanged requires a cash reduction without share counts")
            if case["list"] == 2:
                holder = case["facts"].get("holder_outcome", {})
                for fact in [holder, *holder.get("readings", [])]:
                    outcome = fact.get("value")
                    if outcome not in ("swap", "cash", "cancelled"):
                        continue
                    if outcomes.setdefault(case["symbol"], outcome) != outcome:
                        raise ValueError("conflicting holder outcomes")
                    if outcome == "cancelled" and any(value(case, k) not in (*ABSENT, 0)
                                                      for k in ("cash_per_share", "additional_cash_per_share")):
                        raise ValueError("conflicting cash on cancellation")
            if case.get("open"):
                raise Open(case["open"])
            name, found = "cessations", []
            if case["list"] == 1:
                name, found = "actions", actions(case)
            elif case["list"] == 2:
                found = cessations(case)
            # list 3, schemes of a name that keeps trading: OPEN/P prices them (A5 §1), no record
            linked, uncleared = links(case)
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{case.get('id', case.get('symbol', 'unknown case'))}: {exc}") from exc
        except Open as why:
            since = value(case, "open_from")
            if since in ABSENT and case["list"] in (1, 3):
                since = case.get("ex_date")
            event = value(case, "event_type")
            records["open_cases"].append({
                "security": case["symbol"], "event": event if event not in ABSENT else case.get("purpose") or "cessation",
                "missing": str(why).replace("_", " "), "from": None if since in ABSENT else since,
                "source": f"cases.json {case['id']} " + source(*case["facts"].values())})
            refused.append([case["id"], case["symbol"], str(why)])
            status[case["id"]] = "open"
            continue
        records[name] += found
        records["isin_links"] += linked
        refused += uncleared
        status[case["id"]] = "record" if found else "none"
    if len(status) != len(cases) or len(records["open_cases"]) != list(status.values()).count("open"):
        raise ValueError("case counts disagree or two cases share an id")
    files = {f"{name}.jsonl": "".join(sorted(json.dumps(r, sort_keys=True) + "\n" for r in found)).encode()
             for name, found in records.items()}
    files["holidays.json"] = holidays
    return files, sorted(refused), status


def parse_amount(text):
    amount = float(text)
    if Decimal(text) != Decimal(str(amount)):
        raise ValueError(f"loss of precision parsing {text}")
    return amount


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=HERE / "cases.json")
    parser.add_argument("--holidays", type=Path, default=HERE.parent / "holidays" / "holidays.json")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    files, refused, status = build(json.loads(args.cases.read_text(), parse_float=parse_amount), args.holidays.read_bytes())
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
