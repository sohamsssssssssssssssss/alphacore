"""Boundaries of Amendment 12 on made-up markets that mutants of the changed lines survived. See test_amendment_12."""
from dataclasses import replace
from datetime import date

import pytest

from experiments.pit import actions as ac
from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason, Scope
from experiments.pit.actions import Action, Kind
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
                                     "Face Value Split From Rs 10 To Rs 5", "Capital Reduction", "Annual General Meeting", "Fv Chng"])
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
