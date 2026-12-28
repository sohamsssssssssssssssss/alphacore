"""Boundaries of Amendment 12 on made-up markets that mutants of the changed lines survived. See test_amendment_12."""
from dataclasses import replace
from datetime import date, timedelta

import pytest

from experiments.pit import actions as ac
from experiments.pit import cases, loader, simulator
from experiments.pit import identity as idn
from experiments.pit.aborts import PitAbort, Problem, Reason, Scope
from experiments.pit.actions import Action, Kind
from experiments.pit.bhavcopy import Row
from experiments.pit.inputs import Cessation, Part

from .test_amendment_10 import DOC, E3, MARK, S, W, flat, near, reasons, returns, steps, suspended, swap, world
from .test_amendment_12 import E, E1, E2, SIDES, both_abort, cancelled, linked, reduction, span, split


@pytest.fixture(params=SIDES)
def side(request):
    return SIDES[request.param]


# ------------------------------------------------------------ scope

def test_a_symbol_in_scope_for_undated_problems_only():
    scope = Scope([])
    scope.undated.add("AAA")
    assert scope("AAA") and not scope("AAA", date(2015, 1, 5))


# ------------------------------------------------------------ rows

@pytest.mark.parametrize("purpose", ["Dividend - Rs 2 Per Share (Stock Split Revised)", "Dividend - Rs 2 Per Share", "Bonus 1:1",
                                     "Face Value Split From Rs 10 To Rs 5", "Capital Reduction", "Capital Reduction/ Dividend - Rs 2 Per Share", "Annual General Meeting", "Fv Chng"])
def test_a_row_tells_the_face_value_exactly_when_it_moves_the_reading(purpose):
    face, _ = ac.face_value_on(date(2015, 1, 5), "5", [(date(2015, 2, 2), purpose)], date(2016, 1, 1))
    assert ac.tells_face_value(purpose) is (face != 5.0)


@pytest.mark.parametrize("part, rest", [("Dividend - Rs 8 Per Share", "Special Dividend - Rs 8 Per Share"), ("Bonus 1:1", "Bonus 1:10")])
def test_a_part_that_is_also_inside_another_part(part, rest):
    record = Action("A", Kind.NO_EFFECT, date(2015, 1, 5), "x", row=f"{part}/ {rest}", part=part)
    assert ac.unnamed(record.row, [record]) == rest  # it stands once between separators: the other event still counts


def test_two_records_on_one_event_of_which_one_names_it():
    row = "Dividend - Rs 8 Per Share"
    records = [Action("A", Kind.NO_EFFECT, date(2015, 1, 5), "x", row=row, part=part) for part in (row, None)]
    assert ac.unnamed(row, records) == "" and ac.unnamed(row, records[::-1]) == ""


def test_a_part_the_row_does_not_have_beside_one_it_has():
    row = "Dividend - Rs 8 Per Share/ Bonus 1:4"
    records = [Action("A", Kind.NO_EFFECT, date(2015, 1, 5), "x", row=row, part=part) for part in ("Bonus 1:9", "Bonus 1:4")]
    assert ac.unnamed(row, records) is None and ac.unnamed(row, records[::-1]) is None


@pytest.mark.parametrize("kind", [Kind.DIVIDEND, Kind.NO_EFFECT])
def test_records_of_parts_that_are_no_two_events(kind):
    on, row = date(2015, 1, 5), "Dividend - Rs 8 Per Share"
    one = Action("A", kind, on, "x", row=row, amount=8.0 if kind is Kind.DIVIDEND else None, component="final" if kind is Kind.DIVIDEND else None)
    assert len(ac.resolve_records([one, replace(one, part=row)])) == 1  # one event, named once and once not
    if kind is Kind.NO_EFFECT:  # two parts that change nothing cannot disagree
        assert ac.resolve_records([replace(one, part="Bonus 1:4"), replace(one, part=row)])


def test_a_faulty_dividend_before_the_first_trade_is_no_problem():
    # no close it could adjust; the bonus of the same day still changes the share count
    rows = {d: Row("A", "EQ", 100.0, 100.0, 100.0, 1000, "INEA") for d in S[5:9]}
    faulty = Action("A", Kind.DIVIDEND, S[2], "x", amount=0.0)
    got = ac.security_events("A", rows, S[:9], [faulty, Action("A", Kind.BONUS, S[2], "x", a=1, b=1)])
    assert not got.problems and [(e.effective, e.g) for e in got.events] == [(S[2], 0.5)]


# ------------------------------------------------------------ 4: who may be meant by a symbol

def holders(symbol, trades, *changes):
    """trades: {ISIN: [(first session, symbol), ..., (end, None)]}; changes: (old, new, session)."""
    seen = sorted((S[i], name, isin) for isin, spells in trades.items() for (a, name), (b, _) in zip(spells, spells[1:]) for i in range(a, b))
    file = idn.SymbolChanges([idn.SymbolChange(a, b, S[i]) for a, b, i in changes])
    return loader.SymbolIndex(seen, idn.build_chains(seen, file, []), file).holders(symbol)


def test_two_changes_of_one_date_may_be_one_chain():
    # Q becomes P and R becomes Q on one date: the file alone does not say that R did not go through Q to P
    trades = {"I0": [(0, "Q"), (7, "P"), (12, None)], "I1": [(0, "R"), (7, "Q"), (12, None)]}
    assert holders("P", trades, ("Q", "P", 7), ("R", "Q", 7)) == {"I0", "I1"}


def test_a_company_that_takes_a_symbol_whose_holder_traded_under_it_for_one_day():
    # I1 is R on one session and P from the next; I0 becomes R a week later and is never P
    trades = {"I0": [(5, "Q"), (8, "R"), (12, None)], "I1": [(0, "R"), (1, "P"), (12, None)]}
    assert holders("P", trades, ("R", "P", 1), ("Q", "R", 8)) == {"I1"}


def test_a_company_that_traded_for_one_day_before_its_later_symbol():
    # I0 trades as Q on one session only and becomes P the next day, after which nothing trades
    i = next(i for i in range(5, 12) if (S[i + 1] - S[i]).days == 1)
    assert holders("P", {"I0": [(i, "Q"), (i + 1, None)], "I1": [(0, "R"), (12, None)]}, ("Q", "P", i + 1)) == {"I0"}


# ------------------------------------------------------------ the CASES file

def test_a_case_shows_the_records_of_its_own_company():
    m = world(flat(), {}, [Cessation("A", "cancelled", "s", effective=S[W])])
    name = lambda s, day: "SAME" if s in ("F1", "A") and day == S[W] else s
    by_id = Problem(Reason.UNMATCHED_SYMBOL, "x", "SAME", S[W], security="A")
    by_symbol = Problem(Reason.UNMATCHED_SYMBOL, "x", "A", S[W + 1])
    for p in (by_id, by_symbol):  # F1 comes first in the market and has no records
        assert [row[2] for row in cases.rows(m, name, [p], [])] == [f"cancelled record {S[W]}"]


# ------------------------------------------------------------ 10: a swap into the company itself

def test_a_record_of_another_kind_that_names_the_company_is_no_swap(side):
    # 30 in cash and a share that trades on at 70: 100
    m = world(lambda i: 100.0 if i <= W else 70.0 if i > W + 7 else None, {}, [reduction(W, acquirer="A"), suspended(S[W + 1])])
    assert returns(m, side) == near(0, 0, 0)


@pytest.mark.parametrize("dates", [(None, W), (W, None)])
def test_a_swap_into_the_own_shares_beside_an_undated_record(dates):
    first, second = (d and S[d] for d in dates)
    records = [replace(reduction(W), effective=first), replace(swap(S[W], acquirer="A"), effective=second), suspended(S[W])]
    found = {(p.reason, p.on) for p in simulator.walk(simulator.Data(world(flat(until=W), {}, records)), SIDES["benchmark"][0]).problems}
    assert (Reason.NO_ACQUIRER_CLOSE, second or S[E3]) in found  # an undated swap is shown on the execution that asks


# ------------------------------------------------------------ 11: a reduction, then a cancellation

@pytest.mark.parametrize("day", [E3, MARK])
def test_a_reduction_and_a_cancellation_on_the_day_of_an_execution(day):
    both_abort(world(flat(until=day), {}, [reduction(day), cancelled(day), suspended(S[day])]), Reason.SAME_DAY_ORDER)


def test_a_reduction_that_kept_trading_leaves_no_cash_to_a_cancellation(side):
    # one trade in the 5 sessions after W: the 30 went back into the shares (A5 §1), and all of it is lost
    m = world(lambda i: 100.0 if i < W else 70.0 if i == W + 2 else None, {}, [reduction(W), cancelled(W + 6), suspended(S[W + 3])])
    assert returns(m, side) == near(0, -side[1], 0)


def test_a_notice_without_an_effective_date_is_no_record_with_proceeds(side):
    notice = Cessation("A", "suspension", "notice", suspended=S[W + 1])
    m = world(flat(until=W + 1), {}, [reduction(W, share=MARK + 5), cancelled(MARK - 3), notice])
    a, b, c = returns(m, side)
    assert (1 + b) * (1 + c) == pytest.approx(1 - 0.7 * side[1])


def test_a_reduction_without_cash_before_the_cancellation_pays_nothing(side):
    # 30 on E1 + 2; half of the worthless-to-be shares go on E3 + 2, 62 days or more later
    first, second = reduction(E1 + 2, share=MARK + 9), reduction(E3 + 2, 0.0, 0.5, terms_dated=S[E3 + 1])
    m = world(flat(until=E1 + 3), {}, [first, second, cancelled(E3 + 6), suspended(S[E1 + 3])])
    got = returns(m, side)
    assert (1 + got[0]) * (1 + got[1]) * (1 + got[2]) == pytest.approx(1 - 0.7 * side[1])


# ------------------------------------------------------------ 12: ISIN changes

@pytest.mark.parametrize("until", [E, E + 1])
def test_an_old_isin_change_and_new_shares_that_never_trade(side, until):
    # 30 in cash; the new share is due after the mark and never closes again, so it is worth nothing (A6, 8)
    m = world(flat(until=until), {}, [reduction(E, share=MARK + 5), suspended(S[until])])
    assert returns(replace(m, link_dates={"A": {S[190]}}), side) == near(0, 0, -0.7 * side[1])


@pytest.mark.parametrize("share", [E, MARK])
def test_an_isin_change_after_the_delivery_does_not_touch_the_terms(share):
    # delivered by the mark: the holding's own rule (MISSING_ACTION) asks about later changes, not the record's
    m = world(lambda i: 100.0 if i <= E else 70.0 if i >= MARK + 9 else None, {}, [reduction(E, share=share), suspended(S[E + 1])])
    assert not reasons(replace(m, link_dates={"A": {S[MARK + 6]}}))


def test_a_swap_without_a_share_date_beside_an_isin_change():
    m = linked(190)
    m.cessations["A"] = [replace(c, share_date=None) if c.kind == "swap" else c for c in m.cessations["A"]]
    both_abort(m, Reason.MISSING_TERMS)


def test_an_isin_change_on_the_first_session_and_an_undated_document():
    both_abort(linked(0, terms_dated=None), Reason.MISSING_TERMS)


@pytest.mark.parametrize("turned", [False, True])
def test_a_second_equal_reduction_after_the_mark_competes_in_any_order(turned):
    # the same terms again 69 days later: both documents say 30 in cash, so 30 or 60 is not known (A9 §10)
    first = reduction(W, share=MARK + 9)
    records = [first, replace(first, effective=S[MARK + 12])]
    m = world(flat(until=W + 1), {}, [*records[::-1 if turned else 1], suspended(S[W + 1])])
    both_abort(m, Reason.CONFLICTING_EVIDENCE)
    assert ("A", records[1].effective) in {(p.symbol, p.on) for p in simulator.walk(simulator.Data(m), SIDES["benchmark"][0]).problems}


@pytest.mark.parametrize("part", [Part("cash", "p", 10.0, S[MARK + 5]), Part("security", "p", units=1.0, isin="INEP", series="P1")])
def test_a_part_nobody_can_settle_of_a_cancelled_company_that_trades_after_the_mark(part):
    # it trades on E, is cancelled the session after, and trades again two sessions after the mark
    m = world(lambda i: 100.0 if i < E else 70.0 if i == E or i >= MARK + 2 else None, {},
              [reduction(E, parts=(part,)), cancelled(E + 1), suspended(S[E])])
    both_abort(m, Reason.MISSING_TERMS)


# ------------------------------------------------------------ what the walk finds, and on which company and date

def walked(m):
    return simulator.walk(simulator.Data(m), SIDES["benchmark"][0])


def found(m):
    return {(p.reason, p.symbol, p.on) for p in walked(m).problems}


def test_a_cancelled_company_that_trades_again():
    both_abort(world(lambda i: 100.0 if i <= W or i >= W + 21 else None, {}, [cancelled(W + 3), suspended(S[W + 1])]), Reason.CONFLICTING_EVIDENCE)


def test_new_shares_of_a_reduction_that_were_cancelled_and_trade_again():
    # dark at E3, where the 30 in cash and the worthless new share replace the holding; both trade again by the mark
    m = world(lambda i: 100.0 if i <= W else 70.0 if i >= E3 + 2 else None, {}, [reduction(W, share=MARK + 9), cancelled(W + 6), suspended(S[W + 1])])
    both_abort(m, Reason.CONFLICTING_EVIDENCE)


@pytest.mark.parametrize("k, reason", [(0, Reason.SAME_DAY_ORDER), (3, Reason.NO_ACQUIRER_CLOSE)])
def test_a_swap_into_the_own_shares_and_a_reduction(k, reason):
    m = world(flat(until=W), {}, [reduction(W - k), swap(S[W], acquirer="A"), suspended(S[W])])
    assert found(m) == {(reason, "A", S[W])}


@pytest.mark.parametrize("change", [W - 10, 200])  # 200: on the date of the terms
def test_an_isin_change_since_the_terms_of_a_cash_record(change):
    record = Cessation("A", "cash", "s", effective=S[W], cash_per_share=100.0, cash_date=S[W], terms_dated=DOC)
    m = replace(world(flat(until=W), {}, [record, suspended(S[W])]), link_dates={"A": {S[change]}})
    assert found(m) == {(Reason.MISSING_TERMS, "A", S[W])}


def test_an_acquirer_without_a_close_is_a_problem_of_the_old_company():
    m = world(flat(until=W), {"ACQ": flat(50.0, start=W + 20)}, [swap(S[W], 2.0), suspended(S[W])])
    assert found(replace(m, link_dates={"ACQ": {S[190]}})) == {(Reason.NO_ACQUIRER_CLOSE, "A", S[W])}


def test_a_reduction_on_the_day_the_shares_were_bought():
    both_abort(world(flat(until=E1 + 1), {}, [reduction(E1), suspended(S[E1 + 1])]), Reason.EFFECTIVE_ON_EXECUTION)


def test_a_swap_before_the_mark_that_a_cancellation_follows_after_it():
    # the terms are from before a split of the old shares, and nothing says that they count it
    m = world(steps((0, 100.0), (E3 + 3, 50.0), until=E3 + 9), {"ACQ": flat()},
              [swap(S[E3 + 14]), cancelled(MARK + 8), suspended(S[E3 + 9])], actions={"A": [split("A", E3 + 3)]})
    both_abort(m, Reason.MISSING_TERMS)


def test_a_reduction_to_nothing_before_the_mark(side):
    assert returns(world(flat(until=E3 + 3), {}, [reduction(E3 + 2, 0.0, 0.0), suspended(S[E3 + 3])]), side) == near(0, 0, -side[1])


# ------------------------------------------------------------ which dates are in scope

@pytest.mark.parametrize("share", [W, E3])
def test_shares_of_a_swap_are_held_until_the_sale(share):
    # delivered and sold at E3: ACQ is on no list, and what happens to it later is nobody's problem
    m = world(flat(until=W), {"ACQ": flat(50.0)}, [swap(S[W], 2.0, S[share]), suspended(S[W])])
    assert walked(m).held["ACQ"] == [(S[E2], S[E3])]


def test_shares_worth_their_close_on_the_mark_are_not_held():
    m = world(flat(until=MARK), {"ACQ": flat(50.0)}, [swap(S[MARK], 2.0), suspended(S[MARK])])
    assert "ACQ" not in walked(m).held


def test_the_close_that_values_a_claim_five_sessions_later_is_in_scope():
    monday = next(i for i in range(E2 + 1, E3) if S[i].weekday() == 0)
    m = world(flat(until=monday), {"ACQ": lambda i: None if monday - 3 <= i < monday + 5 else 50.0},
              [swap(S[monday] - timedelta(1), 2.0), suspended(S[monday])])
    assert span(m) == (DOC, S[monday + 5])


def test_shares_dated_before_the_swap_are_due_on_its_effective_session():
    m = world(flat(until=E3 + 9), {"ACQ": flat(50.0)}, [swap(S[E3 + 14], 2.0, S[E3]), suspended(S[E3 + 9])])
    assert span(m) == (DOC, S[E3 + 14])


def test_the_terms_of_a_cash_record_before_the_mark_are_in_scope():
    record = Cessation("A", "cash", "s", effective=S[E3 + 4], cash_per_share=100.0, cash_date=S[E3 + 4], terms_dated=DOC)
    assert span(world(flat(until=E3 + 4), {}, [record, suspended(S[E3 + 4])]), "A") == (DOC, S[E3 + 4])


def test_an_old_company_that_trades_after_the_mark_leaves_its_claim_in_scope():
    m = world(lambda i: 100.0 if i < E3 + 5 or i >= MARK + 7 else None, {"ACQ": flat(50.0)}, [swap(S[E3 + 5], 2.0), suspended(S[E3 + 5])])
    assert span(m) == (DOC, S[E3 + 5])


# ------------------------------------------------------------ own reductions around the mark

def test_the_scope_of_new_shares_that_are_not_delivered_by_the_mark():
    m = world(flat(until=E + 1), {}, [reduction(E, share=MARK + 5), suspended(S[E + 1])])
    assert span(m, "A") == (DOC, S[MARK])


def test_a_record_after_the_mark_of_a_name_that_trades_at_the_mark(side):
    # 30 in cash and a share worth 70 when the reduction is booked; it trades again, so the cash merger after the mark is not used
    later = Cessation("A", "cash", "s", effective=S[MARK + 3], cash_per_share=50.0, cash_date=S[MARK + 3], terms_dated=DOC)
    m = world(lambda i: 100.0 if i < W else 70.0 if i == W or i >= E3 + 5 else None, {}, [reduction(W, share=MARK + 9), later, suspended(S[W + 1])])
    assert returns(m, side) == near(0, 0, 0)


def test_a_cancellation_on_the_last_day_of_the_data(side):
    # 30 in cash; the new share, not delivered by the mark, closes at 70 after it and is cancelled on the last day read
    m = world(lambda i: 100.0 if i < E else 70.0 if i in (E, MARK + 12) else None, {},
              [reduction(E, share=MARK + 5), cancelled(len(S) - 1), suspended(S[E + 1])])
    assert returns(m, side) == near(0, 0, -0.7 * side[1])


def dividend(i, amount):
    return Action("A", Kind.DIVIDEND, S[i], "x", amount=amount)


@pytest.mark.parametrize("share", [E, MARK + 5])
@pytest.mark.parametrize("day, amount, cash", [(E - 1, 10.0, 27.0), (E + 1, 7.0, 30.0)])
def test_a_dividend_beside_a_reduction_with_no_later_close(side, share, day, amount, cash):
    # the new shares never trade: only the cash of the shares held before E counts. 10 a share on E - 1 make 100/90 shares of 90
    price = lambda i: None if i >= E else 90.0 if i >= day else 100.0
    m = world(price, {}, [reduction(E, cash, share=share), suspended(S[E])], actions={"A": [dividend(day, amount)]})
    assert returns(m, side) == near(0, 0, -0.7 * side[1])


def test_a_split_between_the_mark_and_a_reduction_of_a_dark_name(side):
    # two shares for one after the mark, then 15 in cash for each: 30
    m = world(flat(until=E), {}, [reduction(MARK + 9, 15.0, terms_dated=S[MARK + 6]), suspended(S[E])], actions={"A": [split("A", MARK + 4)]})
    assert returns(m, side) == near(0, 0, -0.7 * side[1])


def test_an_isin_change_and_a_trade_after_the_mark():
    m = world(lambda i: 100.0 if i < E else 70.0 if i == E or i >= MARK + 9 else None, {}, [reduction(E, share=MARK + 1), suspended(S[E + 1])])
    both_abort(replace(m, link_dates={"A": {S[MARK + 6]}}), Reason.MISSING_TERMS)


@pytest.mark.parametrize("back", [None, MARK + 12])
def test_the_cash_of_a_reduction_after_the_mark_is_kept_when_the_name_is_cancelled(side, back):
    # A12, 11: 30 in cash, effective before the cancellation, and a share worth 0; whether it traded in between changes nothing
    m = world(lambda i: 100.0 if i < E else 70.0 if i in (MARK + 2, back) else None, {},
              [reduction(MARK + 2), cancelled(MARK + 20), suspended(S[E])])
    assert returns(m, side) == near(0, 0, -0.7 * side[1])


def test_shares_bought_long_after_a_reduction_get_none_of_its_cash(side):
    m = world(lambda i: 100.0 if i < 30 else 70.0 if i == 30 or 40 <= i < W else None, {}, [reduction(30, terms_dated=S[20]), cancelled(W + 3), suspended(S[W])])
    assert returns(m, side) == near(0, -side[1], 0)


def test_the_cash_of_a_reduction_is_paid_once(side):
    # booked and delivered at E3, still dark, and cancelled before the mark: 30, and not 30 again
    m = world(flat(until=W + 1), {}, [reduction(W), cancelled(E + 2), suspended(S[W + 1])])
    _, b, c = returns(m, side)
    assert (1 + b) * (1 + c) == pytest.approx(1 - 0.7 * side[1])


def test_new_shares_cancelled_between_two_executions_before_their_delivery(side):
    m = world(lambda i: 100.0 if i < E1 + 2 else 70.0 if i == E1 + 2 else None, {},
              [reduction(E1 + 2, share=E2 + 9), cancelled(E2 + 5), suspended(S[E1 + 3])])
    assert returns(m, side) == near(0, -0.7 * side[1], 0)
    assert walked(m).held["A"] == [(S[E1], S[E2])]


# ------------------------------------------------------------ up to which date the walk asks what trading confirms
# a scheme row changes the share count only if the company keeps trading, which nobody knows of a dark one

@pytest.mark.parametrize("share", [E + 5, MARK + 5])
def test_a_scheme_after_the_reduction_of_a_company_cancelled_since(side, share):
    m = world(flat(until=E + 1), {}, [reduction(E, share=share), cancelled(E + 6), suspended(S[E + 1])], scheme_dates={"A": {S[E + 3]}})
    assert returns(m, side) == near(0, 0, -0.7 * side[1])  # the shares are worth 0 whatever their number


def test_a_scheme_after_the_mark_of_new_shares_that_never_trade(side):
    m = world(flat(until=E + 1), {}, [reduction(E, share=MARK + 5), suspended(S[E + 1])], scheme_dates={"A": {S[MARK + 2]}})
    assert returns(m, side) == near(0, 0, -0.7 * side[1])


def test_a_scheme_between_the_later_close_and_the_delivery():
    # the close of MARK + 2 values the new shares of MARK + 9: does a claim on 1 share mean 1 share after the scheme?
    m = world(lambda i: 100.0 if i <= E or i == MARK + 2 else None, {}, [reduction(E, share=MARK + 9), suspended(S[E + 1])], scheme_dates={"A": {S[MARK + 5]}})
    both_abort(m, Reason.EFFECTIVE_ON_EXECUTION)


@pytest.mark.parametrize("back", [MARK + 4, MARK + 12])
def test_a_scheme_after_new_shares_were_delivered_on_the_mark(side, back):
    # its row is not read: the name trades again at once, or the reduction within 60 days governs (A5 §1)
    m = world(lambda i: 100.0 if i < E else 70.0 if i in (E, back) else None, {}, [reduction(E, share=MARK), suspended(S[E + 1])],
              scheme_dates={"A": {S[MARK + 2]}})
    assert returns(m, side) == near(0, 0, 0)


@pytest.mark.parametrize("again", [None, MARK + 12])
def test_a_reduction_before_the_mark_with_its_first_close_after_it_stops(again):
    # dark on the mark, trading 4 sessions after the effective date: an ordinary action, or a claim? A9 §10 stops, with a scheme row or without
    m = world(lambda i: 100.0 if i < E else 70.0 if i in (MARK + 2, again) else None, {}, [reduction(MARK - 2, share=MARK - 1), suspended(S[E])],
              scheme_dates={"A": {S[MARK + 1]}})
    both_abort(m, Reason.EFFECTIVE_ON_EXECUTION)


def test_a_scheme_of_the_acquirer_after_the_mark(side):
    m = world(flat(until=E + 1), {"ACQ": flat()}, [swap(S[E], share=S[MARK + 9]), suspended(S[E + 1])], scheme_dates={"ACQ": {S[MARK + 3]}})
    assert returns(m, side) == near(0, 0, 0)  # worth ACQ's close of E, delivered or not (A4 §8b)


# ------------------------------------------------------------ records beside the company's own reduction

def cash(on, **given):
    return Cessation("A", "cash", "s", effective=S[on], cash_per_share=50.0, cash_date=S[on], terms_dated=DOC, **given)


@pytest.mark.parametrize("dies", [E + 3, MARK])
def test_a_later_cancellation_of_the_old_company_leaves_the_claim_on_the_acquirer(side, dies):
    # booked at E3 as one share of ACQ at 100, not yet delivered; A12, 11 is about a company's own reduction only
    m = world(flat(until=W + 1), {"ACQ": flat()}, [swap(S[W], share=S[MARK + 5]), cancelled(dies), suspended(S[W + 1])])
    assert returns(m, side) == near(0, 0, 0)


@pytest.mark.parametrize("share", [E, MARK - 2])
@pytest.mark.parametrize("start", [W, E])
def test_a_cash_record_on_the_session_of_the_cancellation(start, share):
    m = world(flat(until=start + 1), {}, [reduction(start, share=share), cash(E + 6), cancelled(E + 6), suspended(S[start + 1])])
    both_abort(m, Reason.CONFLICTING_EVIDENCE)


def test_an_isin_change_of_the_company_that_pays_cash(side):
    # 50 in cash: how many shares the buyer has does not matter
    m = world(flat(until=E + 1), {"ACQ": flat()}, [cash(E, acquirer="ACQ"), suspended(S[E + 1])])
    assert returns(replace(m, link_dates={"ACQ": {S[E - 2]}}), side) == near(0, 0, -0.5 * side[1])


def test_a_cancellation_after_the_execution_that_booked_the_reduction(side):
    # booked and delivered at E2: 30 in cash, 70 in shares that never trade; cancelled before E3
    m = world(lambda i: 100.0 if i < E1 + 2 else 70.0 if i == E1 + 2 else None, {}, [reduction(E1 + 2), cancelled(E2 + 5), suspended(S[E1 + 3])])
    assert returns(m, side) == near(0, -0.7 * side[1], 0)


def test_a_reduction_of_a_trading_name_before_its_cancellation(side):
    # 30 at E2; the undelivered new shares trade from E2 + 3, a second reduction is an ordinary action (A5 §1), then all is cancelled
    m = world(lambda i: 100.0 if i < E1 + 2 else 70.0 if i == E1 + 2 or E2 + 3 <= i < MARK - 5 else None, {},
              [reduction(E1 + 2, share=MARK + 5), reduction(MARK - 8, 10.0), cancelled(MARK - 3), suspended(S[E1 + 3]), suspended(S[MARK - 5])])
    assert returns(m, side) == near(0, 0, -0.7 * side[1])


@pytest.mark.parametrize("records, kind", [([reduction(E1 + 2), cancelled(E1 + 5)], "own cash"), ([cancelled(E1 + 2)], "cancelled"),
                                           ([cash(E1 + 2)], "cash"), ([swap(S[E1 + 2])], "swap")])
def test_a_name_that_trades_at_a_later_execution_after_its_record_stops(records, kind):
    # gone at E2, and it trades again from E3
    m = world(lambda i: 100.0 if i < E1 + 2 else 70.0 if i == E1 + 2 or i >= E3 else None, {"ACQ": flat()}, [*records, suspended(S[E1 + 3])])
    both_abort(m, Reason.CONFLICTING_EVIDENCE)


def test_a_reduction_after_the_mark_of_a_name_that_trades_again_is_worth_its_first_close(side):
    # A5, last reading: valued by the first close after the mark, 70, so the 30 in cash is not added
    m = world(lambda i: 100.0 if i < E else 70.0 if i in (MARK + 2, MARK + 12) else None, {}, [reduction(MARK + 2), suspended(S[E])])
    assert returns(m, side) == near(0, 0, -0.3 * side[1])


def test_two_records_are_a_conflict_also_when_the_acquirer_never_closes():
    m = world(flat(until=W + 1), {}, [swap(S[W]), reduction(E3), suspended(S[W + 1])])
    both_abort(m, Reason.CONFLICTING_EVIDENCE)


def test_a_company_that_trades_on_the_mark_after_its_cancellation_is_named():
    m = world(lambda i: 100.0 if i < E else 70.0 if i == E or i == MARK else None, {}, [reduction(E), cancelled(E + 5), suspended(S[E + 1])])
    assert ("A", S[MARK]) in {(p.symbol, p.on) for p in walked(m).problems if p.reason is Reason.CONFLICTING_EVIDENCE}


def test_a_reduction_on_the_mark_is_in_scope_from_its_document_on():
    m = world(flat(until=E), {}, [reduction(MARK, share=MARK + 9), cancelled(MARK + 2), suspended(S[E])])
    assert ("A", DOC) in {(s, first) for s, first, _ in walked(m).basis}


def test_a_trade_right_after_a_reduction_and_its_cancellation_after_the_mark(side):
    # it kept trading (A5 §1), so the reduction is an ordinary action and the cancellation takes its cash as well (A12, 11)
    m = world(lambda i: 100.0 if i < E else 70.0 if i == MARK + 5 else None, {}, [reduction(MARK + 2), cancelled(MARK + 3), suspended(S[E])])
    assert returns(m, side) == near(0, 0, -side[1])
