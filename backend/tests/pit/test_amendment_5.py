"""PIT Amendment 5: the action text reader and decisions 1-8. Synthetic data only."""
import csv
import json
from dataclasses import replace
from datetime import date

import pytest

from experiments.pit import actions as ac
from experiments.pit import audit, loader, reader, simulator
from experiments.pit.aborts import Reason
from experiments.pit.actions import Action, Kind

from .archive_helpers import NAMES, WINDOW, closes, export, universe_file, write_archive
from .market_helpers import bars
from .reading_cases import FORMERLY_UNREADABLE, TRAPS, UNREADABLE
from .test_amendment_4 import acq, cash_reduction
from .test_holding_rules import (E0, E1, E2, FREE, S, X, aborts, absent, act, build, flat, flat_equity, gone, note,
                                 run, step, swap)
from .test_runner import phase_one, repo  # noqa: F401  (fixture)


def render(readings):
    if readings is None:
        return None

    def n(v):
        return f"{v:g}"

    def one(r):
        if r.kind is Kind.NO_EFFECT:
            return "none"
        if r.kind is Kind.DIVIDEND:
            value = n(r.amount) if r.amount is not None else f"%{n(r.percent)}" if r.percent is not None else "?"
            return f"div{'/' + r.component if r.component else ''} {value}"
        if r.kind is Kind.SPLIT:
            return "split ?" if r.old_shares is None else f"split {n(r.new_shares)}>{n(r.old_shares)}"
        if r.kind is Kind.BONUS:
            return "bonus ?" if r.a is None else f"bonus {n(r.a)}:{n(r.b)}"
        if r.kind is Kind.RIGHTS:
            price = (f" prem {n(r.premium)}" if r.premium is not None else
                     f" price {n(r.issue_price)}" if r.issue_price is not None else " par" if r.at_par else "")
            return f"rights {n(r.a)}:{n(r.b)}{price}"
        return {Kind.DISTRIBUTION_IN_KIND: "dik", Kind.DEMERGER: "demerger", Kind.REDUCTION: "reduction"}[r.kind]

    return "; ".join(sorted(one(r) for r in readings))


def expected(text):
    return None if text is None else "; ".join(sorted(text.split("; ")))


@pytest.mark.parametrize("purpose", list(FORMERLY_UNREADABLE))
def test_formerly_unreadable(purpose):
    assert render(reader.read_purpose(purpose)) == expected(FORMERLY_UNREADABLE[purpose])


@pytest.mark.parametrize("purpose", list(TRAPS))
def test_traps(purpose):
    assert render(reader.read_purpose(purpose)) == expected(TRAPS[purpose])


@pytest.mark.parametrize("purpose", UNREADABLE)
def test_near_misses_stay_unreadable(purpose):
    assert reader.read_purpose(purpose) is None


# reading table -------------------------------------------------------------------------------------
def test_the_reading_table_changes_no_number():
    table = reader.load_table(reader.TABLE_PATH)
    assert table
    for original, corrected in table.items():
        assert reader.numbers(original) == reader.numbers(corrected), original


@pytest.mark.parametrize("original,corrected", [
    ("Dividend - Rs 5 Per Share", "Dividend - Rs 50 Per Share"),   # changes an amount
    ("Annual General Meeting", "Annual General Meeting/Dividend"),  # adds an event
    ("Bonus 1:1", "Rights 1:1"),                                    # changes the type
])
def test_a_table_entry_that_changes_meaning_is_refused(tmp_path, original, corrected):
    path = tmp_path / "t.csv"
    with path.open("w", newline="") as f:
        csv.writer(f).writerows([["purpose", "corrected"], [original, corrected]])
    with pytest.raises(ValueError):
        reader.load_table(path)


# decision 1: value distribution --------------------------------------------------------------------
DIK = Kind.DISTRIBUTION_IN_KIND


@pytest.mark.parametrize("record", [
    act(DIK, X), act(Kind.RIGHTS, X, a=1, b=2, issue_price=5, partly_paid=True),
    act(Kind.REDUCTION, X, old_shares=1, new_shares=1, with_cash=True),
], ids=["in kind", "partly paid", "reduction with cash"])
def test_value_distribution_takes_open_over_p(record):
    assert ac.factor(record, 100, 70) == (pytest.approx(0.7), 1.0)


@pytest.mark.parametrize("open_price", [49.9, 200.1])
def test_value_distribution_outside_half_to_double_needs_a_documented_share_count(open_price):
    with pytest.raises(ac.PitError) as e:
        ac.factor(act(DIK, X), 100, open_price)
    assert e.value.problem.reason == Reason.UNCLEAR_SHARE_COUNT
    f, g = ac.factor(act(DIK, X, old_shares=1, new_shares=2), 100, open_price)
    assert (f, g) == (pytest.approx(open_price / 100), 0.5)


@pytest.mark.parametrize("open_price", [50, 200])
def test_the_value_distribution_limits_are_inclusive(open_price):
    assert ac.factor(act(DIK, X), 100, open_price)[0] == open_price / 100


def test_a_plain_demerger_has_no_limit():
    assert ac.factor(act(Kind.DEMERGER, X), 100, 20)[0] == pytest.approx(0.2)


def test_partly_paid_and_in_kind_are_covered_by_a_demerger_open():
    group = [act(Kind.DEMERGER, X), act(DIK, X), act(Kind.RIGHTS, X, a=1, b=2, partly_paid=True)]
    assert ac.combine(group, 100, 60) == (pytest.approx(0.6), 1.0)


@pytest.mark.parametrize("name,record,price", [
    ("in kind", act(DIK, X), step(X, 70)),
    ("partly paid", act(Kind.RIGHTS, X, a=1, b=4, partly_paid=True), step(X, 90)),
    ("delayed", act(DIK, X), absent(X, X + 3, step(X, 70))),
], ids=["in kind", "partly paid", "delayed"])
def test_value_distribution_conserves_wealth(name, record, price):
    result = run(build(price, [record]))
    flat_equity(result)
    assert result.rebalances[0].holdings["AAA"] > 0


@pytest.mark.parametrize("ratio,after", [(1.0, 90), (0.5, 180)])
def test_a_reduction_with_cash_on_a_trading_name_is_a_value_distribution(ratio, after):
    m = build(step(X, after), cessations=[replace(cash_reduction(), effective=S[X], ratio=ratio)])
    result = run(m)
    flat_equity(result)  # OPEN/P once: no cash claim, no second set of shares
    assert all(r.claims == 0 for r in result.rebalances)
    got = simulator.security_events(m, "AAA")
    assert [(e.f, e.g) for e in got.events] == [(pytest.approx(after / 100), pytest.approx(1 / ratio))]


def test_a_reduction_with_cash_that_resumes_after_five_sessions_unreplaced_stays_unsettled():
    record = replace(cash_reduction(), effective=S[X])
    aborts(Reason.UNSETTLED_RULE, build(absent(X + 1, X + 8), cessations=[note(X + 1), record]), detail="trades")


@pytest.mark.parametrize("last_dark,keeps", [(X + 5, True), (X + 6, False)], ids=["fifth session", "sixth session"])
def test_keeps_trading_means_a_trade_in_the_five_sessions_after_the_ex_date(last_dark, keeps):
    rows = build(absent(X + 1, last_dark)).rows["AAA"]
    assert ac.keeps_trading(rows, S, S[X]) is keeps


def test_a_demerger_prices_the_day_whatever_order_the_records_come_in():
    assert ac.combine([act(DIK, 1), act(Kind.DEMERGER, 1)], 100, 40) == (pytest.approx(0.4), 1.0)


def test_a_covered_distribution_keeps_its_documented_share_basis():
    group = [act(Kind.DEMERGER, 1), act(DIK, 1, old_shares=1, new_shares=2)]
    assert ac.combine(group, 100, 60) == (pytest.approx(0.6), 0.5)


def test_a_trading_cash_reduction_is_never_also_booked_as_new_shares():
    # ex-date the session before an execution, then dark at that execution and back two sessions later
    record = replace(cash_reduction(), effective=S[E1 - 1])
    result = run(build(absent(E1, E1 + 2), cessations=[note(E1), record]))
    assert [r.claims for r in result.rebalances] == [0, 0, 0]
    flat_equity(result)


def test_a_deferred_swap_stays_held_through_the_execution_that_cannot_value_it():
    m = gone(swap(E1 - 2, E2 + 5), others={"ACQ": absent(E1 - 2, E1 + 1)})
    assert S[E1] in [start for start, _ in simulator.walk(simulator.Data(m), FREE).held["AAA"]]


# decision 2 ----------------------------------------------------------------------------------------
def test_a_source_inside_a_name_month_is_enough():
    # no observation in [E1, E2) and no second carried execution: the source starts inside that month
    assert run(build(absent(E0 + 3, E2), cessations=[note(E1 + 2)])).rebalances


def test_a_source_starting_after_the_name_month_is_not_enough():
    aborts(Reason.CARRY_UNDOCUMENTED, build(absent(E0 + 3, E2), cessations=[note(E2)]))


# decision 3 ----------------------------------------------------------------------------------------
def test_a_substitute_close_after_an_execution_is_carried_then_valued_and_conserves_wealth():
    m = gone(swap(E1 - 2, E2 + 5, ratio=0.5), others={"ACQ": absent(E1 - 2, E1 + 1, step(0, 200))})
    result = run(m)
    first, second, third = result.rebalances
    assert "AAA" in second.holdings and "AAA" not in second.trades and second.claims == 0
    assert third.claims == pytest.approx(first.holdings["AAA"] * 0.5 * 200)
    flat_equity(result)


# decisions 4-6: the loader -------------------------------------------------------------------------
DAY = date(2013, 6, 3)


def loaded(tmp_path, purpose_rows, records=(), series=None, **terms):
    root = write_archive(tmp_path / "a", series=series, export_rows=[("N00", p, DAY) for p in purpose_rows],
                         terms={"actions": list(records), **terms})
    return loader.load(root, universe_file(tmp_path, NAMES), WINDOW)


def problems(got):  # the filler names are on the lists and never trade
    return [p for p in got.problems if p.reason is not Reason.UNMATCHED_SYMBOL]


def of(got, security="INEN00"):
    return got.actions.get(security, [])


def typed(kind, **kw):
    return {"symbol": "N00", "kind": kind, "ex_date": DAY.isoformat(), "source": "circular 1", **kw}


def test_the_export_row_is_the_source_with_file_hash_and_row(tmp_path):
    got = loaded(tmp_path, ["Annual General Meeting", "Interim Dividend - Rs 2 Per Share"])
    dividend, = [a for a in of(got) if a.kind is Kind.DIVIDEND]
    assert (dividend.amount, dividend.component, dividend.from_text) == (2, "interim", True)
    path = tmp_path / "a" / "actions" / "nse.csv"
    import hashlib
    assert dividend.source == f"actions/nse.csv sha256 {hashlib.sha256(path.read_bytes()).hexdigest()} row 3"
    assert problems(got) == [] and got.text_overrides == []


@pytest.mark.parametrize("purpose,record,disagrees", [
    ("Interim Dividend - Rs 2 Per Share", typed("dividend", amount=2, component="interim"), False),
    ("Interim Dividend - Rs 2 Per Share", typed("dividend", amount=3, component="interim"), True),
    ("Scheme Of Arrangement", typed("no_effect_scheme", row="Scheme Of Arrangement"), True),
    ("Dividend - Rs 12.50 Per Share Pursuant To Scheme",
     typed("dividend", amount=12.5, row="Dividend - Rs 12.50 Per Share Pursuant To Scheme"), False),
])
def test_a_typed_record_overrides_the_text_and_both_are_logged(tmp_path, purpose, record, disagrees):
    got = loaded(tmp_path, [purpose], [record])
    assert [a.source for a in of(got)] == ["circular 1"] and problems(got) == []
    logged, = got.text_overrides
    assert logged["row"] == purpose and logged["disagrees"] is disagrees and logged["typed"]


@pytest.mark.parametrize("purposes,records,reason", [
    (["Bonus 1:1"], [typed("no_effect_scheme")], Reason.ACTION_TYPE_MISMATCH),
    (["Scheme Of Arrangement"], [typed("no_effect_scheme")], Reason.ACTION_TYPE_MISMATCH),
    (["Dividend - Rs 5 Per Share / Open Offer"], [typed("dividend", amount=5)], Reason.UNREADABLE_PURPOSE),
    (["Interim Dividend - Rs 1 Per Share / Special Dividend - Rs 2 Per Share"],
     [typed("dividend", amount=3, component="interim")], None),
    (["Interim Dividend - Rs 1 Per Share", "Special Dividend - Rs 2 Per Share"],
     [typed("dividend", amount=1, component="interim")], Reason.MISSING_TERMS),
])
def test_a_typed_record_never_hides_part_of_a_row(tmp_path, purposes, records, reason):
    got = loaded(tmp_path, purposes, records)
    if reason is None:  # one typed dividend for a row with two
        reason = Reason.MISSING_TERMS
    assert reason in {p.reason for p in got.problems}


def test_a_scheme_row_becomes_a_value_distribution(tmp_path):
    assert [a.kind for a in of(loaded(tmp_path, ["Scheme Of Arrangement"]))] == [DIK]


@pytest.mark.parametrize("purpose,reason", [
    ("Interim Dividend", "MISSING_TERMS"),
    ("Dividend - 40%", "MISSING_TERMS"),
    ("Rights 1:4 @ Premium Rs 100/-", "MISSING_TERMS"),  # needs a dated face value
    ("Capital Reduction", "UNCLEAR_SHARE_COUNT"),
    ("Dividend - Rs 5 Per Share / Open Offer", "UNREADABLE_PURPOSE"),
])
def test_phase_one_aborts_on_an_in_scope_row_that_needs_a_document(tmp_path, repo, purpose, reason):  # noqa: F811
    got = phase_one(tmp_path, repo, export_rows=[("N00", purpose, DAY)])
    assert got["status"] == "fail" and reason in {p["reason"] for p in got["problems"]}, got["problems"]


def test_phase_one_passes_on_text_terms_and_records_the_table_hash(tmp_path, repo):  # noqa: F811
    got = phase_one(tmp_path, repo, export_rows=[("N00", "Annual General Meeting/Dividend - Rs 0.10 Per Share", DAY)])
    assert got["status"] == "pass", got["problems"]
    import hashlib
    assert got["reading_table_sha256"] == hashlib.sha256(reader.TABLE_PATH.read_bytes()).hexdigest()


def big_dividend(tmp_path, repo, rupees, confirmations=()):  # noqa: F811
    series = closes()
    price = series["N00"][date(2013, 5, 31)]
    series["N00"] = {d: (p * (1 - rupees / price) if d >= DAY else p) for d, p in series["N00"].items()}
    return phase_one(tmp_path, repo, series=series, export_rows=[("N00", f"Dividend - Rs {rupees} Per Share", DAY)],
                     terms={"confirmations": list(confirmations)})


def test_a_dividend_above_a_fifth_of_p_needs_a_confirmation(tmp_path, repo):  # noqa: F811
    got = big_dividend(tmp_path / "x", repo, 30)
    assert [p["reason"] for p in got["problems"]] == ["REVIEW_UNCONFIRMED"]
    confirmed = {"symbol": "N00", "ex_date": DAY.isoformat(), "flag": "dividend_over_20pct", "source": "circular 9"}
    assert big_dividend(tmp_path / "y", repo, 30, [confirmed])["status"] == "pass"
    for n, wrong in enumerate([{**confirmed, "source": ""}, {**confirmed, "flag": "ratio_over_20"}]):
        assert big_dividend(tmp_path / f"z{n}", repo, 30, [wrong])["status"] == "fail"
    assert big_dividend(tmp_path / "w", repo, 15)["status"] == "pass"


@pytest.mark.parametrize("record,flagged", [
    (act(Kind.BONUS, 1, a=21, b=1, from_text=True), True),
    (act(Kind.BONUS, 1, a=20, b=1, from_text=True), False),
    (act(Kind.SPLIT, 1, old_shares=1, new_shares=21, from_text=True), True),
    (act(Kind.SPLIT, 1, old_shares=21, new_shares=1, from_text=True), True),
    (act(Kind.SPLIT, 1, old_shares=1, new_shares=21), False),  # typed: already sourced
])
def test_a_ratio_above_twenty_is_flagged(record, flagged):
    f = ac.factor(record, 100)[0]
    rows = bars("AAA", step(1, 100 * f), days=S[:2])
    got = ac.security_events("AAA", rows, S[:2], [record])
    assert [p.reason for p in got.problems] == ([Reason.REVIEW_UNCONFIRMED] if flagged else [])
    assert len(got.events) == 1  # flagged, but the factor is still applied for the other checks


def test_a_scheme_row_on_a_name_that_stops_trading_is_governed_by_its_cessation(tmp_path):
    series = closes()
    series["N00"] = {d: p for d, p in series["N00"].items() if d < DAY}
    cessation = {"security": "N00", "kind": "cash", "source": "c", "effective": "2013-06-05",
                 "cash_per_share": 50, "cash_date": "2013-06-20"}
    got = loaded(tmp_path / "x", ["Scheme Of Amalgamation"], series=series, cessations=[cessation])
    assert of(got) == [] and got.scheme_rows_to_cessation[0]["symbol"] == "N00"
    assert [a.kind for a in of(loaded(tmp_path / "y", ["Scheme Of Amalgamation"], series=series))] == [DIK]


def stopping(day):
    series = closes()
    series["N00"] = {d: p for d, p in series["N00"].items() if d < day}
    return series


def cash_record(effective):
    return {"security": "N00", "kind": "cash", "source": "c", "effective": effective, "cash_per_share": 50,
            "cash_date": "2013-12-02"}


@pytest.mark.parametrize("purpose,series,effective,kind", [
    ("Bonus 1:1", stopping(DAY), "2013-06-05", Kind.BONUS),           # not a scheme row
    ("Scheme Of Amalgamation", None, "2013-06-05", DIK),              # the name keeps trading
    ("Scheme Of Amalgamation", stopping(DAY), "2013-09-02", DIK),     # the record is over 60 days away
], ids=["not a scheme", "keeps trading", "record too far"])
def test_only_a_scheme_row_that_a_nearby_record_governs_is_left_unread(tmp_path, purpose, series, effective, kind):
    got = loaded(tmp_path, [purpose], series=series, cessations=[cash_record(effective)])
    assert [a.kind for a in of(got)] == [kind] and got.scheme_rows_to_cessation == []


def test_the_input_hash_covers_the_reading_table(tmp_path, monkeypatch):
    root = write_archive(tmp_path / "a")
    universe = universe_file(tmp_path, NAMES)
    before = loader.load(root, universe, WINDOW).input_hash
    monkeypatch.setattr(reader, "TABLE_SHA256", "another table")
    assert loader.load(root, universe, WINDOW).input_hash != before


# audit ---------------------------------------------------------------------------------------------
def test_audit_applies_the_same_day_rules_across_rows(tmp_path):
    days = [date(2013, 6, d) for d in (3, 4, 5, 6, 7, 10, 11, 12)]
    rows = [("N00", "Dividend - Rs 1 Per Share / Special Dividend - Rs 2 Per Share", days[0]),
            ("N00", "Bonus 1:1", days[1]), ("N00", "Face Value Split From Rs 10 To Rs 2", days[1]),
            ("N00", "Scheme Of Arrangement", days[2]), ("N00", "Interim Dividend", days[2]),
            ("N00", "Rights 1:4 @ Price Rs 50 Per Share", days[3]),
            ("N00", "Rights 1:4 @ Premium Rs 50 Per Share", days[4]),
            ("N00", "Interim Dividend - Rs 1 Per Share", days[5]), ("N00", "Interim Dividend - Rs 2 Per Share", days[5]),
            ("N00", "Interim Dividend - Rs 1 Per Share / Special Dividend - Rs 2 Per Share", days[6]),
            ("N00", "Bonus 1:1", days[7]), ("N00", "Bonus 1:1 (Purpose Revised)", days[7])]
    (tmp_path / "nse.csv").write_text(export(rows))
    write_archive(tmp_path / "a")
    got = audit.audit([tmp_path / "nse.csv"], sorted((tmp_path / "a" / "lists").iterdir())[:1])
    assert [(r["ex_date"][-2:], r["reason"]) for r in got["needs document"]] == [
        ("03", "several dividends and one has no stated type"),
        ("04", "same-day events without a documented order"), ("04", "same-day events without a documented order"),
        ("07", "a term is not in the text"),
        ("10", "two dividends of one type with different amounts"),
        ("10", "two dividends of one type with different amounts")]
    assert got["groups"] == {"readable": 6, "table": 0, "needs document": 6, "unreadable": 0}
    assert got["same_day_order_needed"] == []
    assert "[same-day events without a documented order]" in audit.render(got)


def test_audit_counts_and_lists(tmp_path):
    rows = [("N00", "Bonus 1:1", DAY), ("N00", "Interim Dividend - Rs 1 Per Share", DAY),
            ("N01", "Interim Dividend", DAY), ("N01", "Open Offer", DAY), ("N02", "Annual General Meeting", DAY),
            ("ZZZ", "Open Offer", DAY)]
    (tmp_path / "nse.csv").write_text(export(rows))
    write_archive(tmp_path / "a")
    got = audit.audit([tmp_path / "nse.csv"], sorted((tmp_path / "a" / "lists").iterdir())[:1])
    assert got["rows"] == 5  # ZZZ is on no list
    assert got["groups"] == {"readable": 1, "table": 0, "needs document": 3, "unreadable": 1}
    assert got["types"] == {"bonus": 1, "dividend": 2, "no_effect_scheme": 1, "unreadable": 1}
    assert [r["purpose"] for r in got["needs document"]] == [
        "Bonus 1:1", "Interim Dividend - Rs 1 Per Share", "Interim Dividend"]
    assert [r["purpose"] for r in got["unreadable"]] == ["Open Offer"]
    assert got["same_day_order_needed"] == [{"symbol": "N00", "ex_date": DAY.isoformat()}]
    assert "Open Offer" in audit.render(got)
