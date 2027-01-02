"""research/universe/cases/build_terms.py on made-up cases, read back through the real loader."""
import csv
import io
import json
import sys
from datetime import date
from pathlib import Path

import pytest

from experiments.pit.inputs import Market
from experiments.pit.loader import load
from experiments.pit.simulator import Data

from .archive_helpers import NAMES, WINDOW, closes, universe_file, write_archive

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "research/universe/cases"))
import build_terms as bt  # noqa: E402

SHA = "a" * 64


def f(value, doc="d"):
    out = {"value": value}
    if value not in ("not found", "not applicable", "DISPUTED"):
        out.update(url=f"https://example.invalid/{doc}", sha256=SHA, quote_verified=True)
    return out


def case(n, list_=2, open_=None, suspensions=None, purpose=None, ex_date=None, **facts):
    name = NAMES[n]
    c = {"id": f"L{list_}-{name}", "list": list_, "symbol": name, "facts": {k: f(v, k) for k, v in facts.items()}}
    for key, value in (("open", open_), ("suspensions", suspensions), ("purpose", purpose), ("ex_date", ex_date)):
        if value:
            c[key] = value
    return c


def swap(n, **over):
    facts = dict(event_type="merger", holder_outcome="swap", suspended_date="2013-05-02", effective_date="2013-05-06",
                 swap_new_shares=3, swap_old_shares=2, acquirer_symbol=NAMES[50], shares_available_date="2013-05-20",
                 terms_dated="2013-01-10", cash_per_share="not applicable", cash_available_date="not applicable")
    facts.update(over)
    return case(n, **facts)


def cash(n, **over):
    facts = dict(event_type="voluntary_delisting", holder_outcome="cash", suspended_date="2013-05-02",
                 effective_date="2013-05-06", cash_per_share=120, offer_paid_by="2013-05-20",
                 terms_dated="2013-01-10")
    facts.update(over)
    return case(n, **facts)


def records(files, name):
    return [json.loads(line) for line in files[f"{name}.jsonl"].decode().splitlines()]


def run(cases):
    files, rows, status = bt.build(cases, b"{}")
    return files, {r[0]: r[2] for r in rows}, status


def loaded(tmp_path, files, export_rows=(), series=None):
    terms = {n: records(files, n) for n in ("actions", "cessations", "notices", "isin_links", "reviews", "confirmations", "open_cases")}
    root = write_archive(tmp_path / "a", series=series, export_rows=export_rows, terms=terms)
    return load(root, universe_file(tmp_path, []), WINDOW)


def of_terms(got):
    """Problems other than the helper's filler names, which are listed and never trade."""
    return [p for p in got.problems if not p.symbol.startswith("Z")]


def data(got):
    return Data(Market(got.sessions, got.rows, got.actions, {}, got.terminal, cessations=got.cessations))


def security(got, symbol):
    return next(s for s in got.cessations if got.symbol(s) == symbol)


def test_each_kind_loads_and_is_complete_for_the_simulator(tmp_path):
    cases = [
        swap(1),
        cash(2),
        case(3, event_type="insolvency_resolution", holder_outcome="cancelled", withdrawn_date="2013-05-07", holders_get_nothing="yes", suspended_date="2013-05-02",
             effective_date="2013-05-06", cash_per_share=0),
        case(4, event_type="insolvency_resolution", holder_outcome="continues", suspended_date="2013-05-02",
             effective_date="2013-05-06", swap_new_shares=1, swap_old_shares=10,
             acquirer_symbol="not applicable"),
        case(5, event_type="suspension", holder_outcome="continues", suspended_date="2013-05-02"),
    ]
    files, reasons, status = run(cases)
    assert not reasons and set(status.values()) == {"record"}
    got = loaded(tmp_path, files)
    assert not of_terms(got)
    kinds = {got.symbol(s): sorted(r.kind for r in v) for s, v in got.cessations.items()}
    assert kinds == {NAMES[1]: ["suspension", "swap"], NAMES[2]: ["cash", "suspension"],
                     NAMES[3]: ["cancelled", "suspension"], NAMES[4]: ["reduction", "suspension"],
                     NAMES[5]: ["suspension"]}
    d, day = data(got), date(2013, 6, 3)
    got_swap = d.consideration(security(got, NAMES[1]), day)
    assert (got_swap.ratio, got_swap.share_date, got_swap.terms_dated) == (1.5, date(2013, 5, 20), date(2013, 1, 10))
    assert got.symbol(got_swap.acquirer) == NAMES[50] and got_swap.basis_confirmed == ""
    got_cash = d.consideration(security(got, NAMES[2]), day)
    assert (got_cash.cash_per_share, got_cash.cash_date) == (120, date(2013, 5, 20))
    assert d.consideration(security(got, NAMES[3]), day).kind == "cancelled"
    assert d.consideration(security(got, NAMES[4]), day) is None  # a reduction without cash is an action
    assert d.consideration(security(got, NAMES[5]), day) is None


def test_every_record_names_its_document_and_sha256():
    files, _, _ = run([swap(1), cash(2)])
    for r in records(files, "cessations"):
        assert "https://example.invalid/" in r["source"] and f"sha256 {SHA}" in r["source"]


def test_a_swap_with_cash(tmp_path):
    files, reasons, _ = run([swap(1, cash_per_share=7.5, cash_available_date="2013-05-21")])
    assert not reasons
    got = loaded(tmp_path, files)
    record = data(got).consideration(security(got, NAMES[1]), date(2013, 6, 3))
    assert (record.cash_per_share, record.cash_date, record.ratio) == (7.5, date(2013, 5, 21), 1.5)


def test_two_suspensions_of_one_company():
    episodes = [{"suspended_date": f("2013-04-02"), "resumed_date": f("2013-04-10")},
                {"suspended_date": f("2013-05-02")}]
    files, _, _ = run([case(5, suspensions=episodes, event_type="suspension", holder_outcome="continues",
                            suspended_date="DISPUTED")])
    assert [(r["kind"], r["effective"]) for r in records(files, "cessations")] == [
        ("suspension", "2013-04-02"), ("suspension", "2013-05-02")]


def test_a_case_missing_a_needed_field_gets_no_record_at_all():
    bad = [swap(1, shares_available_date="not found"), swap(2, swap_new_shares="not found"),
           swap(3, terms_dated="not found"), swap(4, effective_date="not found"),
           swap(5, cash_per_share="not found"), swap(6, cash_per_share=7.5, cash_available_date="not found"),
           cash(7, cash_per_share="not found"), cash(8, offer_paid_by="DISPUTED"),
           cash(9, cash_per_share=0), swap(10, acquirer_symbol="not found"),
           case(11, event_type="suspension", holder_outcome="continues", suspended_date="not found"),
           swap(12, open_="several resulting companies")]
    files, reasons, status = run(bad)
    assert files["cessations.jsonl"] == b"" and set(status.values()) == {"open"}
    assert set(reasons) == {c["id"] for c in bad}
    assert reasons[bad[0]["id"]] == "shares_available_date: not found"
    assert reasons[bad[-1]["id"]] == "several resulting companies"


def test_a_disputed_field_no_record_needs_does_not_block():
    files, reasons, _ = run([case(3, event_type="DISPUTED", holder_outcome="continues",
                                  suspended_date="2013-05-02", announced_date="DISPUTED",
                                  cash_per_share="not found", effective_date="not found")])
    assert not reasons and [r["kind"] for r in records(files, "cessations")] == ["suspension"]


def test_an_amount_stated_as_zero_is_written_as_zero():
    files, _, _ = run([case(3, event_type="insolvency_resolution", holder_outcome="cancelled", withdrawn_date="2013-05-07", holders_get_nothing="yes",
                            suspended_date="2013-05-02", effective_date="2013-05-06", cash_per_share=0)])
    assert next(r for r in records(files, "cessations") if r["kind"] == "cancelled")["cash_per_share"] == 0


def test_no_cessation_and_schemes_of_a_trading_name_need_nothing():
    files, reasons, status = run([
        case(1, event_type="no_cessation", holder_outcome="none_documented", suspended_date="not applicable"),
        case(2, list_=3, purpose="Scheme Of Arrangement", ex_date="2013-05-06", new_shares=1, old_shares=1),
        case(3, list_=1, purpose="Interim Dividend - Rs 3 Per Share", ex_date="2013-05-06", event_type="dividend",
             dividend_type="interim", dividend_per_share=3)])
    assert not reasons and set(status.values()) == {"none"}
    assert files["actions.jsonl"] == files["cessations.jsonl"] == b""


def dividend(n, purpose, documented=None, **over):
    facts = dict(event_type="dividend", dividend_type="final", dividend_per_share=0.85)
    facts.update(over)
    out = case(n, list_=1, purpose=purpose, ex_date="2013-05-06", **facts)
    if documented:
        out["facts"]["ex_date"] = f(documented)
    return out


def test_an_unclear_row_gets_typed_records_that_replace_it(tmp_path):
    rows = [(NAMES[1], "Annual General Meeting- Re 0.85 Per Share", date(2013, 5, 6)),
            (NAMES[2], "Rights Issue 5:6", date(2013, 5, 6))]
    cases = [dividend(1, rows[0][1]),
             dividend(2, rows[1][1], event_type="rights", rights_new=5, rights_held=6, rights_issue_price=50)]
    cases[0]["facts"]["dividend_per_share"]["part"] = rows[0][1]
    files, reasons, _ = run(cases)
    assert not reasons
    got = loaded(tmp_path, files, export_rows=rows)
    assert not of_terms(got)
    by = {records_[0].symbol: sorted((a.kind.value, a.amount, a.component, a.a, a.issue_price) for a in records_)
          for records_ in got.actions.values()}
    assert by == {NAMES[1]: [("dividend", 0.85, "final", None, None)],
                  NAMES[2]: [("rights", None, "", 5, 50)]}


def test_compound_parts(tmp_path):
    row = "Dividend Re1/- Per Share + Rights Issue 5:6"
    c = dividend(1, row, event_type="dividend+rights", dividend_per_share=1,
                 rights_new=5, rights_held=6, rights_issue_price=50)
    for part in (None, "Dividend", "Dividend re1/- Per Share", row, "Rights Issue 5:6"):
        if part:
            c["facts"]["dividend_per_share"]["part"] = part
        c["facts"]["rights_issue_price"]["part"] = "Rights Issue 5:6"
        files, reasons, _ = run([c])
        assert reasons and not files["actions.jsonl"]
    c["facts"]["dividend_per_share"]["part"] = "Dividend Re1/- Per Share"
    files, reasons, _ = run([c])
    assert not reasons and len(records(files, "actions")) == 2
    assert not of_terms(loaded(tmp_path, files, [(NAMES[1], row, date(2013, 5, 6))]))


def test_unreadable_or_meeting_needs_part():
    for row in ("Unclear", "Annual General Meeting/ Dividend - Re 0.0 Per Share"):
        c = dividend(1, row)
        assert run([c])[1]
        c["no_effect"] = [dict(row_ex_date=c["ex_date"], row_purpose=row, reason="none", fact=f("none"))]
        assert run([c])[1]
        c["no_effect"][0]["fact"]["part"] = row.split("/ ")[-1]
        assert records(run([c])[0], "actions")[0]["part"] == row.split("/ ")[-1]


def test_verification_methods():
    c = swap(1)
    for method in ("text", "page image", "OCR", None):
        c["events"] = [dict(verified_by=method, quote_verified=True)]
        if method in ("text", "page image"):
            c["facts"]["terms_dated"]["verified_by"] = method
            assert not run([c])[1]
        else:
            with pytest.raises(ValueError, match="verified_by"):
                run([c])


def test_no_documented_payment_keeps_only_the_sourced_suspension():
    c = case(1, event_type="suspension", suspended_date="2013-05-02")
    c["facts"]["holder_outcome"] = {"value": "none_documented"}
    files, refused, _ = run([c])
    assert not refused and not files["open_cases.jsonl"]
    assert records(files, "cessations") == [
        dict(security=NAMES[1], kind="suspension", effective="2013-05-02",
             source=f"https://example.invalid/suspended_date sha256 {SHA}")]
    c["facts"]["suspended_date"]["quote_verified"] = False
    with pytest.raises(ValueError, match="suspended_date.quote_verified"):
        run([c])
    del c["facts"]["suspended_date"]
    assert run([c])[1]
    c["facts"]["event_type"] = f("rename")
    assert set(run([c])[2].values()) == {"none"}


def test_conflicting_outcomes():
    cancelled = case(1, holder_outcome="cancelled", effective_date="2013-05-06", cash_per_share=0)
    for x, y in [(swap(1), cash(1)), (cash(1), cancelled), (cancelled, swap(1))]:
        y["id"] += "-other"
        with pytest.raises(ValueError, match="conflicting"):
            run([x, y])
    cancelled["facts"]["cash_per_share"] = f(0.01)
    with pytest.raises(ValueError, match="conflicting"):
        run([cancelled])


def test_documents_that_give_another_ex_date_or_no_dividend_leave_the_row_open():
    files, reasons, _ = run([dividend(1, "Interim Divdend", documented="2013-05-13"),
                             dividend(2, "Interim Dividend", event_type="none_declared",
                                      dividend_per_share="not found")])
    assert files["actions.jsonl"] == b"" and len(reasons) == 2


def test_the_same_input_gives_the_same_bytes_whatever_the_order():
    cases = [swap(1), cash(2), swap(3, terms_dated="not found")]
    first, second = bt.build(cases, b'{"x": 1}'), bt.build(cases[::-1], b'{"x": 1}')
    assert first[0] == second[0] and first[1] == second[1]
    assert first[0]["holidays.json"] == b'{"x": 1}'
    assert all(first[0][f"{n}.jsonl"] == b"" for n in ("notices", "isin_links", "reviews", "confirmations"))


def test_the_command_writes_the_files_and_the_list(tmp_path):
    (tmp_path / "cases.json").write_text(json.dumps([swap(1), swap(2, terms_dated="not found")]))
    (tmp_path / "holidays.json").write_bytes(b"{}")
    out = tmp_path / "out"
    bt.main(["--cases", str(tmp_path / "cases.json"), "--holidays", str(tmp_path / "holidays.json"),
             "--out", str(out)])
    listed = list(csv.reader(io.StringIO((out / "not_converted.csv").read_text())))
    assert listed == [["id", "symbol", "reason"], [f"L2-{NAMES[2]}", NAMES[2], "terms_dated: not found"]]
    assert sorted(p.name for p in out.iterdir()) == sorted(
        [f"{n}.jsonl" for n in ("actions", "cessations", "notices", "isin_links", "reviews", "confirmations", "open_cases")]
        + ["holidays.json", "not_converted.csv"])


@pytest.mark.parametrize("extra", [dict(additional_cash_per_share=75.48), dict(entity_2="Second Co"),
                                   dict(suspended_date="not found"), dict(suspended_date="DISPUTED")])
def test_a_swap_the_loader_would_only_half_hold_gets_nothing(extra):
    files, reasons, _ = run([swap(1, **extra)])
    assert files["cessations.jsonl"] == b"" and reasons


def test_a_capital_reduction_with_no_record_and_no_export_row_is_open():
    facts = dict(event_type="capital_reduction", holder_outcome="continues", suspended_date="2013-05-02")
    files, reasons, _ = run([case(4, **facts)])
    assert files["cessations.jsonl"] == b"" and reasons
    covered = case(4, **facts)
    covered["export_row"] = "Capital Reduction Rs 10 To Rs 3.30 / Consolidation Rs 3.30 To Rs.10"
    files, reasons, _ = run([covered])
    assert not reasons and [r["kind"] for r in records(files, "cessations")] == ["suspension"]


def test_an_acquirer_that_lists_long_after_the_effective_date_is_written_and_stops_the_loader(tmp_path):
    """The rules abort here (A4 §8b): the converter writes what the documents say and works around nothing."""
    series = closes()
    series[NAMES[50]] = {d: v for d, v in series[NAMES[50]].items() if d > date(2013, 7, 1)}
    files, reasons, _ = run([swap(1)])
    assert not reasons
    got = loaded(tmp_path, files, series=series)
    assert [(p.reason.value, p.symbol) for p in of_terms(got) if p.symbol == NAMES[50]][:1] == [
        ("UNMATCHED_ACTION_ROW", NAMES[50])]


def test_a_cancellation_after_the_window_counts_for_nothing_so_only_the_suspension_is_written():
    """A4 §10. The date held for these is often the delisting date, so no cancellation record is written."""
    late = case(5, holder_outcome="cancelled", effective_date="2023-12-18", suspended_date="2023-08-22",
                cash_per_share=0)
    files, reasons, _ = run([late])
    assert not reasons and [r["kind"] for r in records(files, "cessations")] == ["suspension"]


def test_weekly_trading_after_a_suspension_needs_the_date_of_the_later_stop():
    """The loader ends a suspension once the shares trade again, so the second stop needs its own record."""
    facts = dict(holder_outcome="continues", suspended_date="2013-05-02", trade_for_trade_end="2013-09-30")
    files, reasons, _ = run([case(6, **facts)])
    assert files["cessations.jsonl"] == b"" and reasons
    both = case(6, **facts)
    both["suspensions"] = [{"suspended_date": both["facts"]["suspended_date"]},
                           {"suspended_date": {**both["facts"]["suspended_date"], "value": "2013-10-01"}}]
    files, reasons, _ = run([both])
    assert not reasons
    assert [r["effective"] for r in records(files, "cessations")] == ["2013-05-02", "2013-10-01"]


def test_an_undated_cancellation_under_a_plan_approved_after_the_window_writes_only_the_suspension():
    facts = dict(holder_outcome="cancelled", effective_date="not found", suspended_date="2022-10-07")
    assert run([case(7, **facts)])[1]
    files, reasons, _ = run([case(7, plan_approved_date="2026-02-12", **facts)])
    assert not reasons and [r["kind"] for r in records(files, "cessations")] == ["suspension"]


def test_a_later_stop_after_the_window_needs_no_date():
    late = case(8, holder_outcome="continues", suspended_date="2023-03-13", trade_for_trade_end="2023-10-03")
    files, reasons, _ = run([late])
    assert not reasons and [r["kind"] for r in records(files, "cessations")] == ["suspension"]


def parts():
    return [{"type": "cash", "amount": f(5), "paid": f("2013-07-01")},
            {"type": "security", "units": f(2), "isin": f("INEOTHER"), "series": f("P1"),
             "payments": [{"type": "dividend", "amount": f(4), "paid": f("2013-06-03"), "ex_date": f("2013-05-24")},
                          {"type": "redemption", "amount": f(12), "paid": f("2013-07-02")}]}]


def test_new_terms_round_trip(tmp_path):
    listing = date(2013, 5, 20)
    series = closes()
    series["NEWCO"] = {d: v for d, v in series[NAMES[50]].items() if d >= listing}
    a = swap(1, acquirer_symbol="NEWCO", listing_date=listing.isoformat(), basis_confirmed="post split shares")
    a["facts"]["listing_date"]["quote"] = "first listing"
    b = cash(2, offer_paid_by="2013-05-01", cash_per_share="not found")
    b["computed"] = [dict(field="cash_per_share", op="add", result=0.3, inputs=[f(0.1, "left"), f(0.2, "right")])]
    a["parts"] = b["parts"] = parts()
    c = case(3, event_type="insolvency_resolution", holder_outcome="cancelled", effective_date="2013-05-06",
             withdrawn_date="2013-05-07", holders_get_nothing="yes", suspended_date="2013-05-02")
    files, reasons, _ = run([a, b, c])
    assert not reasons
    got = loaded(tmp_path, files, series=series)
    assert not of_terms(got)
    x, y, z = [next(r for r in got.cessations[security(got, NAMES[i])] if r.kind != "suspension")
               for i in (1, 2, 3)]
    assert x.listing_date == listing and x.listing_source == bt.source(a["facts"]["listing_date"])
    assert "post split shares" in x.basis_confirmed and "/basis_confirmed" in x.basis_confirmed
    assert y.effective == y.cash_date == date(2013, 5, 6) and y.cash_per_share == 0.3
    assert all(s in y.source for s in ("/left", "/right", "0.1 + 0.2 = 0.3", "/offer_paid_by"))
    assert z.kind == "cancelled" and z.effective == date(2013, 5, 7)
    assert "/withdrawn_date" in z.source and "/holders_get_nothing" in z.source
    assert x.parts == y.parts
    later, stock = x.parts
    assert (later.type, later.amount, later.paid) == ("cash", 5, date(2013, 7, 1))
    assert (stock.type, stock.units, stock.isin, stock.series) == ("security", 2, "INEOTHER", "P1")
    assert [(p.type, p.amount, p.paid, p.ex_date) for p in stock.payments] == [
        ("dividend", 4, date(2013, 6, 3), date(2013, 5, 24)), ("redemption", 12, date(2013, 7, 2), None)]
    assert all(p.source == bt.source(f(1)) for p in (later, stock, *stock.payments))


def test_missing_facts_are_loaded_without_partial_records(tmp_path):
    cases = [cash(1, offer_paid_by="not found", cash_available_date="2013-06-03", open_from="2013-05-02"),
             swap(2, basis_confirmed="not found")]
    for key in ("withdrawn_date", "holders_get_nothing"):
        fields = dict(withdrawn_date="2013-05-07", holders_get_nothing="yes")
        del fields[key]
        cases.append(case(len(cases)+1, event_type="insolvency_resolution", holder_outcome="cancelled",
                          effective_date="2013-05-06", suspended_date="2013-05-02", **fields))
    for path in [(0,), (1,), (1, "payments", 0), (1, "payments", 1)]:
        for key in set(at(parts(), path)) - {"type"}:
            c = swap(len(cases)+1)
            c["parts"] = parts()
            del at(c["parts"], path)[key]
            cases.append(c)
    files, reasons, status = run(cases)
    assert set(status.values()) == {"open"} and not files["cessations.jsonl"]
    got = loaded(tmp_path, files)
    assert not of_terms(got) and not got.cessations
    opened = {got.symbol(s): v for s, v in got.open_cases.items()}
    assert len(opened) == len(cases)
    for c in cases:
        item, = opened[c["symbol"]]
        assert item.event == c["facts"]["event_type"]["value"] and item.source
        assert item.since == (date(2013, 5, 2) if c is cases[0] else None)
        assert item.missing == reasons[c["id"]].replace("_", " ")


def at(root, path):
    for key in path:
        root = root[key]
    return root


@pytest.mark.parametrize("reason", ["none declared", "covered by another row"])
def test_idle_row(tmp_path, reason):
    c = dividend(1, "Interim Dividend")
    c["no_effect"] = [dict(row_ex_date=c["ex_date"], row_purpose=c["purpose"], reason=reason, fact=f("evidence"))]
    files, reasons, _ = run([c])
    assert not reasons
    got = loaded(tmp_path, files, [(NAMES[1], c["purpose"], date(2013, 5, 6))])
    assert not of_terms(got)
    a, = [a for rows in got.actions.values() for a in rows]
    assert (a.kind.value, a.row, a.ex_date) == ("no_effect_scheme", c["purpose"], date(2013, 5, 6))
    assert reason in a.source and SHA in a.source
    c["no_effect"][0]["fact"] = f("not found")
    assert run([c])[1]


def test_computed_requires_two_exact_figures():
    c = cash(1)
    c["computed"] = [dict(field="cash_per_share", op="add", result=120, inputs=[f(50), f(71)])]
    with pytest.raises(ValueError, match="N01.*cash_per_share"):
        run([c])
    c["computed"][0]["inputs"].pop()
    assert run([c])[1]


def test_random_damage():
    import random
    rng = random.Random(17)
    for _ in range(150):
        c = swap(1, swap_new_shares=rng.randint(1, 200))
        c["parts"] = parts()
        c["parts"][0]["amount"]["value"] = rng.random()
        assert not run([c])[1]
        obj = rng.choice([c["facts"], *c["parts"], *c["parts"][1]["payments"]])
        key = rng.choice(sorted(k for k in obj if k not in ("type", "payments")))
        fact = obj[key]
        damage = rng.choice(["extra", "quote_verified", "value"])
        fact[damage] = rng.choice([False, 1, None]) if damage == "quote_verified" else -1
        with pytest.raises(ValueError, match=f"N01.*{key}"):
            run([c])


def test_first_listing_is_not_an_allotment():
    c = swap(1, listing_date="2013-05-20")
    fact = c["facts"]["listing_date"]
    fact["quote"] = "securities further admitted to dealings"
    assert all("listing_date" not in r for r in records(run([c])[0], "cessations"))
    fact["url"] = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
    assert any("listing_date" in r for r in records(run([c])[0], "cessations"))
    fact["value"] = "2013-05-01"
    assert all("listing_date" not in r for r in records(run([c])[0], "cessations"))


def test_invalid_even_if_already_open():
    for key, bad in [("offer_paid_by", "2013-02-29"), ("open_from", "20130502"),
                     ("cash_per_share", "5"), ("cash_per_share", float("nan")),
                     ("cash_per_share", True), ("unknown", 1)]:
        with pytest.raises(ValueError, match=f"N01.*{key}"):
            run([cash(1, open_="missing document", **{key: bad})])
    for key in ("url", "sha256", "quote_verified"):
        c = swap(1)
        del c["facts"]["terms_dated"][key]
        with pytest.raises(ValueError, match=f"N01.*{key}"):
            run([c])
    c = swap(1)
    c["parts"] = parts()
    c["parts"][1]["payments"] = {}
    with pytest.raises(ValueError, match="N01.*payments"):
        run([c])


def test_duplicate_case_part_or_payment_stops():
    c = swap(1)
    with pytest.raises(ValueError, match="id"):
        run([c, c])
    for path in [(), (1, "payments")]:
        c["parts"] = parts()
        items = at(c["parts"], path)
        items.append(items[0])
        with pytest.raises(ValueError, match="N01.*parts"):
            run([c])


def test_unresolved_legs_cannot_disappear():
    for key in ("entity_2", "additional_cash_per_share"):
        c = swap(1, **{key: "not found"})
        assert run([c])[1]
    c = swap(1, suspended_date="not found")
    c["suspensions"] = [{"suspended_date": f("2013-05-02")}, {"suspended_date": f("not found")}]
    assert run([c])[1]
    assert run([swap(1, listing_date="not found")])[1]


def test_plan_evidence_controls_cutoff():
    c = case(1, event_type="insolvency_resolution", holder_outcome="cancelled", effective_date="2013-05-06",
             withdrawn_date="2023-04-01", holders_get_nothing="yes", suspended_date="2013-05-02")
    assert [r["kind"] for r in records(run([c])[0], "cessations")] == ["suspension"]
    c["facts"]["withdrawn_date"] = f("2013-05-07")
    c["facts"]["holders_get_nothing"] = f("no")
    assert run([c])[1]


def test_no_effect_requires_a_matching_row():
    c = dividend(1, "Interim Dividend")
    for k in ("row_purpose", "row_ex_date", "reason", "fact"):
        row = dict(row_ex_date=c["ex_date"], row_purpose=c["purpose"], reason="none declared", fact=f("none"))
        del row[k]
        c["no_effect"] = [row]
        assert run([c])[1]
    c["no_effect"] = [dict(row_ex_date=c["ex_date"], row_purpose="Interim Dividend ",
                           reason="none declared", fact=f("none"))]
    assert run([c])[1]


def test_even_absent_facts_cannot_have_a_failed_check():
    c = swap(1)
    c["facts"]["cash_per_share"]["quote_verified"] = False
    with pytest.raises(ValueError, match="N01.*cash_per_share.quote_verified"):
        run([c])


def test_random_valid_round_trips(tmp_path):
    import random
    rng = random.Random(11)
    cases = []
    for i in range(1, 31):
        c = (swap(i, swap_new_shares=rng.randint(1, 100), swap_old_shares=rng.randint(1, 100)) if i % 2
             else cash(i, cash_per_share=rng.uniform(1, 500), offer_paid_by=f"2013-05-{rng.randint(1, 28):02d}"))
        c["parts"] = parts()
        c["parts"][0]["amount"] = f(rng.random())
        c["parts"][1]["isin"] = f(f"INEPART{i:05d}")
        c["parts"][1]["units"] = f(rng.uniform(0.01, 4))
        cases.append(c)
    files, reasons, _ = run(cases)
    assert not reasons
    got = loaded(tmp_path, files)
    assert not of_terms(got)
    for c in cases:
        row, = [x for x in got.cessations[security(got, c["symbol"])] if x.kind != "suspension"]
        assert row.kind == bt.value(c, "holder_outcome")
        if row.kind == "cash":
            assert row.cash_per_share == bt.value(c, "cash_per_share")
            assert row.cash_date == max(date(2013, 5, 6), date.fromisoformat(bt.value(c, "offer_paid_by")))
        else:
            assert row.ratio == bt.value(c, "swap_new_shares") / bt.value(c, "swap_old_shares")
        later, secondary = row.parts
        assert later.amount == c["parts"][0]["amount"]["value"]
        assert secondary.units == c["parts"][1]["units"]["value"]
        assert secondary.isin == c["parts"][1]["isin"]["value"]


def test_missing_type_or_evidence_and_illegal_keys():
    for path in [(), ("facts",), ("parts", 0), ("parts", 1, "payments", 1), ("parts", 1, "units")]:
        c = swap(1)
        c["parts"] = parts()
        at(c, path)["typo"] = True
        with pytest.raises(ValueError, match="N01.*typo"):
            run([c])
    for path in [(0,), (1, "payments", 0)]:
        c = cash(1)
        c["parts"] = parts()
        del at(c["parts"], path)["type"]
        with pytest.raises(ValueError, match="N01.*type"):
            run([c])


def test_missing_documents_do_not_turn_into_zero_or_partial_cash():
    c = cash(1)
    c["computed"] = [dict(field="cash_per_share", op="add", result=120, inputs=[f(120), f("not found")])]
    assert run([c])[1]
    c = cash(1, additional_cash_per_share=5)
    c["parts"] = parts()
    assert not run([c])[1]
    c["parts"][0]["amount"] = f(4)
    assert run([c])[1]
    c["parts"][0]["amount"] = f("not found")
    assert run([c])[1]


def test_missing_offer_identity_and_undocumented_plan_are_open():
    c = cash(1, event_type="not found", cash_available_date="2013-05-10")
    assert run([c])[1]
    c = case(2, event_type="insolvency_resolution", holder_outcome="continues",
             suspended_date="2013-05-02", withdrawn_date="2013-05-07")
    assert run([c])[1]


def test_several_idle_rows_are_all_quoted(tmp_path):
    c = dividend(1, "Interim Dividend")
    rows = [(NAMES[1], c["purpose"], date(2013, 5, 6)), (NAMES[1], "Final Dividend", date(2013, 5, 8))]
    c["no_effect"] = [dict(row_ex_date=d.isoformat(), row_purpose=p, reason="none declared", fact=f("none"))
                      for _, p, d in rows]
    files, reasons, _ = run([c])
    assert not reasons
    got = loaded(tmp_path, files, rows)
    assert not of_terms(got)
    assert sorted((a.symbol, a.row, a.ex_date) for v in got.actions.values() for a in v) == sorted(rows)


@pytest.mark.parametrize("op,sign,result", [("add", "+", 7), ("subtract", "-", 3),
                                           ("multiply", "*", 10), ("divide", "/", 2.5)])
def test_exact_operation(op, sign, result):
    c = cash(1, cash_per_share="not found")
    c["computed"] = [dict(field="cash_per_share", op=op, result=result, inputs=[f(5), f(2)])]
    row, = [r for r in records(run([c])[0], "cessations") if r["kind"] == "cash"]
    assert row["cash_per_share"] == result and f"5 {sign} 2 = {result}" in row["source"]


@pytest.mark.parametrize("op,b,result", [("divide", 3, 0.3333333333333333), ("divide", 0, 1),
                                         ("bad", 1, 2), ("add", 1, True), ("add", 1, 2)])
def test_invalid_or_conflicting_operation(op, b, result):
    c = cash(1)
    c["computed"] = [dict(field="cash_per_share", op=op, result=result, inputs=[f(1), f(b)])]
    with pytest.raises(ValueError, match="cash_per_share"):
        run([c])


def test_open_export_dates():
    day = "2013-05-06"
    cases = [case(i, list_=n, open_="missing", purpose="Dividend", ex_date=d, **facts)
             for i, (n, d, facts) in enumerate([(1, day, {}), (3, day, {}), (2, day, {}),
                                                 (3, None, {}), (1, day, {"open_from": "2013-05-01"})])]
    rows = records(run(cases)[0], "open_cases")
    assert {r["security"]: r["from"] for r in rows} == dict(zip(NAMES, [day, day, None, None, "2013-05-01"]))


def test_json_rounding_cannot_make_a_result_exact(tmp_path):
    c = cash(1, cash_per_share="not found")
    c["computed"] = [dict(field="cash_per_share", op="divide", result=0.1, inputs=[f(1), f(10)])]
    path = tmp_path / "cases.json"
    path.write_text(json.dumps([c]).replace("0.1", "0.100000000000000001"))
    with pytest.raises(ValueError, match="precision"):
        bt.main(["--cases", str(path), "--out", str(tmp_path / "out")])
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("first,second", [("swap", "cash"), ("cash", "cancelled"), ("cancelled", "swap")])
def test_conflicting_outcome_readings_stop_even_when_disputed(first, second):
    c = case(1, holder_outcome="DISPUTED")
    c["facts"]["holder_outcome"]["readings"] = [f(first), f(second)]
    with pytest.raises(ValueError, match="conflicting"):
        run([c])


def test_cancelled_with_extra_cash_stops_before_open():
    c = case(1, holder_outcome="cancelled", additional_cash_per_share=1, open_="missing date")
    with pytest.raises(ValueError, match="conflicting"):
        run([c])


@pytest.mark.parametrize("extra", [dict(suspended_date="DISPUTED"), dict(suspended_date="not found"),
                                   dict(trade_for_trade_end="2013-09-30"), dict(event_type="capital_reduction")])
def test_no_documented_payment_keeps_other_gaps_open(extra):
    facts = dict(event_type="suspension", suspended_date="2013-05-02", holder_outcome="none_documented")
    files, refused, _ = run([case(1, **(facts | extra))])
    assert refused and files["open_cases.jsonl"] and not files["cessations.jsonl"]


def test_issuer_started_trading_before_the_scheme_shares():
    c = swap(1, listing_date="2013-05-10")
    fact = c["facts"]["listing_date"]
    fact["quote"] = "the Company got listed and started trading on both exchanges"
    row = next(r for r in records(run([c])[0], "cessations") if r["kind"] == "swap")
    assert (row["listing_date"], row["share_date"]) == ("2013-05-10", "2013-05-20")
    fact["quote"] = "additional shares of the Company got listed and started trading"
    assert all("listing_date" not in r for r in records(run([c])[0], "cessations"))


def test_cash_reduction_with_documented_unchanged_count(tmp_path):
    c = case(1, event_type="capital_reduction", holder_outcome="shares_and_cash",
             effective_date="2013-05-06", terms_dated="2013-01-10", shares_available_date="2013-05-20",
             cash_per_share=5, cash_available_date="2013-05-10", swap_old_shares="not applicable",
             swap_new_shares="not applicable")
    assert run([c])[1]
    fact = c["facts"]["count_unchanged"] = f("no", "reconciliation")
    fact["quote"] = "The number of shares remained unchanged."
    assert run([c])[1]
    fact["value"] = "yes"
    files, reasons, _ = run([c])
    assert not reasons
    got = loaded(tmp_path, files)
    assert not of_terms(got)
    row, = got.cessations[security(got, NAMES[1])]
    assert (row.kind, row.ratio, row.cash_per_share) == ("reduction", 1, 5)
    assert bt.source(fact) in row.source
    for key in ("swap_new_shares", "swap_old_shares"):
        with pytest.raises(ValueError, match="count_unchanged"):
            run([dict(c, facts={**c["facts"], key: f(2)})])
    with pytest.raises(ValueError, match="count_unchanged"):
        run([swap(2, count_unchanged="yes")])
    del fact["quote"]
    assert run([c])[1]


@pytest.mark.parametrize("symbol, expected", [
    ("DALMIABHA", "2018-12-21"),
    ("DISHMAN", "2017-09-21"),
    ("GDL", "2022-03-22"),
    ("GUJRATGAS", "2015-09-15"),
    ("MAXINDIA", "2020-08-21"),
    ("TECHNO", "2018-12-04"),
])
def test_reviewed_first_listings(symbol, expected):
    cases = json.loads((bt.HERE / "cases.json").read_text())
    files, _, _ = run([c for c in cases if c["id"] == f"L2-{symbol}"])
    row, = [r for r in records(files, "cessations") if r["kind"] == "swap"]
    assert row.get("listing_date") == expected
    assert row["listing_source"]


# ------------------------------------------------------------ Amendment 13, point 3: ISIN links

CIRCULAR = "https://nsearchives.nseindia.in/content/circulars/CML1.zip"


def said(value, quote, url=CIRCULAR, page="2"):
    return {"value": value, "quote": quote, "url": url, "page": page, "sha256": SHA, "quote_verified": True}


def isin_link(old="INE000A01011", new="INE000A01029", day=date(2013, 6, 10)):
    """1000 shares, a face-value step that keeps 1000, then the 400 of the parent cancelled: 600 listed."""
    return {
        "old": said(old, f"ISIN {old} Face Value Rs.10/-"), "new": said(new, f"ISIN {new} Face Value Rs.2/-"),
        "effective": said(day.isoformat(), f"with effect from {day:%B} {day.day}, {day.year}"),
        "kind": said("capital_reduction", "Suspension of Trading on account of Capital Reduction"),
        "count": {
            "before": said(1000, f"ISIN {old} ... No. of securities 1000"),
            "step_before": said(1000, "1000 equity shares of Rs. 10/- each shall stand reduced", "https://example.invalid/scheme"),
            "step_after": said(1000, "to 1000 equity shares of Rs. 2/- each", "https://example.invalid/scheme"),
            "cancelled": [{"holder": said("Parent Limited", "shareholding pattern of the Promoter and Promoter Group ... PARENT LIMITED 1 400"),
                           "shares": said(400, "post cancellation of cross-Holding of 400 Equity Shares")}],
            "after": said(600, f"ISIN* {new} ... No. of securities 600")}}


def with_link(link, **kw):
    return {**case(1, 3, event_type="x"), "isin_links": [link], **kw}


def test_a_complete_link_is_written_in_the_loader_s_format():
    files, left, status = run([with_link(isin_link())])
    row, = records(files, "isin_links")
    assert (row["old"], row["new"], row["effective"], row["kind"], row["continuing"]) == (
        "INE000A01011", "INE000A01029", "2013-06-10", "capital_reduction", True)
    assert CIRCULAR in row["source"] and SHA in row["source"]
    for word in ("1000 - 400 = 600", "Parent Limited", "example.invalid/scheme", CIRCULAR, SHA):
        assert word in row["count_unchanged"], word
    assert set(row) == {"old", "new", "effective", "kind", "source", "continuing", "count_unchanged"} and not left
    assert status == {"L3-N01": "none"}


def changed(link, path, value):
    *way, last = path
    for k in way:
        link = link[k]
    if value is None:
        del link[last]
    else:
        link[last] = value


@pytest.mark.parametrize("path, value", [
    (("old",), None), (("new",), None), (("effective",), None), (("kind",), None),              # part a is not complete
    (("note",), "x"), (("count", "note"), "x"), (("count", "cancelled", 0, "note"), "x"),       # unknown fields
    (("old", "note"), "x"), (("count", "before", "note"), "x"),
    (("old", "quote"), None), (("old", "page"), None), (("old", "sha256"), None), (("old", "url"), None),
    (("count", "before", "quote"), None), (("count", "before", "page"), None), (("count", "after", "quote_verified"), False),
    (("old", "value"), "INE000A0101"), (("new", "value"), "INE000A01011"), (("kind", "value"), "merger"),
    (("effective", "value"), "2013-06-11"), (("effective", "value"), "10 June 2013"),           # not what the quote says
    (("effective", "value"), "2013-06-01"), (("effective", "quote"), "with effect from June 10, 2014"),
    (("effective", "quote"), "with effect from June 110, 2013"), (("effective", "quote"), "110 June 2013"),
    (("new",), said("INE000A01011", "ISIN INE000A01011")), (("kind", "value"), "split"), (("kind", "value"), "trading"),
    (("count", "cancelled", 0, "holder", "value"), None),
    (("new", "quote"), "ISIN not given"), (("old", "value"), "not found"),
    (("count", "before", "value"), 1001), (("count", "after", "value"), 600.0), (("count", "after", "value"), 0),
    (("count", "after", "value"), True), (("count", "cancelled", 0, "shares", "value"), -400),
    (("count", "cancelled", 0, "holder", "value"), "Another Limited"), (("count", "cancelled"), {}), (("count",), [])])
def test_an_ill_formed_link_is_refused(path, value):
    link = isin_link()
    changed(link, path, value)
    with pytest.raises(ValueError, match="^L3-N01: "):
        run([with_link(link)])


@pytest.mark.parametrize("links", [{}, "x", [None], [[]]])
def test_links_are_a_list_of_objects(links):
    with pytest.raises(ValueError):
        run([{**case(1, 3), "isin_links": links}])


@pytest.mark.parametrize("path, value, why", [
    (("count",), None, "b"), (("count", "step_before"), None, "b"), (("count", "step_after"), None, "b"),
    (("count", "cancelled"), None, "c"), (("count", "cancelled", 0, "holder"), None, "c"), (("count", "cancelled", 0, "shares"), None, "c"),
    (("count", "before"), None, "d"), (("count", "after"), None, "d"),
    (("count", "cancelled", 0, "shares", "url"), "https://example.invalid/scheme", "c"),       # what shall happen, not what did
    (("count", "cancelled", 0, "holder", "quote"), "shareholding pattern of the Public shareholder ... PARENT LIMITED 1 400", "c"),
    (("count", "cancelled", 0, "holder", "quote"), "Public shareholders, promoter group companies excluded: PARENT LIMITED 400", "c"),
    (("count", "cancelled", 0, "holder", "quote"), "Non-Promoter shareholding, others than the promoter: PARENT LIMITED 400", "c"),
    (("count", "cancelled", 0, "holder", "quote"), "cancelled shares of PARENT LIMITED 400", "c"),        # nobody says who it is
    (("count", "cancelled", 0, "holder", "quote"), "Promoter Group ... PARENT LIMITED 1 300", "c"),        # whose were the other 100?
    (("count", "cancelled", 0, "holder", "quote"), "its subsidiary PARENT LIMITED 400", "c"),
    (("count", "cancelled", 0, "holder", "quote"), "its holding company PARENT LIMITED 400", "c"),
    (("count", "before", "quote"), "No. of securities 1000", "d"),                            # of which ISIN?
    (("count", "after", "quote"), "No. of securities 600", "d"),
    (("count", "after", "url"), "https://example.invalid/annual-report", "d"),                # the exchange did not list it
    (("count", "after", "url"), "https://nsearchives.nseindia.in/corporate/outcome.zip", "d"),   # a company filing
    (("count", "after", "url"), "https://example.invalid/?nsearchives.nseindia.in/content/circulars/CML1.zip", "d"),
    (("count", "before", "url"), "https://www.bseindia.com/bseplus/AnnualReport/1.pdf", "d"),
    (("count", "after"), said(601, "ISIN INE000A01029 ... 601"), "d"), (("count", "after"), said(599, "ISIN INE000A01029 ... 599"), "d"),
    (("count", "step_after"), said(999, "999 equity shares"), "b"), (("count", "step_before"), said(999, "999 equity shares"), "b")])
def test_an_incomplete_link_is_written_without_clearing_the_count(path, value, why):
    link = isin_link()
    changed(link, path, value)
    files, left, _ = run([with_link(link)])
    row, = records(files, "isin_links")
    assert "count_unchanged" not in row and row["old"] == "INE000A01011"
    assert left["L3-N01"].startswith(f"ISIN link INE000A01029, share count not cleared: part {why}")


def test_the_step_starts_from_the_count_the_exchange_lists():
    link = isin_link()
    for k in ("step_before", "step_after"):
        link["count"][k] = said(999, "999 equity shares")
    files, left, _ = run([with_link(link)])
    assert "count_unchanged" not in records(files, "isin_links")[0] and "part b" in left["L3-N01"]


def test_a_group_company_is_a_named_group_entity():
    link = isin_link()
    link["count"]["cancelled"][0]["holder"]["quote"] = "held by the group company Parent Limited: 400"
    assert "count_unchanged" in records(run([with_link(link)])[0], "isin_links")[0]


def test_every_document_is_named():
    link, urls = isin_link(), [f"https://nsearchives.nseindia.in/content/circulars/CML{n}.zip" for n in range(11, 17)]
    one = link["count"]["cancelled"][0]
    for fact, url in zip((link["count"]["before"], link["count"]["after"], link["count"]["step_before"], link["count"]["step_after"],
                          one["holder"], one["shares"]), urls, strict=True):
        fact["url"] = url
    text = records(run([with_link(link)])[0], "isin_links")[0]["count_unchanged"]
    assert all(url in text for url in urls)


def test_two_named_holders_are_both_subtracted():
    link = isin_link()
    link["count"]["cancelled"] = [{"holder": said(name, f"Promoter Group ... {name} {n}"), "shares": said(n, f"{n} shares")}
                                  for name, n in (("P1", 250), ("P2", 150))]
    assert "1000 - 250 - 150 = 600" in records(run([with_link(link)])[0], "isin_links")[0]["count_unchanged"]


def test_an_open_case_exports_no_link():
    files, _, status = run([with_link(isin_link(), open="a document is missing")])
    assert status == {"L3-N01": "open"} and not records(files, "isin_links")


def real(symbol):
    return next(c for c in json.loads((bt.HERE / "cases.json").read_text()) if c["id"] == f"L2-{symbol}")


def test_the_dalmiabha_link():
    row, = records(run([real("DALMIABHA")])[0], "isin_links")
    assert (row["old"], row["new"], row["effective"]) == ("INE00R701017", "INE00R701025", "2019-01-22")
    assert "56900220 - 42479273 = 14420947" in row["count_unchanged"]


# ------------------------------------------------------------ a first listing shown by a whole capital (GUJRATGAS)

def admitted(**over):
    """A swap whose acquirer's 900 shares, all it has, were admitted on 2 September 2013."""
    day = "September 2, 2013"
    first = {"date": said("2013-09-02", f"with effect from {day}", page="1"),
             "circular": said(900, f"Symbol {NAMES[50]} ... No. of securities 900 Distinctive number range 1 To 900"),
             "capital": said(900, "Paid up capital of the Company has changed to Rs. 9,000/- divided into 900 Equity share", "https://example.invalid/report"),
             "status": said("first listed", "was an unlisted public company ... Thus, the Company became listed public company w.e.f. 2nd September, 2013.",
                            "https://example.invalid/report")}
    for k, v in over.items():
        first[k] = {**first[k], **v} if v else None
    c = swap(1, listing_date="2013-09-02")
    c["facts"]["listing_date"]["quote"] = "900 Equity shares were admitted for listing w.e.f. 2nd September, 2013."
    return {**c, "first_admission": {k: v for k, v in first.items() if v}}


def test_an_admission_of_the_whole_capital_is_a_first_listing():
    row = next(r for r in records(run([admitted()])[0], "cessations") if r["kind"] == "swap")
    assert row["listing_date"] == "2013-09-02"
    assert CIRCULAR in row["listing_source"] and "example.invalid/report" in row["listing_source"]
    c = admitted()
    del c["first_admission"]  # the same quote alone is not enough
    assert "listing_date" not in next(r for r in records(run([c])[0], "cessations") if r["kind"] == "swap")


@pytest.mark.parametrize("over", [
    {"date": None}, {"circular": None}, {"capital": None}, {"status": None},
    dict(capital=dict(value=1000, quote="Paid up capital ... 1000 Equity share")),                       # part of the capital
    dict(circular=dict(quote=f"Symbol {NAMES[50]} ... No. of securities 900 Distinctive number range 101 To 1000")),
    dict(circular=dict(quote=f"Symbol {NAMES[50]} ... No. of securities 900")), dict(circular=dict(quote="Symbol OTHER 900 ... 1 To 900")),
    dict(circular=dict(url="https://example.invalid/report")), dict(date=dict(url="https://example.invalid/report")),
    dict(date=dict(sha256="b" * 64)), dict(date=dict(value="2013-09-03", quote="with effect from September 3, 2013")),
    dict(date=dict(quote="with effect from September 3, 2013")),
    dict(capital=dict(quote="900 Equity shares were admitted")),                                          # not its capital
    dict(status=dict(quote="Thus, the Company became listed public company w.e.f. 2nd September, 2013.")),
    dict(status=dict(quote="was an unlisted public company")), dict(status=dict(quote="was an unlisted company ... became listed public company w.e.f. 3rd September, 2013")),
    dict(status=dict(quote="was an unlisted public company until 2nd September, 2013")),
    dict(date=dict(url="https://example.invalid/report"), circular=dict(url="https://example.invalid/report")),
    dict(date=dict(value="2013-09-03", quote="with effect from September 3, 2013"),
         status=dict(quote="was an unlisted public company ... became listed public company w.e.f. 3rd September, 2013")),
    dict(status=dict(value="relisted"))])
def test_a_later_admission_is_not_a_first_listing(over):
    with pytest.raises(ValueError, match="first_admission"):
        run([admitted(**over)])


def test_unknown_fields_of_an_admission_are_refused():
    c = admitted()
    c["first_admission"]["note"] = "x"
    with pytest.raises(ValueError, match="first_admission"):
        run([c])


@pytest.mark.parametrize("count, symbol, day, words", [
    # DALBHARAT came back with its whole capital, and then added shares: neither is a first listing
    (14420947, "DALBHARAT", "2019-01-22", "ISIN* INE00R701025 ... No. of securities 14420947 ... 1 to 14420947"),
    (178306606, "DALBHARAT", "2019-01-25", "178306606 ... 14420948 to 192727553")])
def test_the_later_dalmia_admissions_are_refused(count, symbol, day, words):
    c = real("DALMIABHA")
    when = date.fromisoformat(day)
    c["facts"]["listing_date"] = said(day, "listed and trading commenced with effect from")
    report = "https://example.invalid/report"
    c["first_admission"] = {"date": said(day, f"with effect from {when:%B} {when.day}, {when.year}"), "circular": said(count, f"{symbol} {words}"),
                            "capital": said(count, f"share capital of {count} equity shares", report),
                            "status": said("first listed", f"got listed and trading commenced with effect from {when:%B} {when.day}, {when.year}.", report)}
    with pytest.raises(ValueError, match="first_admission"):
        run([c])
