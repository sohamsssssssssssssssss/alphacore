"""Amendment 8, second decision: a claim's value and share count use the acquirer's factors, or the run aborts."""
from functools import partial
from dataclasses import replace
from datetime import timedelta

import pytest

from experiments.pit import actions as ac
from experiments.pit import simulator
from experiments.pit.actions import Action, Kind
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.inputs import Cessation
from tests.pit.market_helpers import S
from tests.pit.test_amendment_4 import cash_reduction
from tests.pit.test_final_findings import loaded, scheme_market
from tests.pit.test_holding_rules import E1, E2, FREE, T, absent, build, cut, flat_equity, note, run, step

# undated terms with later share events need a confirmation (A9 §9); these are on the effective-date basis
Cessation = partial(Cessation, basis_confirmed="synthetic terms")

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


# ---------- gaps the mutation check found ----------

# a Monday session: the two days before it are not sessions
MONDAY = next(k for k in range(E1, E2) if (S[k] - S[k - 1]).days == 3)


def reduction(effective, share=AFTER_MARK, **kw):
    """AAA's own cash reduction, 1 for 2."""
    return replace(cash_reduction(), effective=effective, share_date=S[share], cash_date=S[share], **kw)


def as_claim(record):
    return replace(record, kind="swap", acquirer="AAA")


def test_a_companys_reduction_dated_off_session_is_not_applied_to_its_own_claim():
    record = reduction(S[MONDAY] - timedelta(days=1), share=E2)
    d = simulator.Data(build(step(MONDAY, 180), cessations=[record]))
    assert d.delivered(as_claim(record), "AAA", 100.0, S[E2]) == 100.0


def test_an_acquirer_factor_on_the_first_session_after_an_off_session_swap_counts():
    m = swap_into(MONDAY, red=MONDAY)
    swap = replace(m.cessations["AAA"][1], effective=S[MONDAY] - timedelta(days=1))
    assert simulator.Data(m).swap_value(swap, "AAA", S[E2]) == pytest.approx(0.5 * 180)


def test_a_scheme_date_before_an_off_session_swap_on_the_same_session_is_checked():
    m = swap_into(MONDAY, dark=(MONDAY + 1, 10_000), scheme=MONDAY)
    m = replace(m, scheme_dates={"ACQ": {S[MONDAY] - timedelta(days=2)}})
    swap = replace(m.cessations["AAA"][1], effective=S[MONDAY] - timedelta(days=1))
    assert simulator.Data(m).unconfirmed(swap, "AAA", S[E2], S[E2])


def test_new_shares_valued_on_the_mark_keep_their_booked_value():
    record = reduction(S[T])
    d = simulator.Data(build(cessations=[record]))
    assert d.valued_after_mark(as_claim(record), "AAA") is None


def doubling(day, *, dark, scheme=None, **kw):
    """AAA is dark on [first, stop) of `dark`; a 2-for-1 consolidation that needs a trade is dated `day`."""
    first, stop = dark
    action = Action("AAA", Kind.REDUCTION, S[day], "row", old_shares=2, new_shares=1, if_trading=True)
    price = lambda i: None if first <= i < stop else 100 if i < day else 200
    return build(price, actions=[action], **kw)


def test_the_carry_at_the_mark_uses_a_factor_confirmed_after_it():
    d = simulator.Data(doubling(T, dark=(T, T + 1)))
    assert d.carry("AAA", S[T])[0] == pytest.approx(200)


@pytest.mark.parametrize("day, share, dark", [
    (T + 1, T + 1, (E1 - 9, T + 3)),    # in the delivered count, confirmed after the share date
    (T + 3, T + 1, (E1 - 9, T + 3)),    # after the share date, confirmed after the first close
    (T + 10, T + 10, (T + 9, T + 11)),  # the first close is before it, so it is divided out again
], ids=["count", "holding", "back-to-the-close"])
def test_own_new_shares_after_the_mark_take_every_confirmed_factor(day, share, dark):
    m = doubling(day, dark=dark)
    if day == T + 10:  # AAA also dark from the reduction to the first close after the mark
        for i in range(E1 - 9, T + 3):
            del m.rows["AAA"][S[i]]
    record = as_claim(reduction(S[E1 - 10], share=share))
    claim = {"record": record, "value": 1.0, "shares": 100.0}
    assert simulator.Data(m).undelivered_at_mark(claim) == pytest.approx(10_000)


@pytest.mark.parametrize("m", [
    # dated after the first close, before the share date
    lambda: build(
        lambda i: 100 if i < E1 - 10 else 180 if i == E1 - 10 or T + 20 <= i < T + 25 else None,
        cessations=[note(E1 - 10), reduction(S[E1 - 10])], scheme_dates={"AAA": {S[T + 30]}}),
    # dated after the share date, before the first close
    lambda: build(lambda i: 100 if i < E1 - 10 else 180 if i == E1 - 10 or i >= T + 20 else None,
                  cessations=[note(E1 - 10), reduction(S[E1 - 10], share=T + 5)], scheme_dates={"AAA": {S[T + 8]}}),
], ids=["between-first-close-and-share-date", "between-share-date-and-first-close"])
def test_the_walk_and_the_book_both_refuse_own_new_shares(m):
    market_ = m()
    d = simulator.Data(market_)
    assert (ABORT, "AAA") in {(p.reason, p.symbol) for p in simulator.walk(d, FREE).problems}
    book = simulator._Book(d, FREE.budget)
    for rank, day in simulator.schedule(d):
        book.advance(day, consider=True)
        book.trade(rank, day, sorted(d.eligible(rank)[1]), simulator.CostModel(
            k_impact=0, brokerage_per_trade=0.0, stt_rate=0), FREE, False)
    with pytest.raises(PitAbort) as e:
        book.terminal_value(market_.terminal, consider=True)
    assert [(p.reason, p.symbol) for p in e.value.problems] == [(ABORT, "AAA")]


def test_a_claim_delivered_by_the_mark_is_checked_there():
    aborts(swap_into(E2 - 10, red=E2 + 1, dark=(E2 + 2, 10_000), share=E2 + 3))


def test_a_claim_delivered_by_the_mark_may_be_confirmed_after_it():
    assert run(swap_into(E2 - 10, scheme=T - 2, dark=(T - 1, T + 1), share=T - 1)).terminal_equity > 0


def test_a_reduction_the_mark_cannot_settle_on_delivered_shares_aborts():
    """A9 §10: the acquirer keeps trading by all sessions but not by the mark."""
    with pytest.raises(PitAbort) as e:
        run(swap_into(E2 - 10, red=T - 2, dark=(T - 1, T + 1), share=T - 1))
    assert {(p.reason, p.symbol) for p in e.value.problems} == {(ABORT, "ACQ")}


def test_an_own_claim_booked_at_the_mark_is_on_the_holding_before_the_effective_date():
    row = Action("AAA", Kind.SPLIT, S[T], "row", old_shares=2, new_shares=1, if_trading=True)
    price = lambda i: 100 if i < T - 5 else 180 if i == T - 5 else 90 if i > T else None
    d = simulator.Data(build(price, actions=[row], cessations=[note(T - 5), reduction(S[T - 5])]))
    book = simulator._Book(d, FREE.budget)
    book.holdings, book.day = {"AAA": 100.0}, S[T - 6]
    book.advance(S[T], consider=True, mark=True)
    assert [c["shares"] for c in book.claims if c["record"]] == [pytest.approx(50)]


def test_a_swap_effective_after_the_mark_is_judged_on_all_sessions():
    swap = Cessation("AAA", "swap", "order", effective=S[T + 2], ratio=1.0, share_date=S[AFTER_MARK], acquirer="ACQ")
    m = build(absent(T), cessations=[note(T), swap], others={"ACQ": absent(T + 2, T + 3)},
              scheme_dates={"ACQ": {S[T + 3]}})
    book = simulator._Book(simulator.Data(m), 0.0)
    book.holdings, book.day = {"AAA": 100.0}, S[T - 1]
    assert book.terminal_value(S[T], consider=True) == pytest.approx(100 * 100)


def test_an_unheld_buy_is_not_converted_by_a_factor_only_later_trades_confirm():
    record = reduction(S[E1])
    stays, goes = (build(price, cessations=[record])
                   for price in (step(E1, 180), lambda i: 100 if i < E1 else 180 if i == E1 else None))
    a, b = (simulator.Data(m).adv("AAA", S[E1 - 1], S[E1], False) for m in (stays, goes))
    assert a == b


def test_the_failed_rules_of_a_rank_do_not_read_later_sessions():
    x, traded = scheme_market()
    _, dark = scheme_market(dark=tuple(range(x + 1, x + 8)))
    rank = traded.sessions[x]
    assert simulator.Data(traded).failed_rules(rank) == simulator.Data(dark).failed_rules(rank)


@pytest.mark.parametrize("x, share, dark, end", [
    (E1 - 3, E1 - 3, None, E1 - 2),                 # shares available before the close that values them
    (E1 - 10, E1 + 3, (E1 - 8, E2 + 1), E1 + 3),    # delivered: a later close does not lengthen the scope
], ids=["valuing-close", "delivered"])
def test_the_acquirers_scope_runs_to_the_later_of_share_date_and_valuing_close(x, share, dark, end):
    m = swap_into(x, red=AFTER_MARK, share=share, dark=dark)
    spans = [(a, last) for a, _, last in simulator.walk(simulator.Data(m), FREE).claims]
    assert spans == [("ACQ", S[end])]


def test_only_the_scheme_part_of_a_row_waits_for_a_trade(tmp_path):
    got = loaded(tmp_path, ["Scheme Of Amalgamation/Bonus 1:1"])
    assert {a.kind: a.if_trading for actions in got.actions.values() for a in actions}[Kind.BONUS] is False


def test_the_same_terms_from_a_scheme_row_and_a_typed_record_are_one_record():
    typed = Action("AAA", Kind.SPLIT, S[E1], "c", old_shares=10, new_shares=2)
    assert ac._terms(typed) == ac._terms(replace(typed, if_trading=True))


def scheme_row(symbol, day):
    return Action(symbol, Kind.DEMERGER, S[day], "row", if_trading=True)


def test_shares_delivered_by_the_mark_take_a_factor_dated_on_it():
    m = swap_into(E2 - 3, share=T - 2, scheme=T, price=lambda i: 100 if i < T else 50)
    m.actions["ACQ"] = [scheme_row("ACQ", T)]
    flat_equity(run(m))


def test_a_name_dark_at_the_mark_takes_a_factor_dated_on_its_first_later_close():
    price = lambda i: 100 if i < T else None if i < T + 3 else 50
    flat_equity(run(build(price, actions=[scheme_row("AAA", T + 3)], scheme_dates={"AAA": {S[T + 3]}})))


@pytest.mark.parametrize("price, worth", [
    (lambda i: 100 if i < T else None, 100 * 100),                                # no later trade: no factor
    (lambda i: 100 if i < T else None if i < T + 4 else 200, 50 * 100),           # 2 old for 1, confirmed later
], ids=["stays-dark", "confirmed-after-the-record"])
def test_a_record_after_the_mark_is_on_the_shares_held_then(price, worth):
    consolidation = Action("AAA", Kind.REDUCTION, S[T + 1], "row", old_shares=2, new_shares=1, if_trading=True)
    cash = Cessation("AAA", "cash", "order", effective=S[T + 3], cash_per_share=100.0, cash_date=S[T + 6],
                     basis_confirmed="per new share")  # A9 §9
    book = simulator._Book(simulator.Data(build(price, actions=[consolidation], cessations=[note(T), cash])), 0.0)
    book.holdings, book.day = {"AAA": 100.0}, S[T - 1]
    assert book.terminal_value(S[T], consider=True) == pytest.approx(worth)
