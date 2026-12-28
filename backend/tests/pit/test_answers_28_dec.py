"""Sam's answers of 28 December 2026 (Amendment 12): 3, 4 and 5 on made-up markets. 1, 2 and 6 are in the _files module."""
import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.inputs import Cessation

from .test_amendment_10 import DOC, E3, MARK, S, W, flat, near, returns, suspended, swap, world
from .test_amendment_12 import SIDES, E, both_abort, cancelled, reduction, side, split  # noqa: F401

ACQ = {"ACQ": flat(50.0)}


def after(first, back, close, before=100.0):
    """`before` until the reduction on `first`, one close at `close` there, dark, and `close` again from `back` on."""
    return lambda i: before if i < first else close if i == first or i >= back else None


# ------------------------------------------------------------ 3: a reduction between the last rebalance and the mark

@pytest.mark.parametrize("ratio, close", [(1.0, 70.0), (0.5, 140.0), (0.8, 87.5)])
@pytest.mark.parametrize("share", [E, E + 7, E + 8])
def test_a_reduction_after_the_last_rebalance_is_booked(side, ratio, close, share):  # noqa: F811
    # 100 becomes 30 in cash and `ratio` new shares, together worth 70: nothing lost or won
    m = world(after(E, E + 8, close), {}, [reduction(E, ratio=ratio, share=share), suspended(S[E + 1])])
    assert returns(m, side) == near(0, 0, 0)


def test_the_new_shares_booked_there_follow_the_price(side):  # noqa: F811
    # 30 in cash and a share that opens the mark at 84: 114
    m = world(lambda i: 100.0 if i < E else 70.0 if i == E else 84.0 if i >= E + 8 else None, {}, [reduction(E), suspended(S[E + 1])])
    assert returns(m, side) == near(0, 0, 0.14 * side[1])


def test_the_same_event_between_two_rebalances_gives_the_same(side):  # noqa: F811
    m = world(after(W, W + 8, 70.0), {}, [reduction(W), suspended(S[W + 1])])
    assert returns(m, side) == near(0, 0, 0)


def test_shares_from_another_company_s_swap_still_stop_there():
    # ACQ, held through A's swap, has its own reduction before A's shares arrive
    m = world(flat(until=E - 1), {"ACQ": after(E, E + 8, 70.0)}, [swap(S[E - 1], 1.0, S[E + 9]), suspended(S[E - 1])])
    m.cessations["ACQ"] = [Cessation("ACQ", "reduction", "s", effective=S[E], ratio=1.0, cash_per_share=30.0, cash_date=S[E],
                                     share_date=S[E], terms_dated=DOC), Cessation("ACQ", "suspension", "n", effective=S[E + 1])]
    both_abort(m, Reason.EFFECTIVE_ON_EXECUTION)


# ------------------------------------------------------------ 4: a swap and a cancellation of one company

@pytest.mark.parametrize("end", [cancelled, lambda i: Cessation("A", "reduction", "s", effective=S[i])], ids=["cancelled", "to nothing"])
@pytest.mark.parametrize("swapped, gone", [
    (W, W + 5), (W, E3 + 4), (W, MARK + 4), (E, E + 4), (MARK + 2, MARK + 6),  # with and without a rebalance or the mark between
    (W, W), (W + 5, W), (MARK + 6, MARK + 2)])                                 # one session, and the other order
def test_a_swap_and_a_cancellation_stop(end, swapped, gone):
    dark = min(swapped, gone, MARK - 1)
    both_abort(world(flat(until=dark), ACQ, [swap(S[swapped], 2.0), end(gone), suspended(S[dark])]), Reason.CONFLICTING_EVIDENCE)


def test_a_cancellation_after_the_data_stops_a_swap_too():
    late = Cessation("A", "cancelled", "s", effective=S[-1].replace(year=S[-1].year + 1))
    both_abort(world(flat(until=W), ACQ, [swap(S[W], 2.0), late, suspended(S[W])]), Reason.CONFLICTING_EVIDENCE)


def test_the_stop_names_the_day_of_the_cancellation():
    m = world(flat(until=W), ACQ, [swap(S[W], 2.0), cancelled(E3 + 4), suspended(S[W])])
    with pytest.raises(PitAbort) as x:
        simulator.simulate(m, SIDES["benchmark"][0])
    assert {(p.symbol, p.on) for p in x.value.problems} == {("A", S[E3 + 4])}


def test_a_swap_or_a_cancellation_alone_is_as_before(side):  # noqa: F811
    assert returns(world(flat(until=W), ACQ, [swap(S[W], 2.0), suspended(S[W])]), side) == near(0, 0, 0)
    assert returns(world(flat(until=W), ACQ, [cancelled(W), suspended(S[W])]), side) == near(0, -side[1], 0)


# ------------------------------------------------------------ 5: a reduction after the mark

R = MARK + 2


def dark_at_mark(close, back, extra=lambda i: None):
    """100 until E, dark over the mark; `close` on the day of the reduction and again from `back`."""
    return lambda i: 100.0 if i < E else extra(i) or (close if i == R or i >= back else None)


@pytest.mark.parametrize("ratio, close", [(1.0, 70.0), (0.5, 140.0), (2.0, 35.0)])
@pytest.mark.parametrize("back", [R + 6, R + 10, len(S)])
def test_the_cash_counts_as_well_as_the_first_close(side, ratio, close, back):  # noqa: F811
    m = world(dark_at_mark(close, back), {}, [reduction(R, ratio=ratio), suspended(S[E])])
    assert returns(m, side) == near(0, 0, 0)


def test_the_first_close_counts_not_a_later_one(side):  # noqa: F811
    # 30 in cash and the first close of 80, although it trades at 60 later: 110
    m = world(lambda i: 100.0 if i < E else 80.0 if i == R else 60.0 if i >= R + 9 else None, {}, [reduction(R), suspended(S[E])])
    assert returns(m, side) == near(0, 0, 0.1 * side[1])


def test_a_close_before_the_reduction_still_holds_the_cash(side):  # noqa: F811
    # first close 90 on the session after the mark, with the right to the 30 in it: 90, not the 30 + 70 of later
    m = world(dark_at_mark(70.0, R + 9, lambda i: 90.0 if i == MARK + 1 else None), {}, [reduction(R), suspended(S[E])])
    assert returns(m, side) == near(0, 0, -0.1 * side[1])


def test_a_reduction_on_a_company_that_trades_on_is_an_ordinary_action(side):  # noqa: F811
    # it trades again 3 sessions later, so the factor 70 / 100 holds the cash: 1 / 0.7 shares at 70 are 100, not 130
    m = world(dark_at_mark(70.0, R + 3), {}, [reduction(R), suspended(S[E])])
    assert returns(m, side) == near(0, 0, 0)


def test_the_shares_are_those_held_when_the_reduction_takes_effect(side):  # noqa: F811
    # split 1:2 the session after the mark: two shares, each 30 in cash and one new share at 20
    m = world(dark_at_mark(20.0, R + 9), {}, [reduction(R, basis_confirmed="letter"), suspended(S[E])],
              actions={"A": [split("A", MARK + 1)]})
    assert returns(m, side) == near(0, 0, 0)


def test_a_split_after_the_terms_puts_the_cash_in_doubt():
    # the same split without the letter: nobody says whether the 30 is per old or per new share (A9 §9)
    m = world(dark_at_mark(20.0, R + 9), {}, [reduction(R), suspended(S[E])], actions={"A": [split("A", MARK + 1)]})
    both_abort(m, Reason.MISSING_TERMS)


@pytest.mark.parametrize("share, stops", [(R + 9, False), (R + 10, True)])
def test_new_shares_that_trade_before_they_can_be_used_stop(share, stops):
    m = world(dark_at_mark(70.0, R + 9), {}, [reduction(R, share=share), suspended(S[E])])
    if stops:
        both_abort(m, Reason.CONFLICTING_EVIDENCE)
    else:
        assert not simulator.walk(simulator.Data(m), simulator.Config(min_eligible=4, top_divisor=1)).problems


def test_no_close_within_five_sessions_still_stops():
    m = world(lambda i: 100.0 if i < E else 70.0 if i >= R + 6 else None, {}, [reduction(R), suspended(S[E])])
    both_abort(m, Reason.NO_ACQUIRER_CLOSE)


def test_a_company_that_still_trades_at_the_mark_is_marked_there(side):  # noqa: F811
    m = world(lambda i: 100.0 if i < R else 70.0 if i == R or i >= R + 9 else None, {}, [reduction(R), suspended(S[R + 1])])
    assert returns(m, side) == near(0, 0, 0)


def test_cash_booked_before_the_mark_is_counted_once(side):  # noqa: F811
    # booked at the mark: 30 in cash; the new share trades again only after it, at 70
    m = world(after(E, MARK + 6, 70.0), {}, [reduction(E), suspended(S[E + 1])])
    assert returns(m, side) == near(0, 0, 0)
