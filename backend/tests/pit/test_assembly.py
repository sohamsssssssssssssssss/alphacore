"""Wiring of the pieces: events per security, scope inputs, symbol lookup."""
from datetime import date

import pytest

from experiments.pit import actions as ac
from experiments.pit import identity as idn
from experiments.pit import sessions as se
from experiments.pit import views as vw
from experiments.pit.aborts import PitAbort, Problem, Reason, Scope, gate
from experiments.pit.actions import Action, Kind

from .helpers import row, weekdays

S = weekdays(date(2015, 3, 2), 12)


def bars(*prices, prevclose=None):
    """One row per session: (open=close=price), PREVCLOSE = the prior raw price unless overridden."""
    out, last = {}, prices[0]
    for i, p in enumerate(prices):
        if p is not None:
            out[S[i]] = row(open=p, close=p, prevclose=(prevclose or {}).get(i, last))
            last = p
    return out


def act(kind, i, **kw):
    kw.setdefault("source", "circular")
    return Action(symbol="AAA", kind=kind, ex_date=S[i], **kw)


def reasons(result):
    return [(p.reason, p.symbol, p.on) for p in result.problems]


def test_problem_without_a_security_always_aborts():
    with pytest.raises(PitAbort):
        gate([Problem(Reason.UNMATCHED_FACTOR, "x")], Scope([]))


def test_events_use_adjusted_prior_close_and_keep_wealth():
    # split 1:5 ex S[2] (500 -> 100), then a dividend of 4 on a 100 share ex S[4] (-> 96).
    rows = bars(500, 500, 100, 100, 96)
    got = ac.security_events("AAA", rows, S[:5], [act(Kind.SPLIT, 2, old_shares=1, new_shares=5),
                                                  act(Kind.DIVIDEND, 4, amount=4)])
    assert got.problems == []
    assert [(e.effective, e.f, e.g) for e in got.events] == [(S[2], 0.2, 0.2), (S[4], pytest.approx(0.96), 1.0)]
    assert vw.holding_after(10, got.events, S[1], S[4]) * 96 == pytest.approx(10 * 500)


def test_difference_with_no_matching_action_aborts():
    got = ac.security_events("AAA", bars(100, 100, 100, prevclose={2: 101}), S[:3], [])
    assert reasons(got) == [(Reason.UNMATCHED_FACTOR, "AAA", S[2])]


def test_factor_and_record_problems_carry_security_and_date():
    two = [act(Kind.DIVIDEND, 1, amount=1), act(Kind.DIVIDEND, 1, amount=2, component="special")]
    assert reasons(ac.security_events("AAA", bars(100, 97), S[:2], two)) == [(Reason.AMBIGUOUS_RULE, "AAA", S[1])]
    conflict = [act(Kind.DIVIDEND, 1, amount=1), act(Kind.DIVIDEND, 1, amount=2)]
    assert reasons(ac.security_events("AAA", bars(100, 99), S[:2], conflict)) == [
        (Reason.UNRESOLVED_RECORDS, "AAA", S[1])]


def test_delayed_demerger_takes_effect_on_the_open_and_is_reported():
    rows = bars(500, None, None, 350, prevclose={3: 500})
    got = ac.security_events("AAA", rows, S[:4], [act(Kind.DEMERGER, 1, spos_circular=False)],
                             held=lambda day: True)
    assert got.problems == [] and got.flagged == []
    assert [(e.effective, e.f, e.g) for e in got.events] == [(S[3], 0.7, 1.0)]
    assert got.demergers == [{"symbol": "AAA", "ex_date": S[1], "p": 500, "open": 350, "f": 0.7,
                              "open_date": S[3], "delay_sessions": 2, "spos_circular": False}]
    assert vw.holding_after(70, got.events, S[0], S[2]) == 70  # unchanged until the open exists


def test_ex_date_off_the_calendar_is_left_ambiguous():
    saturday = Action(symbol="AAA", kind=Kind.BONUS, ex_date=date(2015, 3, 7), source="c", a=1, b=1)
    assert reasons(ac.security_events("AAA", bars(*[100] * 8), S[:8], [saturday])) == [
        (Reason.AMBIGUOUS_RULE, "AAA", date(2015, 3, 7))]


def test_weekend_file_between_is_passed_to_the_cross_check():
    sessions = [date(2015, 3, 6), date(2015, 3, 9)]
    rows = {sessions[0]: row(), sessions[1]: row(prevclose=104)}
    assert se.weekend_file_between({date(2015, 3, 8)}, *sessions)
    got = ac.security_events("AAA", rows, sessions, [], file_days={date(2015, 3, 8)})
    assert reasons(got) == [(Reason.AMBIGUOUS_RULE, "AAA", sessions[1])]


def test_held_price_gap_needs_a_review():
    rows = bars(100, 55)
    got = ac.security_events("AAA", rows, S[:2], [], held=lambda day: True)
    assert reasons(got) == [(Reason.MISSING_ACTION_UNCHECKED, "AAA", S[1])]
    ok = ac.security_events("AAA", rows, S[:2], [], held=lambda day: True, reviews={S[1]: "no_missing_action"})
    assert ok.problems == [] and ok.flagged == [S[1]]


@pytest.mark.parametrize("kind,kw", [(Kind.SPLIT, {"old_shares": 1, "new_shares": 5}), (Kind.BONUS, {"a": 1, "b": 2}),
                                     (Kind.DIVIDEND, {"amount": 4}), (Kind.RIGHTS, {"a": 3, "b": 5, "issue_price": 60}),
                                     (Kind.DEMERGER, {})])
def test_later_action_leaves_earlier_events_identical(kind, kw):
    prices = [100 + i for i in range(10)]
    base = [act(Kind.DIVIDEND, 2, amount=1)]
    before = ac.security_events("AAA", bars(*prices), S[:10], base)
    later = bars(*prices)
    if kind in (Kind.SPLIT, Kind.BONUS, Kind.DEMERGER):  # the ex-date open must move the right way
        later = bars(*prices[:8], 20 if kind is Kind.SPLIT else 70, *prices[9:], prevclose={9: 20 if kind is Kind.SPLIT else 70})
    after = ac.security_events("AAA", later, S[:10], base + [act(kind, 8, **kw)])
    assert before.problems == [] and after.problems == []
    assert [e for e in after.events if e.effective < S[8]] == before.events
    for view in (lambda ev: vw.total_return(bars(*prices), ev, S[7]),
                 lambda ev: vw.holding_after(10, ev, S[0], S[7])):
        assert view(after.events) == view(before.events)


def test_dividend_with_capital_reduction_in_documented_order():
    # dividend 4 on 100 first (0.96), then 4 -> 1 shares (f=4): total 3.84.
    got = ac.combine([act(Kind.DIVIDEND, 1, amount=4, order=1),
                      act(Kind.REDUCTION, 1, old_shares=4, new_shares=1, order=2)], 100)
    assert got == (pytest.approx(3.84), pytest.approx(4.0))


def test_raw_series_links_symbol_changes_without_isin():
    ch = [idn.SymbolChange("OLD", "NEW", S[1])]
    days = {S[0]: [row("OLD", isin="I1")], S[1]: [row("NEW", "BZ", isin="I2"), row("NEW", "BE", isin="I2", close=7)]}
    got = vw.raw_series(days, ch)
    assert list(got) == ["NEW"] and got["NEW"][S[1]].close == 7 and set(got["NEW"]) == {S[0], S[1]}


def test_action_symbol_lookup_dated_or_later_and_ambiguous():
    ch = [idn.SymbolChange("JCHAC", "BOSCH-HCIL", date(2022, 9, 1))]
    obs = [(S[0], "JCHAC", "I1")]
    chains = idn.build_chains(obs, ch, [])
    for name in ("JCHAC", "BOSCH-HCIL"):  # exports use later symbols for earlier events
        assert idn.security_for(name, S[3], obs, chains, ch) == "I1"
    assert idn.security_for("NOPE", S[3], obs, chains, ch) is None
    two = [(S[0], "A", "I1"), (S[0], "A", "I2")]
    assert idn.security_for("A", S[3], two, idn.build_chains(two, [], []), []) is None


def test_prior_close_carries_intervening_factor_and_reports_its_age():
    # last trade at 500, 1:5 split while not trading, then a dividend of 4 on the adjusted 100.
    rows = bars(500, None, None, 96, prevclose={3: 500})
    got = ac.security_events("AAA", rows, S[:4], [act(Kind.SPLIT, 1, old_shares=1, new_shares=5),
                                                  act(Kind.DIVIDEND, 3, amount=4)])
    assert [e.f for e in got.events] == [0.2, pytest.approx(0.96)]
    assert got.priors == [{"symbol": "AAA", "ex_date": S[1], "p": 500, "age_sessions": 1},
                          {"symbol": "AAA", "ex_date": S[3], "p": pytest.approx(100), "age_sessions": 3}]
    # PREVCLOSE is the unadjusted 500 while P is 100: A2 gives both readings of P, so this is not decided
    assert reasons(got) == [(Reason.AMBIGUOUS_RULE, "AAA", S[3])]


def test_scope_matches_across_a_symbol_change():
    ch = [idn.SymbolChange("OLD", "NEW", S[5])]
    scope = Scope(ch)
    scope.add(["NEW"], S[0], S[9])  # the key raw_series produces
    for name, day in (("OLD", S[1]), ("NEW", S[1]), ("OLD", None)):
        with pytest.raises(PitAbort):
            gate([Problem(Reason.DUPLICATE_ROW, "x", name, day)], scope)


def test_delayed_demerger_prevclose_may_match_the_documented_factor():
    rows = bars(500, None, 350, prevclose={2: 350})
    got = ac.security_events("AAA", rows, S[:3], [act(Kind.DEMERGER, 1)])
    assert got.problems == [] and [e.f for e in got.events] == [0.7]


@pytest.mark.parametrize("i", [2, 3])
def test_another_action_before_the_delayed_open_is_left_ambiguous(i):
    rows = bars(500, None, None, 70, prevclose={3: 500})
    got = ac.security_events("AAA", rows, S[:4], [act(Kind.DEMERGER, 1),
                                                  act(Kind.SPLIT, i, old_shares=1, new_shares=5)])
    assert (Reason.AMBIGUOUS_RULE, "AAA", S[i]) in reasons(got)
    assert [e.f for e in got.events if e.f == 0.2] == []  # not applied a second time


def test_documented_isin_seen_only_in_bz_is_in_the_chain():
    link = idn.IsinLink("I1", "I2", S[1], "split", "circular")
    chains = idn.build_chains([(S[0], "AAA", "I1")], [], [link])
    assert chains.security_of == {"I1": "I1", "I2": "I1"}
