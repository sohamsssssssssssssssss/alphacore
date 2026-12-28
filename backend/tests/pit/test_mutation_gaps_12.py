"""Boundaries of Amendment 12 on made-up markets that mutants of the changed lines survived. See test_amendment_12."""
from dataclasses import replace
from datetime import date

import pytest

from experiments.pit import actions as ac
from experiments.pit import cases, loader, simulator
from experiments.pit import identity as idn
from experiments.pit.aborts import PitAbort, Problem, Reason, Scope
from experiments.pit.actions import Action, Kind
from experiments.pit.bhavcopy import Row
from experiments.pit.inputs import Cessation, Part

from .test_amendment_10 import DOC, E3, MARK, S, W, flat, near, reasons, returns, steps, suspended, swap, world
from .test_amendment_12 import E, E1, SIDES, both_abort, cancelled, linked, reduction, split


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
