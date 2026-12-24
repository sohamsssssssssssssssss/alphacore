"""Amendment 8, second decision: a claim's value and share count use the acquirer's factors, or the run aborts."""
from dataclasses import replace

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.inputs import Cessation
from tests.pit.market_helpers import S
from tests.pit.test_amendment_4 import cash_reduction
from tests.pit.test_holding_rules import E1, E2, FREE, T, absent, build, cut, note, run

AFTER_MARK = len(S) - 1
ABORT = Reason.EFFECTIVE_ON_EXECUTION


def swap_into(x, *, red=None, dark=None, share=E2 - 3, scheme=None, price=None):
    """
    AAA swaps 1:1 into ACQ (not an index member), effective x. ACQ is dark on x. Its 1-for-2 capital reduction
    with cash (or a scheme row dated `scheme`) is dated `red`, default x + 1, the close that values the claim.
    ACQ closes 100 before `red` and 180 from it. `dark` is a further (first, stop) without an observation.
    """
    red = x + 1 if red is None else red
    price = price or (lambda i: 100 if i < red else 180)
    first, stop = dark or (0, 0)
    acq = lambda i: None if i == x or first <= i < stop else price(i)
    swap = Cessation("AAA", "swap", "order", effective=S[x], ratio=1.0, share_date=S[share], acquirer="ACQ")
    m = build(absent(x), cessations=[note(x), swap], others={"ACQ": acq},
              scheme_dates={} if scheme is None else {"ACQ": {S[scheme]}})
    m.members.update({r: v - {"ACQ"} for r, v in m.members.items()})
    if scheme is None:
        m.cessations["ACQ"] = [Cessation("ACQ", "suspension", "c", effective=S[x]),
                               Cessation("ACQ", "reduction", "order", effective=S[red], ratio=0.5,
                                         cash_per_share=10, cash_date=S[share], share_date=S[share])]
    return m


def booked(m, k):
    """The claims' values and the ACQ shares after the k-th execution, booked without the walk."""
    d = simulator.Data(m)
    book = simulator._Book(d, FREE.budget)
    for rank, day in simulator.schedule(d)[:k + 1]:
        book.advance(day, consider=True)
        shares = book.holdings.get("ACQ", 0.0)
        r = book.trade(rank, day, sorted(d.eligible(rank)[1]), simulator.CostModel(
            k_impact=0, brokerage_per_trade=0.0, stt_rate=0), FREE, False)
    return r.claims, shares


def aborts(m):
    """The walk lists it under the acquirer, and the book refuses on its own."""
    d = simulator.Data(m)
    assert (ABORT, "ACQ") in {(p.reason, p.symbol) for p in simulator.walk(d, FREE).problems}
    with pytest.raises(PitAbort) as e:
        book = simulator._Book(d, FREE.budget)
        for rank, day in simulator.schedule(d):
            book.advance(day, consider=True)
            book.trade(rank, day, sorted(d.eligible(rank)[1]), simulator.CostModel(
                k_impact=0, brokerage_per_trade=0.0, stt_rate=0), FREE, False)
        book.terminal_value(m.terminal, consider=True)
    assert [(p.reason, p.symbol) for p in e.value.problems] == [(ABORT, "ACQ")]


def held(m):
    return run(m).rebalances[0].holdings["AAA"]


def test_a_reduction_on_the_valuing_close_confirmed_by_the_execution_is_applied_once():
    m = swap_into(E1 - 3)
    result, q = run(m), held(m)
    assert result.rebalances[1].claims == pytest.approx(q * 0.5 * 180)
    assert -result.rebalances[2].trades["ACQ"] == pytest.approx(q * 0.5 * 180)  # half as many shares, at 180
    assert result.rebalances[1].equity == pytest.approx(result.rebalances[2].equity)


@pytest.mark.parametrize("x, dark", [
    (E1 - 3, (E1 - 1, E1 + 1)),     # not yet decidable at E1: it trades again only after it
    (E1 - 10, (E1 - 8, 10_000)),    # the 5 sessions are over and it never trades again
    (E1 - 12, (E1 - 10, E1 - 3)),   # it trades again, but too late to have kept trading
    (T - 10, (T - 8, 10_000)),      # first booked at the terminal mark
], ids=["undecided", "window-closed", "late-resumption", "at-the-mark"])
def test_a_factor_not_confirmed_at_booking_aborts(x, dark):
    aborts(swap_into(x, dark=dark, share=AFTER_MARK))


def test_a_scheme_row_not_confirmed_at_booking_aborts():
    aborts(swap_into(E1 - 3, dark=(E1 - 1, E1 + 1), share=AFTER_MARK, scheme=E1 - 2))


def test_the_terminal_mark_may_read_later_sessions():
    m = swap_into(T - 3, dark=(T - 1, T + 1), share=AFTER_MARK)
    result = run(m)
    assert result.terminal_equity == pytest.approx(result.rebalances[-1].equity - held(m) * 100 + held(m) * 0.5 * 180)


def test_a_factor_before_the_share_date_not_confirmed_at_delivery_aborts():
    aborts(swap_into(E1 - 10, red=E1 + 1, dark=(E1 + 2, E2 + 1), share=E1 + 3))


def test_a_factor_confirmed_after_the_share_date_counts_in_the_delivered_shares():
    m = swap_into(E1 - 10, red=E2 - 6, dark=(E2 - 5, E2 - 3), share=E2 - 5)
    result, q = run(m), held(m)
    assert result.rebalances[1].claims == pytest.approx(q * 100)  # the factor is dated after the valuing close
    assert -result.rebalances[2].trades["ACQ"] == pytest.approx(q * 0.5 * 180)


def own(share, scheme, resumes):
    """AAA's own cash reduction on E1 - 10, then a scheme row dated `scheme` with no trade to confirm it."""
    e = E1 - 10
    rec = replace(cash_reduction(), effective=S[e], share_date=S[share], cash_date=S[share])
    return build(lambda i: 100 if i < e else 180 if i == e or i >= resumes else None,
                 cessations=[note(e), rec], scheme_dates={"AAA": {S[scheme]}})


@pytest.mark.parametrize("m", [
    lambda: own(E2 - 3, E1 - 8, 10_000),     # delivered with the factor open
    lambda: own(AFTER_MARK, T - 8, T + 20),  # first close after the mark, the factor still open
], ids=["delivery", "first-close-after-the-mark"])
def test_a_companys_own_new_shares_follow_the_same_rule(m):
    market = m()
    with pytest.raises(PitAbort) as e:
        run(market)
    assert (ABORT, "AAA") in {(p.reason, p.symbol) for p in e.value.problems}


@pytest.mark.parametrize("x, dark, share", [
    (E1 - 3, None, E2 - 3),
    (E1 - 3, (E1 - 1, E1 + 1), AFTER_MARK),
    (E1 - 10, (E1 - 8, 10_000), AFTER_MARK),
    (E1 - 12, (E1 - 10, E1 - 3), AFTER_MARK),
], ids=["confirmed", "undecided", "window-closed", "late-resumption"])
def test_later_inputs_change_neither_a_claim_nor_its_abort(x, dark, share):
    def outcome(market):
        try:
            return booked(market, 1)
        except PitAbort as e:
            return [p.reason for p in e.problems]

    m = swap_into(x, dark=dark, share=share)
    assert outcome(cut(m, 1)) == outcome(m)
