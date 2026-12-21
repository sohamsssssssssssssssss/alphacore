"""PIT Amendment 3, one block per numbered rule. Expected values are worked by hand in the comments."""
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from experiments.pit import actions as ac
from experiments.pit import bhavcopy as bc
from experiments.pit import identity as idn
from experiments.pit import monthly_lists as ml
from experiments.pit import views as vw
from experiments.pit.aborts import PitAbort, Problem, Reason, Scope, gate
from experiments.pit.actions import Action, Kind

from .helpers import one, row, stops, weekdays

S = weekdays(date(2015, 3, 2), 80)  # S[0] Mon 2 Mar, S[4] Fri 6 Mar, S[5] Mon 9 Mar
SAT, SUN = date(2015, 3, 7), date(2015, 3, 8)
RAW = Path(__file__).resolve().parents[3] / "data_snapshots" / "pit-universe" / "raw"


def act(kind, on, **kw):
    kw.setdefault("source", "circular")
    return Action(symbol="AAA", kind=kind, ex_date=S[on] if isinstance(on, int) else on, **kw)


def div(on, amount, component="interim", **kw):
    return act(Kind.DIVIDEND, on, amount=amount, component=component, **kw)


def split(on, **kw):  # 1 old share becomes 5: f = g = 1/5
    return act(Kind.SPLIT, on, old_shares=1, new_shares=5, **kw)


def bonus(on, **kw):  # 1 for 2: f = g = 2/3
    return act(Kind.BONUS, on, a=1, b=2, **kw)


def bars(prices, prevclose=None):
    """{index in S: close}; open = close, PREVCLOSE = the previous listed close unless overridden."""
    out, last = {}, None
    for i, p in prices.items():
        out[S[i]] = row(open=p, close=p, prevclose=(prevclose or {}).get(i, last or p))
        last = p
    return out


def run(rows, n, actions=(), **kw):
    return ac.security_events("AAA", rows, S[:n], list(actions), **kw)


def why(result):
    return [p.reason for p in result.problems]


def shape(events):
    return [(e.effective, pytest.approx(e.f), pytest.approx(e.g)) for e in events]


# ---------- 1. weekend special sessions ----------

def test_weekend_close_explains_prevclose_but_never_becomes_p():
    # Fri 100, Sat 104. Monday PREVCLOSE 104 is the latest official close.
    rows = bars({4: 100, 5: 104}, prevclose={5: 104})
    got = run(rows, 6, weekend={SAT: row(close=104)})
    assert got.problems == [] and got.prevclose_matches == [{"symbol": "AAA", "day": S[5], "matched": ["weekend"]}]
    assert why(run(rows, 6)) == [Reason.UNMATCHED_FACTOR]  # no weekend file: the existing abort
    # a dividend of 4 ex Monday is measured on Friday's 100 (f = 0.96), not on Saturday's 104
    ex = run(rows, 6, [div(5, 4)], weekend={SAT: row(close=104)})
    assert ex.problems == [] and ex.priors[0]["p"] == 100 and shape(ex.events) == [(S[5], 0.96, 1.0)]


def test_prevclose_matching_p_still_passes_with_a_weekend_file():
    got = run(bars({4: 100, 5: 100}), 6, weekend={SAT: row(close=104)})
    assert got.problems == [] and got.prevclose_matches[0]["matched"] == ["adjusted"]


def test_latest_valid_weekend_close_is_the_one_compared():
    rows = bars({4: 100, 5: 108}, prevclose={5: 108})
    weekend = {SAT: row(close=104), SUN: row(close=108)}
    assert run(rows, 6, weekend=weekend).problems == []
    assert why(run(rows, 6, weekend={**weekend, SUN: row(close=108, qty=0)})) == [Reason.UNMATCHED_FACTOR]


@pytest.mark.parametrize("prevclose,label", [(480, "raw"), (96, "adjusted"), (500, "weekend"), (100, "weekend adjusted")])
def test_weekend_close_with_an_untraded_split(prevclose, label):
    # Fri 480, Sat 500, split 1:5 ex Monday (no trade), trade Tuesday. 480/5 = 96, 500/5 = 100.
    got = run(bars({4: 480, 6: 99}, prevclose={6: prevclose}), 7, [split(5)], weekend={SAT: row(close=500)})
    assert got.problems == [] and got.prevclose_matches[0]["matched"] == [label]


# ---------- 2. no trade since an event ----------

@pytest.mark.parametrize("prevclose,label", [(500, "raw"), (502.5, "raw"), (100, "adjusted"), (100.5, "adjusted")])
def test_raw_or_adjusted_close_is_accepted_and_logged(prevclose, label):
    # split 1:5 ex S[1], no trade until S[3]: raw 500, adjusted 500/5 = 100; 0.5% of each is 2.5 and 0.5
    got = run(bars({0: 500, 3: 99}, prevclose={3: prevclose}), 4, [split(1)])
    assert got.problems == [] and got.prevclose_matches == [{"symbol": "AAA", "day": S[3], "matched": [label]}]


@pytest.mark.parametrize("prevclose", [300, 503, 100.6])
def test_neither_close_still_aborts(prevclose):
    assert why(run(bars({0: 500, 3: 99}, prevclose={3: prevclose}), 4, [split(1)])) == [Reason.UNMATCHED_FACTOR]


def test_both_references_within_tolerance_are_both_logged():
    # dividend 0.2 on 100 ex S[1]: P = 99.8; PREVCLOSE 99.9 is within 0.5% of 99.8 and of 100
    got = run(bars({0: 100, 2: 99}, prevclose={2: 99.9}), 3, [div(1, 0.2)])
    assert got.prevclose_matches[0]["matched"] == ["adjusted", "raw"]


# ---------- 3. several cash dividends on one ex-date ----------

def test_distinct_dividends_are_summed_and_conserve_wealth():
    # interim 5 + special 3 on 200: f = 1 - 8/200 = 0.96, ex price 192
    f, g = ac.combine([div(1, 5), div(1, 3, "special")], 200)
    assert (f, g) == (pytest.approx(0.96), 1.0)
    assert 100 / f * 192 == pytest.approx(100 * 200)  # 104.1667 shares x 192 = 19,200 + 800 cash


def test_same_type_and_amount_counts_once():
    # 50% of face value 10 is the same Rs 5: f = 1 - 5/200 = 0.975. An export under a later symbol too.
    pct = act(Kind.DIVIDEND, 1, percent=50, face_value=10, face_value_source="doc", component="interim")
    for other in (div(1, 5), pct, replace(div(1, 5), symbol="NEWAAA")):
        got = run(bars({0: 200, 1: 195}, prevclose={1: 200}), 2, [div(1, 5), other])
        assert got.problems == [] and shape(got.events) == [(S[1], 0.975, 1.0)]


def test_same_type_different_amounts_without_a_dated_revision_aborts():
    assert why(run(bars({0: 200, 1: 195}), 2, [div(1, 5), div(1, 6)])) == [Reason.UNRESOLVED_RECORDS]


def test_sum_at_or_above_price_and_unstated_type_abort():
    one(Reason.DIVIDEND_GE_PRICE, ac.combine, [div(1, 60), div(1, 40, "special")], 100)  # 60 + 40 = 100
    one(Reason.MISSING_TERMS, ac.combine, [div(1, 5, ""), div(1, 3, "special")], 100)


# ---------- 4. demerger with another event ----------

def test_same_day_split_is_inside_open_over_p():
    # 500, split and demerger ex together, opens at 70: f = 70/500 = 0.14, split share factor 0.2
    f, g = ac.combine([act(Kind.DEMERGER, 1), split(1)], 500, 70)
    assert (f, g) == (pytest.approx(0.14), pytest.approx(0.2))
    assert 10 / f * 70 == pytest.approx(10 * 500)  # 71.43 shares x 70


def test_same_day_dividend_gets_no_factor_of_its_own():
    # opens at 340: f = 340/500 = 0.68 whatever the dividend says
    assert ac.combine([act(Kind.DEMERGER, 1), div(1, 10)], 500, 340) == (pytest.approx(0.68), 1.0)


@pytest.mark.parametrize("on", [2, 3])  # before the delayed open, and on the open day itself
def test_event_before_the_delayed_open_is_covered(on):
    got = run(bars({0: 500, 3: 70}, prevclose={3: 500}), 4, [act(Kind.DEMERGER, 1), split(on)])
    assert got.problems == []
    assert shape(got.events) == [(S[3], 0.14, 1.0), (S[on], 1.0, 0.2)]  # no 0.2 price factor
    assert got.demergers[0]["covered"] == [("split", S[on])]
    assert vw.holding_after(10, got.events, S[0], S[3]) == pytest.approx(10 / 0.14)  # wealth: x 70 = 5,000


def test_covered_split_still_converts_adv_volume():
    # 63 sessions of 1,000 old shares, split before the delayed open at S[72]: 5,000 new shares
    rows = bars({**{i: 500 for i in range(70)}, 72: 70}, prevclose={72: 500})
    got = run(rows, 73, [act(Kind.DEMERGER, 70), split(71)])
    assert got.problems == []
    assert vw.impact_adv(rows, S, got.events, S[71], S[72], held=True) == (pytest.approx(5000), S[69])


@pytest.mark.parametrize("companion,reason", [
    (dict(kind=Kind.SPLIT), "MISSING_TERMS"),
    (dict(kind=Kind.DISTRIBUTION_IN_KIND), "UNSUPPORTED_EVENT"),
    (dict(kind=Kind.DIVIDEND, amount=1, source=""), "UNDOCUMENTED_EVENT"),
])
def test_bad_companion_still_aborts(companion, reason):
    other = act(companion.pop("kind"), 1, **companion)
    one(Reason(reason), ac.combine, [act(Kind.DEMERGER, 1), other], 500, 340)


def test_direction_check_stays_on_the_combined_share_factor():
    # consolidation 5 -> 1 (g = 5) with an open below P contradicts the share factor
    other = act(Kind.SPLIT, 1, old_shares=5, new_shares=1)
    got = run(bars({0: 500, 1: 400}, prevclose={1: 500}), 2, [act(Kind.DEMERGER, 1), other])
    assert why(got) == [Reason.DIRECTION]


# ---------- 5. close without open ----------

def test_close_without_open_before_delayed_open_aborts():
    one(Reason.NO_VALID_OPEN, ac.demerger_open, S[0], S, {S[0]: row(open=0), S[1]: row(open=340)})


# ---------- 6. three or more same-day events ----------

def three(**drop):
    out = [div(1, 6, basis="pre", announcement="ann", order=1), bonus(1, order=2),
           div(1, 4, "special", basis="post", announcement="ann", order=3)]
    return [replace(x, **drop) if x.kind is Kind.DIVIDEND and x.component == "special" else x for x in out]


def test_two_dividends_and_a_bonus_in_order():
    # 2 shares at 300 = 600, less 12 cash = 588; 3 shares at 196, less 4 each = 576; 192 a share.
    # f = 192/300 = 0.64, g = 2/3.
    f, g = ac.combine(three(), 300)
    assert (f, g) == (pytest.approx(0.64), pytest.approx(2 / 3))
    assert 100 / f * 192 == pytest.approx(100 * 300)


@pytest.mark.parametrize("drop,reason", [
    (dict(order=None), "SAME_DAY_ORDER"), (dict(basis=None), "SAME_DAY_BASIS"),
    (dict(announcement=None), "SAME_DAY_BASIS"), (dict(basis="pre"), "SAME_DAY_ORDER"),  # "pre" after the bonus
])
def test_three_events_need_order_and_basis(drop, reason):
    one(Reason(reason), ac.combine, three(**drop), 300)


# ---------- 7. ex-date on a non-session ----------

def test_weekend_ex_date_moves_to_the_next_session():
    # bonus 1:1 dated Saturday takes effect Monday S[5]: f = 1/2
    rows = bars({**{i: 100 for i in range(5)}, 5: 50}, prevclose={5: 100})
    got = run(rows, 6, [act(Kind.BONUS, SAT, a=1, b=1)])
    assert got.problems == [] and shape(got.events) == [(S[5], 0.5, 0.5)]
    assert ac.demerger_open(SAT, S, {S[5]: row(open=340)}) == (S[5], 340, 0)


def test_dividends_rolled_onto_one_session():
    rows = bars({4: 200, 5: 192}, prevclose={5: 200})
    ok = run(rows, 6, [div(SAT, 5), div(5, 3, "special")])
    assert ok.problems == [] and shape(ok.events) == [(S[5], 0.96, 1.0)]  # 1 - 8/200
    clash = [div(SAT, 5), div(5, 3)]  # same type, different amounts
    assert why(run(rows, 6, clash)) == [Reason.UNRESOLVED_RECORDS]


# ---------- 8. row selection ----------

def chain(isin):
    return {"I1": "S1", "I2": "S1"}.get(isin)


def test_first_valid_row_in_series_order():
    bad, good = row(isin="I1", qty=0), row(series="BE", isin="I1", close=101)
    assert bc.select_rows([bad, good], S[0], chain)[0] == {"S1": good}
    assert bc.select_rows([good, row(isin="I1")], S[0], chain)[0] == {"S1": row(isin="I1")}
    assert bc.select_rows([bad], S[0], chain)[:2] == ({"S1": bad}, [])


def test_two_isins_and_shared_symbol_abort():
    chosen, problems, _ = bc.select_rows([row(isin="I1"), row(isin="I2")], S[0], chain)
    assert chosen == {} and [p.reason for p in problems] == [Reason.TWO_ISINS]
    chosen, problems, _ = bc.select_rows([row(isin="X1"), row(series="BE", isin="X2")], S[0], chain)
    assert chosen == {} and {p.reason for p in problems} == {Reason.SHARED_SYMBOL}


# ---------- 9. two predecessors, one successor ----------

def test_two_predecessors_neither_history_carries():
    links = [idn.IsinLink("I1", "I3", S[1], "scheme", "c"), idn.IsinLink("I2", "I3", S[1], "scheme", "c")]
    got = idn.build_chains([(S[0], "A", "I1"), (S[0], "B", "I2"), (S[1], "A", "I3")], [], links)
    assert got.security_of == {"I1": "I1", "I2": "I2", "I3": "I3"} and got.problems == []


# ---------- 10. unmatched action rows ----------

def listed():
    return [ml.MonthlyList(date(2015, 3, 31), frozenset({"JCHAC", "BBB"}),
                           frozenset({"Acme Industries Limited."}), frozenset({"Odd Bank FINANCE"}))]


def export_row(symbol, company="Nobody Ltd"):
    return {"symbol": symbol, "company": company, "series": "EQ", "purpose": "Bonus 1:1", "ex_date": S[0]}


def map_rows(*rows):
    return ac.map_action_rows(rows, lambda s, d: None, listed(), [idn.SymbolChange("JCHAC", "BOSCH", date(2022, 9, 1))])


@pytest.mark.parametrize("r", [
    export_row("BBB"), export_row("JCHAC"), export_row("BOSCH"),  # later symbol, through symbolchange.csv
    export_row("XYZ", "ACME  INDUSTRIES LTD"), export_row("XYZ", "Odd Bank"),  # unsplit PDF name: prefix
])
def test_row_naming_a_listed_security_aborts_even_out_of_scope(r):
    mapped, problems, logged = map_rows(r)
    assert mapped == [] and logged == [] and [p.reason for p in problems] == [Reason.UNMATCHED_ACTION_ROW]
    with pytest.raises(PitAbort):
        gate(problems, Scope([]))


def test_other_unmatched_rows_are_logged_and_listed():
    rows = [export_row("ZZZ"), export_row("YYY", "Acme Industries (India) Ltd"), export_row("WWW", "")]
    mapped, problems, logged = map_rows(*rows)
    assert (mapped, problems, logged) == ([], [], rows) and len(logged) == 3


def test_names_match_after_case_punctuation_and_ltd():
    # dots and apostrophes vanish, other punctuation is a space, Ltd = Limited
    assert ml.name_key("A.B.C. Dr. Reddy's (India) Ltd.") == ml.name_key("ABC Dr Reddys India LIMITED")
    assert ml.name_key("Bajaj-Auto Ltd") == ml.name_key("Bajaj Auto Limited")


def test_export_keeps_the_company_name_and_lists_keep_names():
    text = ('"SYMBOL","COMPANY NAME","SERIES","PURPOSE","FACE VALUE","EX-DATE","RECORD DATE",'
            '"BOOK CLOSURE START DATE","BOOK CLOSURE END DATE"\n'
            '"AAA","Acme Ltd","EQ","Bonus 1:2","10","02-Mar-2015","-","-","-"\n')
    assert ac.read_action_export(text)[0]["company"] == "Acme Ltd"
    lines = ["Constituents of NIFTY 500", "September 29, 2017",
             *[f"S{i} Name {i} Ltd. SERVICES 1.00 0.1" for i in range(498)],
             "BOB Bank of Baroda SERVICES 1.00 0.1", "ODD Odd Bank MINING 1.00 0.1"]
    got = ml.parse_pdf_lines(lines)
    assert {"Name 0 Ltd.", "Bank of Baroda"} <= got.names and got.unsplit_names == {"Odd Bank MINING"}


@pytest.mark.parametrize("name,y,m", [("Apr2013", 2013, 4), ("May2013", 2013, 5), ("Aug2017", 2017, 8),
                                      ("Sep2017", 2017, 9), ("Feb2022", 2022, 2), ("Mar2022", 2022, 3)])
def test_every_row_of_the_saved_lists_yields_a_name(name, y, m):
    got = ml.read_zip(RAW / f"indices_data{name}.zip", y, m)
    assert len(got.names) == len(got.symbols) and got.unsplit_names == frozenset()


# ---------- 11. moved ex-dates ----------

FIRST = date(2015, 3, 2)


def moved(days, **kw):
    return [div(FIRST, 5), div(FIRST + timedelta(days=days), 5, **kw)]


def test_same_terms_within_60_days_abort_on_both_dates():
    kept, problems = ac.moved_ex_dates(moved(60))  # 2 Mar + 60 days = 1 May
    assert [(p.reason, p.on) for p in problems] == [(Reason.MOVED_EX_DATE, FIRST),
                                                    (Reason.MOVED_EX_DATE, date(2015, 5, 1))]
    assert ac.moved_ex_dates(moved(61))[1] == []
    assert ac.moved_ex_dates([div(FIRST, 5), div(FIRST + timedelta(days=30), 6)])[1] == []  # other terms


def test_dated_revision_keeps_only_the_revised_record():
    for amount in (5, 6):  # a revision replaces its record even if the terms changed too
        old, new = div(FIRST, 5), div(date(2015, 4, 1), amount, revises=FIRST, announced=date(2015, 2, 20),
                                      established_by="circular")
        assert ac.moved_ex_dates([old, new]) == ([new], [])


def test_undated_revision_is_not_evidence():
    assert ac.moved_ex_dates(moved(30, revises=FIRST))[1]


def test_separate_events_are_both_kept_and_conflicting_evidence_aborts():
    records = moved(30, separate_evidence="circular")
    assert ac.moved_ex_dates(records) == (records, [])
    both = moved(30, separate_evidence="c", revises=FIRST, announced=date(2015, 2, 20), established_by="bc")
    assert ac.moved_ex_dates(both)[1]


def test_moved_ex_date_reaches_security_events():
    assert why(run(bars({i: 200 for i in range(30)}), 30, [div(1, 5), div(20, 5)])) == [Reason.MOVED_EX_DATE] * 2


# ---------- 12. coverage by date ----------

def test_coverage_is_checked_by_date():
    lo, hi = date(2012, 4, 1), date(2023, 3, 31)
    ac.check_action_coverage([(lo, hi)])
    ac.check_action_coverage([(date(2018, 1, 1), hi), (date(2012, 1, 1), date(2017, 12, 31))])
    day = timedelta(days=1)
    for spans in ([(lo + day, hi)], [(lo, hi - day)], [],
                  [(lo, date(2017, 12, 31)), (date(2018, 1, 2), hi)]):  # 1 Jan 2018 missing
        stops(Reason.ACTION_COVERAGE, ac.check_action_coverage, spans)


# ---------- future-action invariance for the new paths ----------

@pytest.mark.parametrize("later", [
    [act(Kind.BONUS, date(2015, 3, 14), a=1, b=1)],                  # Saturday ex-date
    [act(Kind.DEMERGER, 10), split(11)],                             # demerger with a covered split
    [div(10, 3), div(10, 4, "special")],                             # two dividends
])
def test_later_events_leave_earlier_ones_identical(later):
    prices = {i: 100 for i in range(10)}
    rows = bars({**prices, 10: 100, 11: 100})
    base = [div(2, 1)]
    before = run(rows, 10, base)
    if later[0].kind is Kind.DEMERGER:
        rows = bars({**prices, 12: 14}, prevclose={12: 100})
    elif later[0].kind is Kind.BONUS:
        rows = bars({**prices, 10: 50}, prevclose={10: 100})
    after = run(rows, 13, base + later)
    assert before.problems == [] and after.problems == []
    assert [e for e in after.events if e.effective <= S[9]] == before.events
    assert vw.holding_after(10, after.events, S[0], S[9]) == vw.holding_after(10, before.events, S[0], S[9])


# ---------- 10 and 11: edges ----------

@pytest.mark.parametrize("ex,aborts", [
    (date(2012, 2, 15), False), (date(2012, 3, 31), False), (date(2012, 4, 1), True),
    (date(2023, 3, 31), True), (date(2023, 4, 1), False),
])
def test_unmatched_row_outside_the_data_window_is_logged(ex, aborts):
    r = {**export_row("BBB"), "ex_date": ex}  # listed symbol; first bhavcopy observation is April 2012
    _, problems, logged = map_rows(r)
    assert (len(problems), logged) == ((1, []) if aborts else (0, [r]))


@pytest.mark.parametrize("announced,amount", [
    (date(2015, 3, 20), 5),  # after the 2 March ex-date it claims to move
    (date(2015, 3, 2), 6),   # not before it
    (None, 6),               # undated, amount changed: would otherwise count twice
])
def test_unacceptable_revision_aborts(announced, amount):
    old = div(FIRST, 5)
    new = div(date(2015, 4, 1), amount, revises=FIRST, announced=announced, established_by="circular")
    kept, problems = ac.moved_ex_dates([old, new])
    assert kept == [old, new] and {p.on for p in problems} == {FIRST, date(2015, 4, 1)}


def pair(kind, first, second):
    return [act(kind, FIRST, **first), act(kind, date(2015, 4, 1), **second)]


@pytest.mark.parametrize("records", [
    pair(Kind.DEMERGER, {"spos_circular": True}, {"spos_circular": False}),
    pair(Kind.RIGHTS, {"a": 1, "b": 2, "issue_price": 60},  # 50 premium on face value 10 = 60
         {"a": 1, "b": 2, "premium": 50, "face_value": 10, "face_value_source": "doc"}),
    pair(Kind.RIGHTS, {"a": 1, "b": 2, "issue_price": 60}, {"a": 2, "b": 4, "issue_price": 60}),
    pair(Kind.SPLIT, {"old_shares": 1, "new_shares": 5}, {"old_shares": 2, "new_shares": 10}),
    pair(Kind.BONUS, {"a": 1, "b": 2}, {"a": 2, "b": 4}),
    pair(Kind.DIVIDEND, {"amount": 5, "component": ""}, {"amount": 5, "component": "interim"}),
], ids=["spos", "rights-price", "rights-ratio", "split-ratio", "bonus-ratio", "unstated-type"])
def test_same_terms_written_differently_still_clash(records):
    assert [p.reason for p in ac.moved_ex_dates(records)[1]] == [Reason.MOVED_EX_DATE] * 2
