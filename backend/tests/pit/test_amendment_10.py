"""
Amendments 10 and 11 on made-up markets. No market data.

The world: four names flat at 100 and "A", all listed; "ACQ" and "NEW" are on no list. Costs are zero. At E1 each
of n targets gets w = 0.995 / n of equity 1, so a move of A's value from 100 to 100 x (1 + r) moves equity by w x r.
Benchmark: n = 5. Basket: the first two of five equal signals by symbol, A and F1, so n = 2. After a flat month
equity is still 1 and A's weight is w again, whether it was traded or carried.
"""
from dataclasses import replace
from datetime import date, timedelta

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.inputs import Cessation, Config, OpenCase, Part, Payment

from . import test_fuzz as fuzz
from .market_helpers import S, market
from .test_fuzz import E1, E2, E3, LAST, MARK, RANKS

FREE = dict(min_eligible=4, spread_bps=0, k_impact=0, stt_rate=0)
SIDES = {"benchmark": (Config(top_divisor=1, **FREE), 0.995 / 5), "basket": (Config(top_divisor=2, **FREE), 0.995 / 2)}
W = E2 + 6    # the swap session in most tests: between the second and the third rebalance
DOC = S[200]  # the terms document, before everything


@pytest.fixture(params=SIDES)
def side(request):
    return SIDES[request.param]


def flat(p=100.0, until=10_000, start=0):
    return lambda i: p if start <= i < until else None


def steps(*moves, until=10_000, start=0):
    """steps((0, 50), (300, 60)): 50 until session 299, then 60."""
    return lambda i: [p for at, p in moves if at <= i][-1] if start <= i < until else None


def world(a, others, cessations=(), unlisted=(), **kw):
    prices = {**{f"F{k}": flat() for k in range(1, 5)}, "A": a, **others}
    m = market(prices, RANKS, cessations={"A": list(cessations)}, **kw)
    m = replace(m, members={d: frozenset(x for x in v if x not in others) for d, v in m.members.items()})
    for rank in unlisted:
        m.members[rank] = m.members[rank] - {"A"}
    return simulator.placed(m)


def swap(effective, ratio=1.0, share=None, acquirer="ACQ", terms_dated=DOC, **kw):
    return Cessation("A", "swap", "scheme", effective=effective, ratio=ratio, acquirer=acquirer,
                     share_date=share or effective, terms_dated=terms_dated, **kw)


def suspended(day):
    return Cessation("A", "suspension", "notice", effective=day)


def reasons(m):
    """Phase 1: the walk, the record checks and the open cases."""
    return {p.reason for p in fuzz.walk(m)}


def returns(m, side, **kw):
    assert not fuzz.walk(m), fuzz.walk(m)
    return simulator.simulate(m, side[0], **kw).returns


def near(*want):
    return pytest.approx(list(want), abs=1e-9)


# ---------------------------------------------------------------- §1: a swap that trades past its legal date

def past(legal, stop=W, notices=None, a=None, acq=None, **kw):
    """A trades up to the session before `stop`; ACQ is worth 50 up to then and 60 from `stop`; two for one."""
    return world(a or flat(until=stop), {"ACQ": acq or steps((0, 50.0), (stop, 60.0))},
                 [swap(S[legal], 2.0, kw.pop("share", None), **kw.pop("terms", {})),
                  *[suspended(S[i]) for i in (notices or [stop])]], **kw)


# 100 a share until W, then 2 x 60 = 120: +0.2 w in the month that holds W, whatever the legal date
@pytest.mark.parametrize("share", [None, S[MARK + 5]])
@pytest.mark.parametrize("legal", [E1 - 30, E1 + 4, E2 - 1, E2, E2 + 1, W - 2])
def test_the_old_shares_are_ordinary_until_the_swap_session(side, legal, share):
    assert returns(past(legal, share=share), side) == near(0, 0.2 * side[1], 0)


def test_a_last_trade_on_the_legal_date_leaves_the_legal_date_in_force(side):
    # nothing trades after W - 1, so ACQ's close of that day values the claim: 2 x 50, not 2 x 60
    assert returns(past(W - 1, share=S[MARK + 5]), side) == near(0, 0, 0)


def test_sold_between_the_legal_date_and_the_swap_session(side):
    # 110 from the legal date; off the list at the second rank date, so sold at E2 at 110. Nothing is converted.
    m = past(E1 + 4, a=steps((0, 100.0), (E1 + 4, 110.0), until=W), unlisted=[fuzz.ENDS[14]])
    assert returns(m, side) == near(0.1 * side[1], 0, 0)


@pytest.mark.parametrize("stop, month", [(E3 - 1, 1), (E3, 2), (E3 + 1, 2)])
def test_a_rebalance_on_the_swap_session_and_a_session_either_side(side, stop, month):
    # on the swap session itself A is dark and still carried at 100 at the open (A4 §8a); 120 counts from the close
    want = [0, 0, 0]
    want[month] = 0.2 * side[1]
    assert returns(past(E1 + 4, stop), side) == near(*want)


def test_the_last_close_run_sells_at_the_last_close(side):
    # dark at E3, so sold there at 100
    assert returns(past(E1 + 4), side, last_close_exit=True) == near(0, 0, 0)


def test_the_swap_session_may_come_after_the_terminal_mark(side):
    # A trades at the mark at 100: valued at its open, never converted
    assert returns(past(E3 + 4, MARK + 3), side) == near(0, 0, 0)


def test_dark_at_the_mark_with_the_swap_session_after_it(side):
    # last trade two sessions before the mark; swap session three after: resolved by 31 March 2023, 2 x 60
    m = past(E3 + 4, MARK + 3, a=flat(until=MARK - 1))
    assert returns(m, side) == near(0, 0, 0.2 * side[1])


@pytest.mark.parametrize("notices", [[E1], [W, W + 9], [E1 + 4], [E1 + 8, W]])
def test_no_single_later_suspension_aborts(notices):
    # none after the legal date; two sessions; one on the legal date itself; one the name traded through
    assert Reason.CONFLICTING_EVIDENCE in reasons(past(E1 + 4, notices=notices))


def test_two_notices_for_one_session_are_one(side):
    assert returns(past(E1 + 4, notices=[W, W]), side) == near(0, 0.2 * side[1], 0)


@pytest.mark.parametrize("day", [W, W + 3, E3 + 2])
def test_a_trade_from_the_swap_session_on_aborts(day):
    a = lambda i: 100.0 if i < W or i == day else None
    assert Reason.CONFLICTING_EVIDENCE in reasons(past(E1 + 4, a=a))


def test_a_trade_after_the_mark_does_not_count():
    # A11 3: nothing trades after the legal date up to the mark, so the legal date governs, suspension or not
    a = lambda i: 100.0 if i < E3 + 5 or i == MARK + 4 else None
    m = past(E3 + 4, notices=[MARK + 6], a=a)
    assert m.cessations["A"][0].effective == S[E3 + 4] and not reasons(m)


def test_dark_at_a_rebalance_then_trading_again_aborts():
    # A11 1: at E2 nothing had traded since the legal date
    a = lambda i: 100.0 if i <= E2 - 4 or E2 + 2 <= i < W else None
    assert reasons(past(E2 - 4, a=a)) == {Reason.EFFECTIVE_ON_EXECUTION}
    # bought only after that rebalance: not held into it
    late = past(E1 - 4, a=lambda i: 100.0 if i <= E1 - 4 or E1 + 2 <= i < W else None)
    assert not reasons(late)
    # a trade after the legal date and before the rebalance shows that the shares still traded
    seen = past(E2 - 4, a=lambda i: 100.0 if i <= E2 - 3 or E2 + 2 <= i < W else None)
    assert not reasons(seen)


def test_a_legal_date_on_a_closed_day_takes_effect_on_the_next_session(side):
    # A11 2: Saturday; the last trade is on the Monday, the effective session: ACQ's Monday close, 2 x 50 = 100
    i = next(i for i in range(E2 + 3, E3) if S[i].weekday() == 0)
    m = world(flat(until=i + 1), {"ACQ": steps((0, 50.0), (i + 1, 60.0))},
              [swap(S[i] - timedelta(2), 2.0, S[MARK + 5]), suspended(S[i + 1])])
    assert returns(m, side) == near(0, 0, 0)
    assert m.cessations["A"][0].legal is None
    # one more trade on the Tuesday, suspended on the Wednesday: the swap session is the Wednesday
    m = world(flat(until=i + 2), {"ACQ": steps((0, 50.0), (i + 2, 60.0))},
              [swap(S[i] - timedelta(2), 2.0, S[MARK + 5]), suspended(S[i + 2])])
    assert m.cessations["A"][0].effective == S[i + 2] and m.cessations["A"][0].legal == S[i] - timedelta(2)
    assert returns(m, side) == near(0, 0.2 * side[1], 0)


SPLIT = dict(old_shares=1.0, new_shares=2.0)


@pytest.mark.parametrize("who", ["A", "ACQ"])
def test_a_split_between_the_legal_date_and_the_swap_session(side, who):
    at = E1 + 8
    actions = {who: [Action(who, Kind.SPLIT, S[at], "x", **SPLIT)]}
    a = steps((0, 100.0), (at, 50.0), until=W) if who == "A" else flat(until=W)
    acq = steps((0, 50.0), (W, 60.0)) if who == "A" else steps((0, 100.0), (at, 50.0), (W, 60.0))
    # stated on the swap-session basis: 1 per post-split old share (two of them, 60 each), or 2 post-split ACQ of 60
    ratio = 1.0 if who == "A" else 2.0

    def m(**terms):
        return world(a, {"ACQ": acq}, [swap(S[E1 + 4], ratio, **terms), suspended(S[W])], actions=actions)

    assert reasons(m()) == {Reason.MISSING_TERMS}
    assert returns(m(basis_confirmed="letter"), side) == near(0, 0.2 * side[1], 0)
    assert returns(m(terms_dated=S[at + 1]), side) == near(0, 0.2 * side[1], 0)


@pytest.mark.parametrize("kind", ["split", "dividend"])
def test_a_share_date_before_the_swap_session_credits_nothing_twice(side, kind):
    # A11 5: the shares are dated E1+6, ACQ halves on E1+9, the ratio is confirmed for W: 2 x 60 and no more
    action = (Action("ACQ", Kind.SPLIT, S[E1 + 9], "x", **SPLIT) if kind == "split"
              else Action("ACQ", Kind.DIVIDEND, S[E1 + 9], "x", amount=50.0, component="special"))
    m = past(E1 + 4, share=S[E1 + 6], acq=steps((0, 100.0), (E1 + 9, 50.0), (W, 60.0)),
             terms=dict(basis_confirmed="letter"), actions={"ACQ": [action]})
    assert returns(m, side) == near(0, 0.2 * side[1], 0)


def test_cash_dated_before_the_swap_session_waits_for_it(side):
    # 1 ACQ of 60 and 60 in cash, "payable" from E1+6: nothing before W, 120 at E3
    m = world(flat(until=W), {"ACQ": steps((0, 50.0), (W, 60.0))},
              [swap(S[E1 + 4], 1.0, cash_per_share=60.0, cash_date=S[E1 + 6]), suspended(S[W])])
    assert returns(m, side) == near(0, 0.2 * side[1], 0)


def test_the_60_days_of_a_scheme_row_count_from_the_swap_session(side):
    # A11 4: legal date 55 sessions (77 days) before W, the row on the last trading day: the record's own, no doubt
    m = past(W - 55, scheme_dates={"A": {S[W - 1]}})
    assert returns(m, side) == near(0, 0.2 * side[1], 0)
    assert reasons(past(W - 55, scheme_dates={"A": {S[W - 50]}})) == {Reason.MISSING_TERMS}


def test_cash_and_cancellation_records_still_abort_on_a_name_that_trades():
    for kind, terms in (("cash", dict(cash_per_share=100.0, cash_date=S[W])), ("cancelled", {})):
        m = world(flat(until=W), {}, [Cessation("A", kind, "x", effective=S[E1 + 4], **terms), suspended(S[W])])
        assert Reason.CONFLICTING_EVIDENCE in reasons(m), kind


# ---------------------------------------------------------------- §2: an acquirer not yet listed

STOP = E1 + 5  # the swap's effective session; A's last close is the session before


def waiting(listing, first=None, a=None, new=None, share=None, price=130.0, unlisted=(), actions=None, **terms):
    first = listing if first is None else first
    day = listing if not isinstance(listing, int) else S[listing]
    new = new or flat(price, start=first if isinstance(first, int) else 10_000)
    return world(a or flat(until=STOP), {"NEW": new},
                 [swap(S[STOP], 1.0, share or S[STOP + 9], "NEW", listing_date=day, listing_source="circular", **terms)],
                 unlisted=unlisted, actions=actions or {})


@pytest.mark.parametrize("listing", [E3, E3 + 3])
def test_the_claim_keeps_its_carried_value_over_several_rebalances(side, listing):
    # two and three months: 100 at E2 and at E3 (F = E3 is known only at that close); 130 at the mark
    assert returns(waiting(listing), side) == near(0, 0, 0.3 * side[1])


def test_the_first_close_values_it_then_the_shares_are_delivered(side):
    new = steps((0, 130.0), (E3 + 4, 140.0), start=E3 + 3)
    # delivered by the mark: worth its open, 140
    assert returns(waiting(E3 + 3, new=new), side) == near(0, 0, 0.4 * side[1])
    # the documented share date is after the mark: the value of F stands
    assert returns(waiting(E3 + 3, new=new, share=S[MARK + 5]), side) == near(0, 0, 0.3 * side[1])


def test_the_new_shares_can_be_sold_with_a_short_history(side):
    # F = E3 - 4; delivered at E3 at 130 and sold there. A11 7: 4 sessions from F to the rank date E3 - 1
    m = waiting(E3 - 4)
    got = simulator.simulate(m, side[0])
    assert returns(m, side) == near(0, 0.3 * side[1], 0)
    assert got.rebalances[2].adv_short == (("NEW", 4),) and "NEW" not in got.rebalances[2].holdings


def test_the_short_window_is_the_mean_volume_since_the_first_close():
    m = waiting(E3 - 4)
    for k, day in enumerate(S[E3 - 4:E3]):
        m.rows["NEW"][day] = replace(m.rows["NEW"][day], qty=1000.0 * (k + 1))
    data = simulator.Data(m)
    assert data.adv("NEW", S[E3 - 1], S[E3], True) == 2500.0  # (1000 + 2000 + 3000 + 4000) / 4
    with pytest.raises(PitAbort):
        data.adv("NEW", S[E3 - 1], S[E3], False)  # a buy needs the full window


@pytest.mark.parametrize("late, ok", [(0, True), (5, True), (6, False)])
def test_the_first_close_must_come_within_five_sessions(side, late, ok):
    m = waiting(E3 + 3, E3 + 3 + late)
    if ok:
        assert returns(m, side) == near(0, 0, 0.3 * side[1])
    else:
        assert reasons(m) == {Reason.NO_ACQUIRER_CLOSE}


def test_a_listing_date_on_a_closed_day_is_the_next_session(side):
    i = next(i for i in range(E3 + 2, MARK) if S[i].weekday() == 0)
    m = world(flat(until=STOP), {"NEW": flat(130.0, start=i + 5)},
              [swap(S[STOP], 1.0, S[STOP], "NEW", listing_date=S[i] - timedelta(2), listing_source="c")])
    assert returns(m, side) == near(0, 0, 0.3 * side[1])  # the fifth session after the Monday


def test_listing_after_the_mark(side):
    assert returns(waiting(MARK + 3), side) == near(0, 0, 0.3 * side[1])           # F by the end of the data
    assert returns(waiting(S[LAST] + timedelta(9)), side) == near(0, 0, -side[1])  # after it: 0 (A2 §1, rule 3)
    # 25 in documented cash still counts (A11 8)
    m = waiting(S[LAST] + timedelta(9), cash_per_share=25.0, cash_date=S[STOP])
    assert returns(m, side) == near(0, 0, -0.75 * side[1])
    # A11 11: listed inside the data, no close, and the five sessions run past its end
    assert reasons(waiting(LAST - 2, 10_000)) == {Reason.NO_ACQUIRER_CLOSE}


def test_cash_and_carried_value_are_never_counted_together(side):
    # 130 + 20 a share from F on; the cash was payable long before E2 and must not show there (A11 8)
    m = waiting(E3 + 3, cash_per_share=20.0, cash_date=S[STOP])
    assert returns(m, side) == near(0, 0, 0.5 * side[1])


@pytest.mark.parametrize("at", [STOP, STOP + 3, E3 + 3])
def test_an_acquirer_split_up_to_the_first_close(side, at):
    split = {"NEW": [Action("NEW", Kind.SPLIT, S[at], "x", **SPLIT)]}
    assert reasons(waiting(E3 + 3, actions=split)) == {Reason.MISSING_TERMS}
    # confirmed for F: one share of 130, not two and not a half
    assert returns(waiting(E3 + 3, actions=split, basis_confirmed="letter"), side) == near(0, 0, 0.3 * side[1])


def test_an_acquirer_split_after_the_first_close(side):
    # A4 §8c: 130 then 65 after two for one, delivered before the mark: two shares of 65
    split = {"NEW": [Action("NEW", Kind.SPLIT, S[E3 + 6], "x", **SPLIT)]}
    new = steps((0, 130.0), (E3 + 6, 65.0), start=E3 + 3)
    assert returns(waiting(E3 + 3, new=new, actions=split), side) == near(0, 0, 0.3 * side[1])
    assert returns(waiting(E3 + 3, new=new, actions=split, share=S[E3 + 9]), side) == near(0, 0, 0.3 * side[1])
    # A11 reading of 9: with no date on the terms, the split puts them in doubt wherever it is
    assert reasons(waiting(E3 + 3, new=new, actions=split, terms_dated=None)) == {Reason.MISSING_TERMS}


def test_undated_terms_without_a_share_event_need_no_confirmation(side):
    assert returns(waiting(E3 + 3, terms_dated=None), side) == near(0, 0, 0.3 * side[1])


def test_an_acquirer_that_had_traded_before_is_not_this_case(side):
    old = lambda i: 130.0 if i < E1 - 40 or i >= E3 + 3 else None
    assert Reason.NO_ACQUIRER_CLOSE in reasons(waiting(E3 + 3, new=old))  # A4 §8b: 5 sessions from the swap
    back = lambda i: 130.0 if i < E1 - 40 or i >= STOP + 4 else None
    assert returns(waiting(E3 + 3, new=back), side) == near(0.3 * side[1], 0, 0)


def test_a_close_before_the_listing_date_aborts():
    early = lambda i: 130.0 if i == E2 + 4 or i >= E3 + 3 else None
    assert reasons(waiting(E3 + 3, new=early)) == {Reason.CONFLICTING_EVIDENCE}


def test_a_waiting_claim_after_a_swap_session(side):
    # §1 and §2 together: legal date E1 + 4, trades to E2 + 5, suspended W, NEW listed after E3
    m = world(flat(until=W), {"NEW": flat(130.0, start=E3 + 3)},
              [swap(S[E1 + 4], 1.0, S[E1 + 9], "NEW", listing_date=S[E3 + 3], listing_source="c"), suspended(S[W])])
    assert returns(m, side) == near(0, 0, 0.3 * side[1])


def test_the_last_close_run_does_not_wait(side):
    assert returns(waiting(E3 + 3), side, last_close_exit=True) == near(0, 0, 0)


def test_the_result_lists_each_waiting_claim(side):
    got = simulator.simulate(waiting(E3 + 3), side[0]).waited
    # from the swap's session to F, both counted; carried at E2 and E3 at w of equity
    assert got == [{"security": "A", "first": S[STOP], "last": S[E3 + 3], "sessions": E3 + 3 - STOP + 1,
                    "largest_share": pytest.approx(side[1])}]
    got = simulator.simulate(waiting(MARK + 3), side[0]).waited
    assert (got[0]["last"], got[0]["sessions"]) == (S[MARK], MARK - STOP + 1)
    assert simulator.simulate(past(E1 + 4), side[0]).waited == []


# ---------------------------------------------------------------- §3: when an accepted offer is paid

@pytest.mark.parametrize("paid, usable", [(-6, E2), (0, E2), (4, E2), (E2 - STOP + 2, E3)])
def test_the_offer_is_paid_before_on_and_after_the_delisting_date(side, paid, usable):
    # 110 a share from the delisting date STOP: +0.1 w in the first month; a claim until the cash is usable
    m = world(flat(until=STOP), {}, [Cessation("A", "cash", "offer", effective=S[STOP], cash_per_share=110.0,
                                               cash_date=S[STOP + paid], terms_dated=DOC)])
    assert returns(m, side) == near(0.1 * side[1], 0, 0)
    claims = [r.claims for r in simulator.simulate(m, side[0]).rebalances]
    owed = 1.1 * side[1] * 10_000_000
    assert claims == pytest.approx([0, owed if usable == E3 else 0, 0])


# ---------------------------------------------------------------- §4: later cash and second securities

def cash_part(amount, paid):
    return Part("cash", "s", amount=amount, paid=paid)


def security(units, payments=(), isin="INEPREF", series="P1"):
    return Part("security", "s", units=units, isin=isin, series=series, payments=tuple(payments))


def dividend(amount, ex, paid):
    return Payment("dividend", amount, S[paid], "s", ex_date=S[ex])


def redeemed(amount, paid):
    return Payment("redemption", amount, S[paid], "s")


def with_parts(*parts, closes=(), at=STOP, kind="swap", **kw):
    """A is worth 100 in the main consideration (2 ACQ of 50, or cash) and `parts` come on top."""
    record = (swap(S[at], 2.0, S[at], parts=parts) if kind == "swap"
              else Cessation("A", "cash", "offer", effective=S[at], cash_per_share=100.0, cash_date=S[at],
                             terms_dated=DOC, parts=parts))
    book = {("INEPREF", "P1"): {S[i]: p for i, p in closes}}
    return world(kw.pop("a", flat(until=at)), {"ACQ": flat(50.0)}, [record], part_closes=book, **kw)


@pytest.mark.parametrize("kind", ["swap", "cash"])
@pytest.mark.parametrize("paid, month", [(STOP, 0), (E2 - 1, 0), (E2, 1), (E2 + 3, 1), (E3, 2), (MARK - 1, 2)])
def test_later_cash_counts_after_what_was_delivered_is_sold(side, kind, paid, month):
    # 30 an old share. The ACQ shares are sold at E2; the cash still comes. Paid on a rebalance: 0 at that open
    want = [0, 0, 0]
    want[month] = 0.3 * side[1]
    assert returns(with_parts(cash_part(30.0, S[paid]), kind=kind), side) == near(*want)


def test_later_cash_on_a_closed_day_counts_on_the_next_session(side):
    monday = next(i for i in range(E2 + 1, E3) if S[i].weekday() == 0)
    assert returns(with_parts(cash_part(30.0, S[monday] - timedelta(1))), side) == near(0, 0.3 * side[1], 0)
    # the mark is a Monday: paid on the Sunday before is paid on the mark
    assert S[MARK].weekday() == 0
    assert reasons(with_parts(cash_part(30.0, S[MARK] - timedelta(1)))) == {Reason.MISSING_TERMS}


@pytest.mark.parametrize("paid, reason", [(STOP - 1, Reason.CONFLICTING_EVIDENCE), (MARK, Reason.MISSING_TERMS),
                                          (MARK + 5, Reason.MISSING_TERMS)])
def test_later_cash_outside_the_swap_session_and_the_mark_aborts(paid, reason):
    assert reasons(with_parts(cash_part(30.0, S[paid]))) == {reason}


# name: (closes, payments, per unit counted in each month)
SECOND = {
    "trades first": ([(E2 + 3, 40.0), (E2 + 4, 90.0)], [], (0, 40, 0)),
    "is redeemed first": ([], [redeemed(45.0, E3 + 2)], (0, 0, 45)),
    "trades, then is redeemed": ([(E2 + 3, 40.0)], [redeemed(45.0, E3 + 2)], (0, 40, 0)),
    "is redeemed, then trades": ([(E3 + 2, 40.0)], [redeemed(45.0, E2 + 3)], (0, 45, 0)),
    "dividend, then trades": ([(E3 + 2, 40.0)], [dividend(5.0, E2 + 1, E2 + 3)], (0, 5, 40)),
    "ex before the close, paid after": ([(E2 + 3, 40.0)], [dividend(5.0, E2 + 3, E3 + 1)], (0, 40, 5)),
    "ex after the close": ([(E2 + 3, 40.0)], [dividend(5.0, E2 + 4, E3 + 1)], (0, 40, 0)),
    "dividend, then redeemed": ([], [dividend(5.0, STOP + 1, E2 - 2), redeemed(45.0, E3 + 2)], (5, 0, 45)),
    "dividend with the redemption": ([], [dividend(5.0, E3, E3 + 2), redeemed(45.0, E3 + 2)], (0, 0, 50)),
    "dividend after the redemption": ([], [dividend(5.0, E3, E3 + 3), redeemed(45.0, E3 + 2)], (0, 0, 45)),
    "closed on a rebalance": ([(E3, 40.0)], [], (0, 0, 40)),
    "traded before the swap session": ([(STOP - 9, 70.0), (STOP + 2, 40.0)], [], (40, 0, 0)),
    "redeemed after the mark": ([(E2 + 3, 40.0)], [redeemed(45.0, MARK + 2)], (0, 40, 0)),
}


@pytest.mark.parametrize("name", SECOND)
def test_a_second_security_counts_once(side, name):
    closes, payments, months = SECOND[name]
    # half a unit an old share of 100: x a unit adds x / 200 of A's weight
    m = with_parts(security(0.5, payments), closes=closes)
    assert returns(m, side) == near(*[x / 200 * side[1] / (1 + sum(months[:k]) / 200 * side[1])
                                      for k, x in enumerate(months)])


BAD = {
    "never settled": ([], [], Reason.MISSING_TERMS),
    "only a dividend": ([], [dividend(5.0, E2, E2 + 3)], Reason.MISSING_TERMS),
    "first close on the mark": ([(MARK, 40.0)], [], Reason.MISSING_TERMS),
    "redeemed on the mark": ([], [redeemed(45.0, MARK)], Reason.MISSING_TERMS),
    "a dividend that counts, unpaid at the mark": ([(E2 + 3, 40.0)], [dividend(5.0, E2, MARK)], Reason.MISSING_TERMS),
    "close and redemption on one session": ([(E2 + 3, 40.0)], [redeemed(45.0, E2 + 3)], Reason.SAME_DAY_ORDER),
    "two redemptions": ([], [redeemed(20.0, E2 + 3), redeemed(25.0, E3 + 3)], Reason.MISSING_TERMS),
    "paid before the swap session": ([(E2 + 3, 40.0)], [dividend(5.0, STOP - 3, STOP - 1)], Reason.CONFLICTING_EVIDENCE),
    "ex before the swap session": ([(E2 + 3, 40.0)], [dividend(5.0, STOP - 3, STOP + 1)], Reason.CONFLICTING_EVIDENCE),
    "paid before its ex-date": ([(E2 + 3, 40.0)], [dividend(5.0, E2 + 2, E2)], Reason.CONFLICTING_EVIDENCE),
}


@pytest.mark.parametrize("name", BAD)
def test_a_second_security_that_cannot_be_settled_aborts(name):
    closes, payments, reason = BAD[name]
    assert reasons(with_parts(security(0.5, payments), closes=closes)) == {reason}


def test_the_series_and_isin_of_the_record_decide():
    m = with_parts(security(0.5, series="P2"), closes=[(E2 + 3, 40.0)])
    assert reasons(m) == {Reason.MISSING_TERMS}


def test_a_holding_bought_in_two_months_carries_the_part_on_every_share(side):
    # A falls to 80 before E2, where it is bought back up to w of equity V = 1 - 0.2 w: wV / 80 shares, more than
    # the w / 100 of E1. It stops at W; 1.6 ACQ of 50 keep the 80, and 10 more on every share is 0.125 of it
    a = steps((0, 100.0), (E1 + 5, 80.0), until=W)
    m = world(a, {"ACQ": flat(50.0)}, [swap(S[W], 1.6, S[W], parts=(cash_part(10.0, S[E3 + 2]),))])
    got = simulator.simulate(m, side[0]).rebalances
    assert got[1].holdings["A"] > got[0].holdings["A"]
    assert returns(m, side) == near(-0.2 * side[1], 0, 0.125 * side[1])


def test_two_companies_with_parts_on_one_day(side):
    # A pays 30 and F1 pays 10 on one session, each on a base of 100
    m = with_parts(cash_part(30.0, S[E2 + 3]))
    m = world(flat(until=STOP), {"ACQ": flat(50.0)}, m.cessations["A"])
    m.cessations["F1"] = [replace(m.cessations["A"][0], security="F1", parts=(cash_part(10.0, S[E2 + 3]),))]
    m.rows["F1"] = {d: r for d, r in m.rows["F1"].items() if d < S[STOP]}
    extra = {f"G{k}": {d: replace(r, symbol=f"G{k}", isin=f"G{k}") for d, r in m.rows["F2"].items()} for k in range(2)}
    m.rows.update(extra)
    m = replace(m, members={d: v | set(extra) for d, v in m.members.items()})
    # benchmark: 7 names. basket: 7 // 2 = 3 names, A, F1 and F2
    w = 0.995 / 7 if side[0].top_divisor == 1 else 0.995 / 3
    assert returns(m, side) == near(0, 0.4 * w, 0)


def test_a_part_waits_for_the_first_close_of_an_unlisted_acquirer(side):
    # paid in the first month, while the old close of 100 is still carried: counted from F with the new shares
    m = waiting(E3 + 3, parts=(cash_part(30.0, S[STOP + 2]),))
    assert returns(m, side) == near(0, 0, 0.6 * side[1])
    m = waiting(E2 + 3, parts=(cash_part(30.0, S[STOP + 2]),))
    assert returns(m, side) == near(0, 0.6 * side[1], 0)


def test_the_share_basis_rule_covers_parts():
    split = {"A": [Action("A", Kind.SPLIT, S[E1 + 2], "x", **SPLIT)]}
    a = steps((0, 100.0), (E1 + 2, 50.0), until=STOP)
    m = with_parts(cash_part(30.0, S[E2 + 3]), kind="cash", a=a, actions=split)
    assert reasons(m) == {Reason.MISSING_TERMS}


def test_the_last_close_run_gets_no_part_and_does_not_need_it(side):
    # sold at the last close before the record applies
    m = with_parts(cash_part(30.0, S[E2 + 3]))
    assert returns(m, side, last_close_exit=True) == near(0, 0, 0)


def test_two_records_with_different_parts_disagree():
    m = with_parts(cash_part(30.0, S[E2 + 3]))
    m.cessations["A"].append(replace(m.cessations["A"][0], parts=()))
    assert reasons(m) == {Reason.CONFLICTING_EVIDENCE}


def test_a_part_is_outside_the_invested_gate_until_it_is_cash(side):
    m = with_parts(cash_part(30.0, S[E3]))
    got = simulator.simulate(m, side[0])
    assert [r.equity for r in got.rebalances] == pytest.approx([1e7, 1e7, 1e7]) and got.rebalances[2].claims == 0
    assert got.terminal_equity == pytest.approx(1e7 * (1 + 0.3 * side[1]))


def test_the_result_lists_each_part_and_how_it_was_settled(side):
    m = with_parts(security(0.5, [dividend(5.0, E2 + 1, E2 + 3), redeemed(45.0, MARK + 2)]),
                   cash_part(30.0, S[E3 + 1]), closes=[(E3 + 2, 40.0)])
    got = simulator.simulate(m, side[0]).parts
    assert got == [{"security": "A", "part": "security INEPREF P1", "counted": [
        (S[E2 + 3], "dividend", 2.5), (S[E3 + 2], "first close", 20.0)]},
        {"security": "A", "part": "cash", "counted": [(S[E3 + 1], "cash", 30.0)]}]


# ---------------------------------------------------------------- §5: cancelled for nothing under a plan

@pytest.mark.parametrize("withdrawn, month", [(E3 - 5, 1), (E3, 1), (E3 + 1, 2)])
def test_frozen_from_the_suspension_and_nothing_from_the_withdrawal(side, withdrawn, month):
    # suspended STOP at 100: unsellable at E2, so still held there; 0 from the withdrawal day, its open included
    m = world(flat(until=STOP), {}, [suspended(S[STOP]), Cessation("A", "cancelled", "plan", effective=S[withdrawn])])
    want = [0, 0, 0]
    want[month] = -side[1]
    assert returns(m, side) == near(*want)
    second = simulator.simulate(m, side[0]).rebalances[1]
    assert "A" not in second.trades and second.holdings["A"] == pytest.approx(side[1] * 1e7 / 100)


def test_weekly_trades_after_the_suspension_can_be_sold(side):
    # A11 16: it trades on E2, so it is an ordinary name there; off the list, it is sold at 100
    a = lambda i: 100.0 if i < STOP or i == E2 else None
    m = world(a, {}, [suspended(S[STOP]), Cessation("A", "cancelled", "plan", effective=S[E3 - 5])],
              unlisted=[fuzz.ENDS[14]])
    assert returns(m, side) == near(0, 0, 0)


# ---------------------------------------------------------------- §6: open cases

def with_case(since, m=None, who="A", **kw):
    m = m or world(kw.pop("a", flat()), kw.pop("others", {}), **kw)
    return replace(m, open_cases={who: [OpenCase("demerger", "the ex-date", since, "searched")]})


def opened(m):
    return Reason.OPEN_CASE in reasons(m)


def test_an_open_case_on_a_name_held_ranked_or_bought_from_its_date():
    gone = [fuzz.ENDS[14], fuzz.ENDS[15]]  # held from E1, off the list at the next rank date: sold at E2
    assert not opened(with_case(S[E2 + 1], unlisted=gone))          # held only before `from`
    assert opened(with_case(S[E2], unlisted=gone))                  # sold at the open on `from`: held on it
    assert opened(with_case(S[E1 + 3], unlisted=gone))
    late = [fuzz.ENDS[13], fuzz.ENDS[14]]
    assert opened(with_case(S[E1 + 3], unlisted=late))              # bought after it, at E3
    assert opened(with_case(None, unlisted=late))                   # unknown date: from the start of the data
    assert opened(with_case(S[MARK]))                               # held into the mark
    assert not opened(with_case(S[MARK + 1]))                       # nothing after the mark can change it


def test_ranked_does_not_need_eligibility():
    # an unrecorded 45% fall removes A from the eligible names (40% rule), but not from the raw checks
    drop = steps((0, 100.0), (E1 - 40, 55.0))
    m = with_case(S[E1 - 40], a=drop)
    assert not simulator.walk(simulator.Data(replace(m, open_cases={})), SIDES["benchmark"][0]).held.get("A")
    assert opened(m)
    # listed but too thinly traded for the raw checks, and never held
    thin = with_case(S[E1 - 40], a=drop)
    thin.rows["A"] = {d: replace(r, qty=1000.0) for d, r in thin.rows["A"].items()}
    assert not opened(thin)


def test_ranked_but_not_bought():
    # listed and traded at every rank date, no opening price at any rebalance: never bought
    m = with_case(S[E1 - 40])
    for i in (E1, E2, E3):
        m.rows["A"][S[i]] = replace(m.rows["A"][S[i]], open=0.0)
    assert not simulator.walk(simulator.Data(m), SIDES["benchmark"][0]).held.get("A")
    assert opened(m)


def test_never_held_and_never_listed_is_not_in_scope(side):
    m = with_case(None, unlisted=[fuzz.ENDS[k] for k in RANKS])
    assert returns(m, side) == near(0, 0, 0)


def test_a_converted_or_owed_company_counts_as_held():
    m = with_parts()
    assert opened(with_case(S[E3 + 3], m))                          # converted long before, a payment unknown
    assert not opened(with_case(S[MARK + 1], m))
    owed = world(flat(until=STOP), {"ACQ": flat(100.0)}, [swap(S[STOP], 1.0, S[E3 + 4])])
    assert opened(with_case(S[E3 + 2], owed, who="ACQ"))            # its shares are due from a claim
    assert opened(with_case(S[E3 + 2], waiting(E3 + 6), who="NEW"))  # and from a claim that waits for them


def test_a_name_frozen_at_the_mark_counts_to_the_end_of_the_data():
    m = world(flat(until=E3 + 5), {}, [suspended(S[E3 + 5])])
    assert opened(with_case(S[MARK + 9], m))


def test_no_effect_records_close_together_do_not_clash():
    # A11 18
    idle = [Action("A", Kind.NO_EFFECT, S[E1 + 2], "x", row="r"), Action("A", Kind.NO_EFFECT, S[E1 + 20], "y", row="s")]
    assert not reasons(world(flat(), {}, actions={"A": idle}))


def test_both_lists_abort_alike():
    # the two arms differ only in the lists: A on one, not on the other
    m = with_case(S[E1 + 3])
    other = replace(m, members={d: v - {"A"} for d, v in m.members.items()})
    assert opened(m) and not opened(other)


# ---------------------------------------------------------------- found by the first review and the mutants

def sunday_before(i):
    """The first Monday session from i on, and the Sunday before it."""
    i = next(k for k in range(i, i + 6) if S[k].weekday() == 0)
    return i, S[i] - timedelta(1)


def test_an_event_of_the_second_security_puts_its_units_in_doubt(side):
    def of(day, **kw):
        m = with_parts(security(0.5), closes=[(E2 + 3, 40.0)], **kw)
        return replace(m, part_events={("INEPREF", "P1"): {S[day]}})

    for day in (STOP - 4, STOP, E2 + 1, E2 + 3):   # from the terms document to the first close
        assert reasons(of(day)) == {Reason.MISSING_TERMS}
    assert returns(of(E2 + 4), side) == near(0, 0.2 * side[1], 0)           # after it nothing is held
    assert returns(of(200 - 9), side) == near(0, 0.2 * side[1], 0)          # before the document
    confirmed = lambda m: replace(m, cessations={"A": [replace(c, basis_confirmed="c") for c in m.cessations["A"]]})
    assert returns(confirmed(of(STOP - 4)), side) == near(0, 0.2 * side[1], 0)
    assert reasons(confirmed(of(E2 + 1))) == {Reason.MISSING_TERMS}         # confirmed for the swap session only
    undated = lambda m: replace(m, cessations={"A": [replace(c, terms_dated=None) for c in m.cessations["A"]]})
    assert reasons(undated(of(200 - 9))) == {Reason.MISSING_TERMS}
    late = lambda m: replace(m, cessations={"A": [replace(c, terms_dated=S[E3]) for c in m.cessations["A"]]})
    assert reasons(late(of(E2 + 9))) == {Reason.MISSING_TERMS}


def test_a_split_on_the_first_close_with_terms_dated_later():
    split = {"NEW": [Action("NEW", Kind.SPLIT, S[E3 + 3], "x", **SPLIT)]}
    late = dict(terms_dated=S[E3 + 5])
    assert reasons(waiting(E3 + 3, actions=split, **late)) == {Reason.MISSING_TERMS}


def test_two_legal_dates_disagree():
    m = world(flat(until=W), {"ACQ": flat(50.0)}, [swap(S[E1 + 4], 2.0), swap(S[E1 + 9], 2.0), suspended(S[W])])
    assert reasons(m) == {Reason.CONFLICTING_EVIDENCE}


def test_an_acquirer_that_is_not_in_the_data_at_all():
    m = waiting(E3)
    del m.rows["NEW"]
    assert Reason.NO_ACQUIRER_CLOSE in reasons(m)


def test_an_open_case_after_the_mark_on_a_company_converted_just_before_it():
    m = world(flat(until=E3 + 5), {"ACQ": flat(100.0)}, [swap(S[E3 + 5])])
    assert opened(with_case(S[MARK], m)) and not opened(with_case(S[MARK + 1], m))


def test_a_payment_while_an_ordinary_swap_still_waits_for_its_first_close_aborts(side):
    # ACQ first closes two sessions after the rebalance: A is still carried there at its old close, which holds the
    # value of the payment. A11 8 decides that for an unlisted acquirer only, so here the owner has to.
    new = lambda i: None if E2 - 2 <= i < E2 + 2 else 50.0
    def paid(day):
        return world(flat(until=E2 - 2), {"ACQ": new}, [swap(S[E2 - 2], 2.0, parts=(cash_part(30.0, S[day]),))])
    assert reasons(paid(E2 - 1)) == {Reason.MISSING_TERMS}
    assert returns(paid(E2), side) == near(0, 0.3 * side[1], 0)


def test_a_claim_that_waits_at_no_rebalance_has_no_measured_share(side):
    m = waiting(STOP + 3)
    assert returns(m, side) == near(0.3 * side[1], 0, 0)
    assert simulator.simulate(m, side[0]).waited[0]["largest_share"] is None


def test_the_largest_share_is_the_largest_not_the_last():
    # the four others fall to 80 before E2 and are back before E3. Equity at E2: 0.005 + w + 4 x 0.8 w, of which A is w.
    dip = steps((0, 100.0), (E2 - 2, 80.0), (E2 + 5, 100.0))
    m = waiting(E3 + 3)
    m = world(flat(until=STOP), {"NEW": flat(130.0, start=E3 + 3), **{f"F{k}": dip for k in range(1, 5)}},
              [c for c in m.cessations["A"]])
    m = replace(m, members={d: frozenset(["A", "F1", "F2", "F3", "F4"]) for d in m.members})
    w = 0.995 / 5
    got = simulator.simulate(m, SIDES["benchmark"][0]).waited[0]["largest_share"]
    assert got == pytest.approx(w / (0.005 + w + 4 * w * 0.8))


def test_the_short_window_ends_with_63_sessions_even_if_some_have_no_trade():
    # F = E2 + 3 - 70: 70 sessions exist by the rank date but only 50 have a trade: the ordinary rule applies, and fails
    first = 302 - 70
    new = lambda i: 130.0 if i >= first and not first + 5 <= i < first + 25 else None
    m = world(flat(until=first - 4), {"NEW": new}, [swap(S[first - 4], 1.0, S[first + 2], "NEW", listing_date=S[first],
                                                         listing_source="l")])
    with pytest.raises(PitAbort) as exc:
        simulator.Data(m).adv("NEW", S[302], S[303], True)
    assert exc.value.problems[0].reason is Reason.NO_ADV


def test_dates_on_closed_days_before_the_acquirer_lists():
    monday, sunday = sunday_before(STOP)
    a = {"A": flat(until=monday)}
    # effective on Saturday, listed on Sunday: both take effect on Monday, so the acquirer is not waited for
    m = world(a["A"], {"NEW": flat(100.0, start=monday + 2)}, [swap(sunday - timedelta(1), 1.0, S[MARK + 5], "NEW",
              listing_date=sunday, listing_source="l")])
    assert simulator.simulate(m, SIDES["benchmark"][0]).waited == []


def test_the_swap_session_of_a_notice_dated_on_a_closed_day(side):
    monday, sunday = sunday_before(W)
    m = world(flat(until=monday), {"ACQ": steps((0, 50.0), (monday, 60.0))},
              [swap(S[E1 + 4], 2.0, S[E1 + 5], cash_per_share=1.0, cash_date=S[E1 + 5]), suspended(sunday),
               suspended(S[monday])])
    c = m.cessations["A"][0]
    assert (c.legal, c.effective, c.share_date, c.cash_date) == (S[E1 + 4], S[monday], S[monday], S[monday])
    assert returns(m, side) == near(0, 0.21 * side[1], 0)


def test_a_notice_on_the_legal_date_does_not_count_beside_a_later_one(side):
    assert returns(past(E1 + 4, notices=[E1 + 4, W]), side) == near(0, 0.2 * side[1], 0)


def test_new_shares_first_closed_on_the_last_session_are_usable_after_the_data():
    m = waiting(LAST, share=S[STOP])
    assert m.cessations["A"][0].share_date == S[LAST] + timedelta(1)


def test_an_open_case_from_a_closed_day_is_shown_on_the_next_session():
    monday, sunday = sunday_before(E1 + 3)
    assert {p.on for p in fuzz.walk(with_case(sunday)) if p.reason is Reason.OPEN_CASE} == {S[monday]}


def test_an_open_case_on_an_acquirer_whose_shares_never_arrive():
    owed = world(flat(until=STOP), {"ACQ": flat(100.0)}, [swap(S[STOP], 1.0, S[MARK + 5])])
    assert opened(with_case(S[E3 + 2], owed, who="ACQ"))


def test_an_acquirer_action_on_a_closed_day_beside_the_first_close():
    monday, sunday = sunday_before(E3 + 2)
    pays = {"NEW": [Action("NEW", Kind.DIVIDEND, sunday, "x", amount=1.0)]}
    ok = dict(basis_confirmed="c")
    assert Reason.SAME_DAY_ORDER in reasons(waiting(monday, actions=pays, **ok))
    # beside the swap's effective session it is long before F, and says nothing about the claim
    stop, sunday = sunday_before(STOP)
    pays = {"NEW": [Action("NEW", Kind.DIVIDEND, sunday, "x", amount=1.0)]}
    m = world(flat(until=stop), {"NEW": flat(130.0, start=E3 + 3)},
              [swap(S[stop], 1.0, S[stop], "NEW", listing_date=S[E3 + 3], listing_source="l", **ok)], actions=pays)
    assert Reason.SAME_DAY_ORDER not in reasons(m)


def test_an_unlisted_acquirer_is_in_scope_from_the_terms_to_its_first_close():
    m = waiting(E3 + 3, first=E3 + 5, share=S[STOP])
    claims = simulator.walk(simulator.Data(m), SIDES["benchmark"][0]).claims
    assert {(a, b) for _, a, b in claims} == {(DOC, S[E3 + 6])}
    never = waiting(E3 + 3, first=E3 + 5, share=S[STOP], terms_dated=None)
    assert {a for _, a, _ in simulator.walk(simulator.Data(never), SIDES["benchmark"][0]).claims} == {S[0]}


# ---------------------------------------------------------------- found by the second review and the mutants

def test_a_dividend_of_the_second_security_in_the_official_file_needs_its_payment(side):
    def of(day, *payments):
        m = with_parts(security(0.5, payments), closes=[(E2 + 3, 40.0)])
        return replace(m, part_dividends={("INEPREF", "P1"): {S[day]: official}})

    official = [5.0]
    for day in (STOP, E2 + 1, E2 + 3):
        assert reasons(of(day)) == {Reason.MISSING_TERMS}
    for day in (STOP - 1, E2 + 4):   # before the swap session, and after the first close, it is not ours
        assert returns(of(day), side) == near(0, 0.2 * side[1], 0)
    paid = lambda: of(E2 + 1, dividend(5.0, E2 + 1, E2 + 2))
    assert returns(paid(), side) == near(0, 0.225 * side[1], 0)
    official = [None]                # stated as a percentage: the document decides
    assert returns(paid(), side) == near(0, 0.225 * side[1], 0)
    for official in ([5.0, 3.0], [5.0, None], [4.0]):   # one more on that date, or another amount
        assert reasons(paid()) == {Reason.MISSING_TERMS}


def test_the_edges_of_the_doubt_about_a_second_security(side):
    def of(day, closes, payments=(), **kw):
        m = with_parts(security(0.5, payments), closes=closes)
        m = replace(m, cessations={"A": [replace(c, **kw) for c in m.cessations["A"]]})
        return replace(m, part_events={("INEPREF", "P1"): {S[day]}})

    sure, close = dict(basis_confirmed="c"), [(E2 + 3, 40.0)]
    assert reasons(of(STOP, close, **sure)) == {Reason.MISSING_TERMS}   # their order is not known, as for a ratio (A9 7)
    assert returns(of(STOP - 1, close, **sure), side) == near(0, 0.2 * side[1], 0)
    assert reasons(of(E2 + 3, close, **sure)) == {Reason.MISSING_TERMS}
    # redeemed first: what happens before a later first close is not ours
    assert returns(of(E3, [(E3 + 2, 40.0)], [redeemed(40.0, E2 + 3)]), side) == near(0, 0.2 * side[1], 0)


def test_two_listing_dates_disagree():
    m = waiting(E3)
    a = m.cessations["A"][0]
    assert Reason.CONFLICTING_EVIDENCE in reasons(replace(m, cessations={"A": [a, replace(a, listing_date=S[E3 - 1])]}))


def test_the_short_window_ends_on_the_63rd_session():
    for first, ok in ((302 - 61, True), (302 - 62, False)):   # 62 and 63 sessions by the rank date, three without a trade
        new = lambda i: 130.0 if i >= first and not first + 5 <= i < first + 8 else None
        m = world(flat(until=first - 4), {"NEW": new}, [swap(S[first - 4], 1.0, S[first + 2], "NEW",
                                                             listing_date=S[first], listing_source="l")])
        if ok:
            assert simulator.Data(m).adv("NEW", S[302], S[303], True)
        else:
            with pytest.raises(PitAbort):
                simulator.Data(m).adv("NEW", S[302], S[303], True)


def test_the_scope_of_an_acquirer():
    claims = lambda m: [(a, b) for _, a, b in simulator.walk(simulator.Data(m), SIDES["benchmark"][0]).claims]
    assert {a for a, _ in claims(past(E1 + 4))} == {DOC}
    # first close after the mark, never delivered: to the close after that one, which may value the shares
    assert claims(waiting(MARK + 3, share=S[MARK + 9]))[-1][1] == S[MARK + 4]


def test_two_documents_of_one_record_are_judged_together():
    # same terms, one written before the second security's split and one after it: in doubt, whatever their order
    m = replace(with_parts(security(0.5), closes=[(E2 + 3, 40.0)]), part_events={("INEPREF", "P1"): {S[STOP - 9]}})
    early = m.cessations["A"][0]
    late = replace(early, source="other", terms_dated=S[STOP - 4])
    for both in ([early, late], [late, early]):
        assert reasons(replace(m, cessations={"A": both})) == {Reason.MISSING_TERMS}
    sure = replace(late, basis_confirmed="c")
    assert not reasons(replace(m, cessations={"A": [early, sure]}))


@pytest.mark.parametrize("kind", ["cash", "swap", "waiting"])
def test_a_name_frozen_at_the_mark_whose_record_or_value_comes_later(kind):
    at = MARK + 8
    cash = Cessation("A", "cash", "offer", effective=S[at], cash_per_share=100.0, cash_date=S[at], terms_dated=DOC)
    stopped = suspended(S[MARK - 3])
    m = {"cash": lambda: world(flat(until=MARK - 3), {}, [cash, stopped]),
         "swap": lambda: world(flat(until=MARK - 3), {"ACQ": flat(100.0)}, [swap(S[at]), stopped]),
         "waiting": lambda: waiting(at, share=S[at])}[kind]()
    assert opened(with_case(S[MARK + 3], m))


def test_a_part_is_listed_when_it_was_counted(side):
    # paid before NEW first closes: counted with that close (A11 8). If NEW never closes in the data, on its own date.
    m = waiting(E3 + 3, parts=(cash_part(30.0, S[E1 + 9]),))
    assert simulator.simulate(m, side[0]).parts[0]["counted"] == [(S[E3 + 3], "cash", 30.0)]
    m = waiting(S[LAST] + timedelta(40), new=lambda i: None, parts=(cash_part(30.0, S[E1 + 9]),))
    assert simulator.simulate(m, side[0]).parts[0]["counted"] == [(S[E1 + 9], "cash", 30.0)]


# ---------------------------------------------------------------- found by the third review

def test_the_scope_of_an_acquirer_goes_back_to_the_oldest_document():
    m = waiting(E3 + 3, terms_dated=S[E1 + 2])
    late = m.cessations["A"][0]
    for both in ([late, replace(late, source="o", terms_dated=DOC)], [replace(late, source="o", terms_dated=DOC), late]):
        got = simulator.walk(simulator.Data(replace(m, cessations={"A": both})), SIDES["benchmark"][0]).claims
        assert {a for _, a, _ in got} == {DOC}
    parts = with_parts(cash_part(30.0, S[E2 + 3]))
    assert {a for _, a, _ in simulator.walk(simulator.Data(parts), SIDES["benchmark"][0]).claims} == {DOC}


def test_two_companies_give_one_acquirer_different_listing_dates():
    def both(day):
        f = replace(swap(S[STOP], 1.0, S[STOP + 9], "NEW", listing_date=S[day], listing_source="l"), security="F1")
        m = world(flat(until=STOP), {"NEW": flat(130.0, start=E3 + 2), "F5": flat(), "F6": flat()},
                  waiting(E3).cessations["A"])
        m = replace(m, members={d: v | {"F5", "F6"} for d, v in m.members.items()})  # four are left when two stop
        rows = {**m.rows, "F1": {d: r for d, r in m.rows["F1"].items() if d < S[STOP]}}
        return simulator.placed(replace(m, rows=rows, cessations={**m.cessations, "F1": [f]}))

    assert not reasons(both(E3))
    assert reasons(both(E3 + 1)) == {Reason.CONFLICTING_EVIDENCE}


def test_a_notice_on_a_closed_day_and_an_acquirer_event_on_its_session():
    # A9 7: a date on a closed day and an event on the next session cannot be ordered
    monday, sunday = sunday_before(W)
    pays = {"ACQ": [Action("ACQ", Kind.DIVIDEND, S[monday], "x", amount=1.0)]}
    def of(*notices):
        return world(flat(until=monday), {"ACQ": flat(50.0)}, [swap(S[E1 + 4], 2.0), *map(suspended, notices)], actions=pays)
    assert reasons(of(sunday)) == {Reason.SAME_DAY_ORDER}
    assert not reasons(of(S[monday])) and not reasons(of(sunday, S[monday]))


# ---------------------------------------------------------------- found by the fourth review

def test_a_part_of_a_swap_into_the_company_s_own_shares_at_the_mark(side):
    # nothing closes from the effective date on: the new shares are worth 0 and the paid 30 counts (A11 8, 14)
    at = E3 + 5
    own = swap(S[at], 1.0, S[at], "A", parts=(cash_part(30.0, S[at + 3]),))
    m = world(flat(until=at), {}, [own])
    assert returns(m, side) == near(0, 0, -0.7 * side[1])
    assert simulator.simulate(m, side[0]).parts == [{"security": "A", "part": "cash", "counted": [(S[at + 3], "cash", 30.0)]}]


@pytest.mark.parametrize("first", [MARK, MARK + 3])
def test_a_part_paid_before_the_mark_beside_a_first_close_that_is_not(first):
    # not counted before the close of F (A11 8), and so not settled by the mark (A10 4)
    m = waiting(first, parts=(cash_part(30.0, S[E2 + 1]),))
    assert reasons(m) == {Reason.MISSING_TERMS}


def test_an_open_case_on_the_company_whose_shares_are_a_part():
    m = with_parts(security(0.5), closes=[(E2 + 3, 40.0)])
    m = replace(m, part_company={("INEPREF", "P1"): "PREF"}, rows={**m.rows, "PREF": {}})
    assert opened(with_case(S[E2 + 3], m, "PREF")) and not opened(with_case(S[E2 + 4], m, "PREF"))


def test_a_record_that_takes_effect_on_the_mark_is_converted_there():
    m = world(flat(until=MARK), {}, [Cessation("A", "cash", "offer", effective=S[MARK], cash_per_share=100.0,
                                               cash_date=S[MARK], terms_dated=DOC)])
    assert opened(with_case(S[MARK], m)) and not opened(with_case(S[MARK + 1], m))


def test_two_listing_dates_for_an_acquirer_that_had_traded():
    a = swap(S[STOP], 1.0, listing_date=S[E3], listing_source="l")
    m = world(flat(until=STOP), {"ACQ": flat(100.0)}, [a, replace(a, source="o", listing_date=S[E3 + 1])])
    assert reasons(m) == {Reason.CONFLICTING_EVIDENCE}


def test_an_acquirer_event_on_the_share_date_after_a_notice_on_a_closed_day():
    monday, sunday = sunday_before(W)
    pays = {"ACQ": [Action("ACQ", Kind.DIVIDEND, S[monday + 3], "x", amount=1.0)]}
    m = world(flat(until=monday), {"ACQ": flat(50.0)}, [swap(S[E1 + 4], 2.0, S[monday + 3]), suspended(sunday)], actions=pays)
    assert not reasons(m)


def test_a_second_security_beside_shares_that_end_at_0():
    # A11 8 lets documented cash count then, and does not name a second security: a gap aborts
    after = date(2023, 4, 3)
    m = waiting(MARK + 3)
    late = replace(m.cessations["A"][0], listing_date=after)
    m = replace(m, rows={**m.rows, "NEW": {}})
    def of(*parts):
        c = replace(late, parts=parts)
        return replace(m, cessations={"A": [c]}, part_closes={("INEPREF", "P1"): {S[E3 + 2]: 40.0}})
    assert not reasons(of(cash_part(30.0, S[E3 + 2])))
    assert reasons(of(security(0.5))) == {Reason.MISSING_TERMS}


# ---------------------------------------------------------------- found by the fifth review

def test_each_official_dividend_needs_a_payment_of_its_own():
    day = E2 + 1
    def of(official, *amounts):
        m = with_parts(security(0.5, [dividend(x, day, day + 1) for x in amounts]), closes=[(E2 + 3, 40.0)])
        return reasons(replace(m, part_dividends={("INEPREF", "P1"): {S[day]: official}}))
    assert of([2.0, 2.0], 2.0, 4.0) == of([2.0, 2.0, None], 2.0, 2.5) == {Reason.MISSING_TERMS}
    assert not of([2.0, 4.0], 4.0, 2.0) and not of([None, 4.0], 4.0, 2.0) and not of([2.0], 2.0, 4.0)


def test_the_company_whose_shares_are_a_part_is_in_scope_up_to_the_first_close():
    m = with_parts(security(0.5), closes=[(E2 + 3, 40.0)])
    m = replace(m, part_company={("INEPREF", "P1"): "PREF"}, rows={**m.rows, "PREF": {}})
    assert ("PREF", DOC, S[E2 + 3]) in simulator.walk(simulator.Data(m), SIDES["benchmark"][0]).claims


def test_an_open_case_on_the_issuer_of_a_part():
    m = with_parts(security(0.5), closes=[(E2 + 3, 40.0)])
    m = replace(m, part_issuers={("INEPREF", "P1"): {"PREF"}}, rows={**m.rows, "PREF": {}})
    assert opened(with_case(S[E2 + 3], m, "PREF")) and not opened(with_case(S[E2 + 4], m, "PREF"))


def test_later_cash_paid_on_or_after_the_mark_beside_shares_that_end_at_0():
    m = waiting(MARK + 3)
    late = replace(m.cessations["A"][0], listing_date=date(2023, 4, 3))
    m = replace(m, rows={**m.rows, "NEW": {}})
    for on in (MARK, MARK + 1):
        c = replace(late, parts=(cash_part(30.0, S[on]),))
        assert reasons(replace(m, cessations={"A": [c]})) == {Reason.MISSING_TERMS}


def test_an_issuer_is_held_until_the_last_payment_of_its_parts():
    m = with_parts(security(0.5, [dividend(2.0, E2 + 2, E2 + 6)]), security(1.0, isin="INEQ"), closes=[(E2 + 3, 40.0)])
    m = replace(m, part_closes={**m.part_closes, ("INEQ", "P1"): {S[E2 + 1]: 5.0}}, rows={**m.rows, "PREF": {}},
                part_issuers={("INEPREF", "P1"): {"PREF"}, ("INEQ", "P1"): {"PREF"}})
    assert opened(with_case(S[E2 + 6], m, "PREF")) and not opened(with_case(S[E2 + 7], m, "PREF"))


def test_only_one_of_two_records_gives_the_listing_date_of_their_acquirer():
    def both(day):
        f = replace(swap(S[day], 1.0, S[day], "NEW"), security="F1")
        m = world(flat(until=STOP), {"NEW": flat(130.0, start=E3 + 2), "F5": flat(), "F6": flat()},
                  waiting(E3 + 2).cessations["A"])
        m = replace(m, members={d: v | {"F5", "F6"} for d, v in m.members.items()})
        rows = {**m.rows, "F1": {d: r for d, r in m.rows["F1"].items() if d < S[day]}}
        return simulator.placed(replace(m, rows=rows, cessations={**m.cessations, "F1": [f]}))

    assert reasons(both(E3 + 1)) == {Reason.CONFLICTING_EVIDENCE}
    assert Reason.CONFLICTING_EVIDENCE not in reasons(both(E3 + 4))
    assert Reason.CONFLICTING_EVIDENCE not in reasons(both(E3 + 2))  # not before it: an ordinary swap


@pytest.mark.parametrize("off, ok", [(0, True), (5, True), (6, False), (-2, False)])
def test_the_short_window_needs_a_valid_first_close(off, ok):
    # Z, never held, waits for NEW; A swaps into NEW later. NEW's first close must be on L or within 5 sessions
    at, lists = E2 + 4, E1 + 6
    z = replace(swap(S[E1 + 2], 1.0, S[E1 + 2], "NEW", listing_date=S[lists], listing_source="l"), security="Z")
    m = world(flat(until=at), {"NEW": flat(100.0, start=lists + off), "Z": flat(until=E1 + 2)}, [swap(S[at], 1.0, S[at], "NEW")])
    def of(*records):
        return simulator.placed(replace(m, cessations={**m.cessations, "Z": list(records)}))
    assert reasons(of(z)) == (set() if ok else {Reason.NO_ADV})
    # another record of Z that this close does not fit
    if ok:
        assert reasons(of(z, replace(z, source="o", listing_date=S[lists + 20]))) == {Reason.NO_ADV}
