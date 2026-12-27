"""Amendment 12 on made-up markets: swaps, reductions and cancellations. The world is that of test_amendment_10."""
from dataclasses import replace
from datetime import timedelta

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.inputs import Cessation

from .test_fuzz import E1
from .test_amendment_10 import (DOC, SIDES, E2, E3, MARK, S, W, flat, fuzz, near, reasons, returns, steps, suspended,
                                swap, world)

E = E3 + 3  # a session between the last rebalance and the mark


@pytest.fixture(params=SIDES)
def side(request):
    return SIDES[request.param]


def split(who, i, old=1, new=2):
    return Action(who, Kind.SPLIT, S[i], "x", old_shares=old, new_shares=new)


def both_abort(m, reason):
    """Phase 1 finds it, and the simulator does not go on without it."""
    assert reason in reasons(m), fuzz.walk(m)
    with pytest.raises(PitAbort):
        simulator.simulate(m, SIDES["benchmark"][0])


# ------------------------------------------------------------ 1: dates before the effective session

@pytest.mark.parametrize("share", [W - 6, W - 3, W - 1, W])
def test_an_acquirer_split_before_the_effective_session_is_not_credited(side, share):
    # terms written after the split of W - 3: 2 ACQ at 50 for one A at 100. Whatever the share date, 100 -> 100.
    m = world(flat(until=W), {"ACQ": steps((0, 100.0), (W - 3, 50.0))},
              [swap(S[W], 2.0, S[share], terms_dated=S[W - 2]), suspended(S[W])], actions={"ACQ": [split("ACQ", W - 3)]})
    assert returns(m, side) == near(0, 0, 0)


def reduction(i, cash=30.0, ratio=1.0, share=None, terms_dated=DOC, **kw):
    return Cessation("A", "reduction", "s", effective=S[i], ratio=ratio, cash_per_share=cash, cash_date=cash and S[i] or None,
                     share_date=S[share or i], terms_dated=terms_dated, **kw)


def test_a_reduction_whose_name_resumes_only_after_the_mark_is_as_on_main(side):
    # not a shape of Amendment 12: the new shares due by the mark are no purchase of the holder's
    m = world(lambda i: None if E < i <= MARK + 5 else 100.0 if i < E else 70.0, {}, [reduction(E), suspended(S[E + 1])])
    assert returns(m, side) == near(0, 0, 0)


def test_an_own_split_before_a_cash_reduction_is_not_credited_twice(side):
    # 200, split 1:2 on W - 3 -> 100; one new share and 10 in cash on W, trading again at 90 after W + 7
    price = lambda i: None if W < i <= W + 7 else 200.0 if i < W - 3 else 100.0 if i < W else 90.0
    m = world(price, {}, [reduction(W, 10.0, share=W - 6, terms_dated=S[W - 2]), suspended(S[W + 1])],
              actions={"A": [split("A", W - 3)]})
    assert returns(m, side) == near(0, 0, 0)


# ------------------------------------------------------------ 2: scope of the terms

def span(m, name="ACQ"):
    walk = simulator.walk(simulator.Data(m), SIDES["benchmark"][0])
    found = [(a, b) for who, a, b in walk.claims + walk.basis if who == name]
    return min(a for a, _ in found), max(b for _, b in found)


def test_a_plain_swap_is_in_scope_from_its_terms_to_delivery():
    m = world(flat(until=W), {"ACQ": flat(50.0)}, [swap(S[W], 2.0, S[W + 4]), suspended(S[W])])
    assert span(m) == (DOC, S[W + 4])


def test_terms_dated_after_delivery_or_undated_widen_the_scope():
    for dated, want in ((S[W + 30], (S[W], S[W + 30])), (None, (S[0], S[-1]))):
        m = world(flat(until=W), {"ACQ": flat(50.0)}, [swap(S[W], 2.0, terms_dated=dated), suspended(S[W])])
        assert span(m) == want == span(m, "A")


def test_a_cash_record_has_the_scope_of_its_terms():
    record = Cessation("A", "cash", "s", effective=S[W], cash_per_share=100.0, cash_date=S[W], terms_dated=DOC)
    m = world(flat(until=W), {}, [record, suspended(S[W])])
    assert span(m, "A")[0] == DOC


def test_an_own_reduction_has_the_scope_of_its_terms():
    price = lambda i: None if W <= i <= W + 7 else 100.0
    m = world(lambda i: None if W < i <= W + 7 else 100.0 if i <= W else 70.0, {}, [reduction(W), suspended(S[W + 1])])
    assert span(m, "A")[0] == DOC


# ------------------------------------------------------------ 7: the five sessions after the effective one

@pytest.mark.parametrize("late, ok", [(0, True), (4, True), (5, True), (6, False)])
def test_the_five_sessions_of_a_closed_day_date(side, late, ok):
    monday = next(i for i in range(E2 + 1, E3) if S[i].weekday() == 0)
    m = world(flat(until=monday), {"ACQ": lambda i: None if monday - 3 <= i < monday + late else 50.0},
              [swap(S[monday] - timedelta(1), 2.0), suspended(S[monday])])
    if ok:
        assert returns(m, side) == near(0, 0, 0)
    else:
        both_abort(m, Reason.NO_ACQUIRER_CLOSE)


# ------------------------------------------------------------ 9: valued at the mark

def opens_low(m, i, price=40.0):
    rows = dict(m.rows["ACQ"])
    rows[S[i]] = replace(rows[S[i]], open=price)
    return replace(m, rows={**m.rows, "ACQ": rows})


@pytest.mark.parametrize("effective, dark", [(MARK, ()), (MARK - 2, (MARK - 2, MARK - 1)), (MARK - 5, range(MARK - 5, MARK))])
def test_a_claim_valued_on_the_mark_takes_that_close(side, effective, dark):
    # ACQ opens the mark at 40 and closes it at 50: 2 x 50 = 100
    m = world(flat(until=effective), {"ACQ": lambda i: None if i in dark else 50.0}, [swap(S[effective], 2.0), suspended(S[effective])])
    assert returns(opens_low(m, MARK), side) == near(0, 0, 0)


def test_a_claim_valued_before_the_mark_is_delivered_and_marked_at_the_open(side):
    m = world(flat(until=MARK - 1), {"ACQ": flat(50.0)}, [swap(S[MARK - 1], 2.0), suspended(S[MARK - 1])])
    assert returns(opens_low(m, MARK), side) == near(0, 0, -0.2 * side[1])


def test_a_first_close_after_the_mark_values_the_claim(side):
    m = world(flat(until=MARK - 1), {"ACQ": lambda i: None if MARK - 1 <= i < MARK + 2 else 50.0 if i <= MARK + 2 else 70.0},
              [swap(S[MARK - 1], 2.0), suspended(S[MARK - 1])])
    assert returns(m, side) == near(0, 0, 0)


# ------------------------------------------------------------ 10: a swap that names the company itself

@pytest.mark.parametrize("effective, until, share", [(W, W, W), (W, W + 1, W), (W, W + 1, MARK + 5), (MARK - 2, MARK - 2, MARK - 2),
                                                     (MARK + 2, MARK - 1, MARK + 2), (MARK - 3, MARK - 2, MARK + 5)])
def test_a_swap_into_the_company_itself_aborts(effective, until, share):
    both_abort(world(flat(until=until), {}, [swap(S[effective], 1.0, S[share], acquirer="A"), suspended(S[until])]),
               Reason.NO_ACQUIRER_CLOSE)


# ------------------------------------------------------------ 11: a reduction, then a cancellation

def cancelled(i):
    return Cessation("A", "cancelled", "s", effective=S[i])


@pytest.mark.parametrize("first, then, until, month", [
    (W, W + 5, W + 1, 1), (W, W + 5, W, 1), (E, E + 5, E + 1, 2), (W, W + 1, W + 1, 1), (W, E3, W + 1, 1),
    (MARK - 3, MARK, MARK - 3, 2)])
def test_the_cash_of_a_reduction_survives_a_later_cancellation(side, first, then, until, month):
    # 30 of 100 is paid, the share is worth nothing
    want = [0, 0, 0]
    want[month] = -0.7 * side[1]
    assert returns(world(flat(until=until), {}, [reduction(first), cancelled(then), suspended(S[until])]), side) == near(*want)


@pytest.mark.parametrize("share", [W, E3 + 2, E3 + 9])
def test_a_cancellation_after_the_reduction_was_booked(side, share):
    # booked at E3 as 30 in cash and a share still worth its close of W, 100; cancelled between E3 and the mark
    m = world(flat(until=W + 1), {}, [reduction(W, share=share), cancelled(E3 + 4), suspended(S[W + 1])])
    w = side[1]
    if share == W:  # delivered at E3: dark there, carried
        assert returns(m, side)[1] == pytest.approx(0.3 * w)
    # the 30 may have been put to work at E3 in flat names: what is lost is the 100 of the share
    got = returns(m, side)
    assert (1 + got[1]) * (1 + got[2]) == pytest.approx(1 - 0.7 * w)


def test_resumed_and_cancelled_in_one_interval(side):
    price = lambda i: 100.0 if i <= W else 70.0 if W + 8 <= i < W + 11 else None
    m = world(price, {}, [reduction(W), cancelled(W + 11), suspended(S[W + 1])])
    assert returns(m, side) == near(0, -0.7 * side[1], 0)


def test_a_reduction_and_a_cancellation_on_one_session_abort():
    m = world(flat(until=W + 1), {}, [reduction(W), cancelled(W), suspended(S[W + 1])])
    both_abort(m, Reason.SAME_DAY_ORDER)


def test_a_reduction_after_the_cancellation_pays_nothing(side):
    m = world(flat(until=W), {}, [cancelled(W), reduction(W + 4), suspended(S[W])])
    assert returns(m, side) == near(0, -side[1], 0)


def test_a_reduction_and_a_cancellation_after_the_mark(side):
    m = world(flat(until=MARK - 1), {}, [reduction(MARK + 2), cancelled(MARK + 6), suspended(S[MARK - 1])])
    assert returns(m, side) == near(0, 0, -0.7 * side[1])


def test_a_split_after_the_reduction_does_not_multiply_its_cash(side):
    m = world(flat(until=W + 1), {}, [reduction(W), cancelled(W + 9), suspended(S[W + 1])],
              actions={"A": [split("A", W + 4)]})
    assert returns(m, side) == near(0, -0.7 * side[1], 0)


@pytest.mark.parametrize("ratio, cash", [(1.0, 30.0), (0.5, 0.0)])
def test_a_reduction_on_the_session_of_a_swap_into_the_own_shares(ratio, cash):
    records = [swap(S[E], 1.0, S[MARK + 5], acquirer="A"), reduction(E, cash, ratio), suspended(S[E + 1])]
    both_abort(world(flat(until=E + 1), {}, records), Reason.SAME_DAY_ORDER)


def test_shares_owed_by_another_claim_when_the_company_is_cancelled_still_abort():
    # A9 §10 stays for claims of other companies: ACQ is cancelled while its shares are due
    m = world(flat(until=W), {"ACQ": flat(50.0, until=E3 + 3)}, [swap(S[W], 2.0, S[E3 + 6]), suspended(S[W])])
    m.cessations["ACQ"] = [Cessation("ACQ", "cancelled", "s", effective=S[E3 + 3])]
    both_abort(m, Reason.EFFECTIVE_ON_EXECUTION)


# ------------------------------------------------------------ 12: a split of the acquirer

@pytest.mark.parametrize("share", [W, MARK + 5])
@pytest.mark.parametrize("start", [0, W + 3])
def test_an_acquirer_split_before_the_close_that_values_the_claim(side, start, share):
    # ACQ splits 1:2 on W + 2 and closes at 50 on W + 3, with or without an earlier close at 100
    price = lambda i: None if i < start or W - 1 <= i < W + 3 else 100.0 if i < W else 50.0
    m = world(flat(until=W), {"ACQ": price}, [swap(S[W], 1.0, S[share]), suspended(S[W])],
              actions={"ACQ": [split("ACQ", W + 2)]})
    if start and share == W:  # a new holding with no 63 sessions of volume cannot be sold at E3
        assert reasons(m) == {Reason.NO_ADV}
    else:
        assert returns(m, side) == near(0, 0, 0)


def test_a_split_before_the_first_close_without_terms_aborts():
    bad = Action("ACQ", Kind.SPLIT, S[W + 2], "x")
    m = world(flat(until=W), {"ACQ": flat(50.0, start=W + 3)}, [swap(S[W], 1.0, S[MARK + 5]), suspended(S[W])],
              actions={"ACQ": [bad]})
    assert Reason.MISSING_TERMS in {p.reason for p in simulator.security_events(m, "ACQ").problems}


def linked(i, confirmed="", share=None, who="ACQ", **kw):
    m = world(flat(until=W), {"ACQ": flat(50.0, start=kw.pop("start", 0))},
              [swap(S[W], 2.0, S[share] if share else None, basis_confirmed=confirmed, **kw), suspended(S[W])])
    return replace(m, link_dates={who: {S[i]}})


@pytest.mark.parametrize("who, i, confirmed, share, stops", [
    ("ACQ", W - 9, "", None, True), ("ACQ", W, "", None, True), ("ACQ", W + 2, "", W + 6, True),
    ("ACQ", 190, "", None, False), ("ACQ", W + 8, "", W + 6, False),
    ("A", W - 9, "", None, True), ("A", 190, "", None, False),
    ("ACQ", W - 9, "letter", None, False), ("ACQ", W, "letter", None, False), ("A", W - 9, "letter", None, False),
    ("ACQ", W + 1, "letter", W + 6, True), ("ACQ", W + 6, "letter", W + 6, True), ("ACQ", W + 7, "letter", W + 6, False)])
def test_a_split_known_only_from_an_isin_change(who, i, confirmed, share, stops):
    m = linked(i, confirmed, share, who)
    if stops:
        both_abort(m, Reason.MISSING_TERMS)
    else:
        assert not reasons(m)


@pytest.mark.parametrize("i, confirmed, stops", [(W + 9, "", True), (W + 9, "c", False), (W + 12, "c", False), (W + 13, "", True),
                                                 (W + 13, "c", True), (W + 14, "", False)])
def test_an_isin_change_of_an_acquirer_that_waits_counts_up_to_its_first_close(i, confirmed, stops):
    m = linked(i, confirmed, listing_date=S[W + 12], listing_source="c", start=W + 12)
    assert reasons(m) == ({Reason.MISSING_TERMS} if stops else set())


@pytest.mark.parametrize("dated, i, stops", [(None, 3, True), (S[W + 9], W + 5, True), (S[W + 9], W + 10, False)])
def test_an_isin_change_and_a_document_that_is_undated_or_later(dated, i, stops):
    assert bool(reasons(linked(i, terms_dated=dated))) is stops


def test_an_isin_change_beside_a_cash_record():
    record = Cessation("A", "cash", "s", effective=S[W], cash_per_share=100.0, cash_date=S[W], terms_dated=DOC)
    m = replace(world(flat(until=W), {}, [record, suspended(S[W])]), link_dates={"A": {S[W - 9]}})
    both_abort(m, Reason.MISSING_TERMS)


# ------------------------------------------------------------ found in review

def test_a_later_record_of_the_company_after_its_booked_reduction():
    # 30 in cash and one new share, then a cash merger at 50 after the mark: 80, not 30. A9 §10 aborts on two records.
    later = Cessation("A", "cash", "s", effective=S[MARK + 9], cash_per_share=50.0, cash_date=S[MARK + 12], terms_dated=DOC)
    for share in (MARK - 4, MARK + 6):
        for first in (W, MARK - 5):
            m = world(flat(until=first + 1), {}, [reduction(first, share=share), later, suspended(S[first + 1])])
            both_abort(m, Reason.CONFLICTING_EVIDENCE)


def test_new_shares_undelivered_at_the_mark_and_cancelled_after_it(side):
    # valued as delivered ones are (A6, 8): a cancellation comes before a later close
    price = lambda i: 100.0 if i <= MARK - 5 else 70.0 if MARK + 6 <= i < MARK + 12 else None
    m = world(price, {}, [reduction(MARK - 5, share=MARK + 4), cancelled(MARK + 12), suspended(S[MARK - 4])])
    assert returns(m, side) == near(0, 0, -0.7 * side[1])


def test_a_second_reduction_between_the_first_and_the_cancellation_aborts():
    second = reduction(E3 + 2, 10.0, terms_dated=S[E3 + 1])
    first = reduction(E1 + 2, share=MARK + 9)  # 62 days before the second: no conflict by A4 §9
    m = world(flat(until=E1 + 3), {}, [first, second, cancelled(E3 + 6), suspended(S[E1 + 3])])
    with pytest.raises(PitAbort):
        simulator.simulate(m, SIDES["benchmark"][0])
    assert reasons(m)


def test_an_unknown_split_before_the_first_close_after_the_mark_aborts():
    price = lambda i: 100.0 if i <= W else 35.0 if i >= MARK + 9 else None
    m = world(price, {}, [reduction(W, share=MARK + 4), suspended(S[W + 1])])
    both_abort(replace(m, link_dates={"A": {S[MARK + 6]}}), Reason.MISSING_TERMS)


def test_an_acquirer_with_an_isin_change_and_no_close_is_listed_not_raised():
    m = world(flat(until=W), {"ACQ": lambda i: 50.0 if i < W - 2 or i > W + 9 else None},
              [swap(S[W], 2.0, basis_confirmed="letter"), suspended(S[W])])
    found = simulator.walk(simulator.Data(replace(m, link_dates={"ACQ": {S[W + 2]}})), SIDES["benchmark"][0]).problems
    assert Reason.NO_ACQUIRER_CLOSE in {p.reason for p in found}


def test_the_sensitivity_sells_the_resumed_share_before_its_cancellation():
    # 30 in cash and a share last traded at 70: the sensitivity exits at that close (A2 §1, A5 last case)
    price = lambda i: 100.0 if i <= W else 70.0 if W + 8 <= i < W + 11 else None
    m = world(price, {}, [reduction(W), cancelled(W + 11), suspended(S[W + 1])])
    assert not simulator.walk(simulator.Data(m), SIDES["benchmark"][0], True).problems
    got = simulator.simulate(m, SIDES["benchmark"][0], last_close_exit=True)
    assert list(got.returns) == pytest.approx([0, 0, 0], abs=2e-3)


def test_a_split_between_a_reduction_and_the_mark_does_not_multiply_its_cash(side):
    for end in ([], [cancelled(MARK + 6)]):
        m = world(flat(until=E), {}, [reduction(E), *end, suspended(S[E])], actions={"A": [split("A", E + 3)]})
        assert returns(m, side) == near(0, 0, -0.7 * side[1])


def test_a_link_before_the_data_does_not_doubt_undated_terms(side):
    m = world(flat(until=W), {"ACQ": flat(50.0)}, [swap(S[W], 2.0, terms_dated=None), suspended(S[W])])
    assert returns(replace(m, link_dates={"ACQ": {S[0] - timedelta(400)}}), side) == near(0, 0, 0)


def test_a_scheme_row_while_a_name_that_resumes_after_the_mark_is_dark():
    price = lambda i: 100.0 if i <= E else 70.0 if i > MARK + 12 else None
    m = world(price, {}, [reduction(E, share=E + 4), suspended(S[E + 1])], scheme_dates={"A": {S[E + 3]}})
    try:
        simulator.simulate(m, SIDES["benchmark"][0])
    except PitAbort as exc:
        assert reasons(m), exc.problems


@pytest.mark.parametrize("first, second, gone", [(MARK - 5, MARK + 9, MARK + 14), (W, W + 3, W + 6), (W, MARK + 9, MARK + 14)])
def test_a_merger_between_the_reduction_and_the_cancellation_aborts(first, second, gone):
    merger = Cessation("A", "cash", "s", effective=S[second], cash_per_share=50.0, cash_date=S[second + 1], terms_dated=DOC)
    for share in (first, gone + 9):
        m = world(flat(until=first + 1), {}, [reduction(first, share=share), merger, cancelled(gone), suspended(S[first + 1])])
        assert reasons(m)
        with pytest.raises(PitAbort):
            simulator.simulate(m, SIDES["benchmark"][0])


@pytest.mark.parametrize("gone", [E3, MARK])
def test_a_resumed_name_that_trades_on_the_day_of_its_cancellation_is_listed_by_phase_1(gone):
    start = gone - 14
    price = lambda i: 100.0 if i <= start else 70.0 if start + 8 <= i <= gone else None
    m = world(price, {}, [reduction(start), cancelled(gone), suspended(S[start + 1])])
    both_abort(m, Reason.CONFLICTING_EVIDENCE)
