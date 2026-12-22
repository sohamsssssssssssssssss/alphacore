"""
Wealth conservation, frozen names, the terminal mark, look-ahead and every simulator abort.

Six flat names at 100, rank month-ends 13, 14, 15, the benchmark portfolio (every eligible name) with no
costs unless a test says otherwise, so any change in equity comes from the rule under test.
"""
import random
from dataclasses import replace
from datetime import date

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.bhavcopy import Row
from experiments.pit.inputs import Cessation, Config, Market

from . import random_market
from .market_helpers import S, bars, market, month_ends

ENDS = month_ends(S)
E0, E1, E2 = (S.index(ENDS[i]) + 1 for i in (13, 14, 15))
T = S.index(ENDS[16]) + 1
NAMES = ["AAA", "BBB", "CCC", "DDD", "EEE", "ACQ"]
FREE = Config(min_eligible=4, top_divisor=1, spread_bps=0, k_impact=0, stt_rate=0)
COSTLY = Config(min_eligible=4, top_divisor=1)


def flat(i):
    return 100


def build(aaa=flat, actions=(), cessations=(), others=None, **kw):
    prices = {n: flat for n in NAMES}
    prices.update(AAA=aaa, **(others or {}))
    return market(prices, [13, 14, 15], n=T + 40, actions={"AAA": list(actions)},
                  cessations={"AAA": list(cessations)}, **kw)


def step(at, after, before=100):
    return lambda i: before if i < at else after


def absent(start, stop=10_000, price=flat):
    return lambda i: None if start <= i < stop else price(i)


def act(kind, i, **kw):
    return Action("AAA", kind, S[i], "c", **kw)


def note(i):
    return Cessation("AAA", "suspension", "c", effective=S[i])


def run(m, config=FREE, **kw):
    return simulator.simulate(m, config, **kw)


def flat_equity(result):
    assert result.returns == pytest.approx([0] * len(result.returns), abs=1e-12)


# ---------- wealth conservation across every event while held ----------

X = E0 + 7  # an ex-date between two executions

EVENTS = [
    ("split", [act(Kind.SPLIT, X, old_shares=1, new_shares=5)], step(X, 20)),
    ("consolidation", [act(Kind.SPLIT, X, old_shares=5, new_shares=1)], step(X, 500)),
    ("bonus", [act(Kind.BONUS, X, a=1, b=1)], step(X, 50)),
    ("dividend", [act(Kind.DIVIDEND, X, amount=4)], step(X, 96)),
    ("rights", [act(Kind.RIGHTS, X, a=1, b=4, issue_price=50)], step(X, 90)),   # (400 + 50) / 5
    ("demerger", [act(Kind.DEMERGER, X)], step(X, 70)),
    ("reduction", [act(Kind.REDUCTION, X, old_shares=4, new_shares=1)], step(X, 400)),
    ("no_effect", [act(Kind.NO_EFFECT, X)], flat),
    ("demerger_delayed", [act(Kind.DEMERGER, X)], absent(X, X + 3, step(X, 70))),
]


@pytest.mark.parametrize("name,actions,price", EVENTS, ids=[e[0] for e in EVENTS])
def test_event_while_held_conserves_wealth(name, actions, price):
    result = run(build(price, actions))
    flat_equity(result)
    assert result.rebalances[0].holdings["AAA"] > 0


HOLD_ONLY = [e for e in EVENTS[:8] if e[0] != "demerger"]  # a demerger needs an open within 5 sessions (below)


def test_demerger_without_an_open_within_five_sessions_aborts_the_data_layer():
    m = build(absent(X - 2, E1 + 5, step(X, 70)), [act(Kind.DEMERGER, X)], [note(X - 2)])
    assert [p.reason for p in simulator.security_events(m, "AAA").problems] == [Reason.NO_OPEN_WITHIN_5]


@pytest.mark.parametrize("name,actions,price", HOLD_ONLY, ids=[e[0] for e in HOLD_ONLY])
def test_event_while_frozen_conserves_wealth(name, actions, price):
    # no observation from before the ex-date until after the second execution, then it resumes
    result = run(build(absent(X - 2, E1 + 5, price), actions, [note(X - 2)]))
    flat_equity(result)
    assert "AAA" in result.rebalances[1].holdings and "AAA" not in result.rebalances[1].trades


# ---------- consideration, claims and the terminal mark ----------

def gone(record, **kw):
    start = E0 + 5
    return build(absent(start), cessations=[note(start), record], **kw)


def cash(effective, due, per_share=100):
    return Cessation("AAA", "cash", "c", effective=S[effective], cash_per_share=per_share, cash_date=S[due])


def swap(effective, due, ratio=1.0, acquirer="ACQ"):
    return Cessation("AAA", "swap", "c", effective=S[effective], ratio=ratio, acquirer=acquirer, share_date=S[due])


def test_cancellation_writes_the_position_to_zero():
    result = run(gone(Cessation("AAA", "cancelled", "c", effective=S[E0 + 9])))
    weight = 0.995 / 6
    assert result.returns[0] == pytest.approx(-weight)  # one sixth of 99.5% is lost
    assert "AAA" not in result.rebalances[1].holdings and result.rebalances[1].claims == 0


def test_cash_offer_is_a_claim_until_usable_and_counts_as_invested():
    result = run(gone(cash(E0 + 9, E1 + 5)))
    first, second, third = result.rebalances
    shares = first.holdings["AAA"]
    assert second.claims == pytest.approx(100 * shares) and "AAA" not in second.holdings
    assert third.claims == 0 and third.cash == pytest.approx(0.005 * third.equity)
    flat_equity(result)


def test_swap_turns_into_acquirer_shares_and_conserves_wealth():
    result = run(gone(swap(E0 + 9, E1 - 3, ratio=0.5, acquirer="ACQ"), others={"ACQ": lambda i: 200}))
    flat_equity(result)
    assert "AAA" not in result.rebalances[1].holdings


def test_acquirer_shares_delivered_before_the_mark_are_marked_at_the_mark():
    start = E2 - 5
    acq = lambda i: 200 if i < T else 300
    record = swap(E2 + 2, E2 + 4, ratio=0.5)
    result = run(build(absent(start), cessations=[note(start), record], others={"ACQ": acq}))
    last = result.rebalances[2]
    shares, own = last.holdings["AAA"], last.holdings["ACQ"]
    gain = (shares * 0.5 + own) * 300 - (shares * 100 + own * 200)
    assert result.returns[2] == pytest.approx(gain / last.equity)


def test_frozen_without_a_record_is_carried_then_zero_at_the_mark():
    start = E2 - 5  # freezes at the last execution only, documented
    result = run(build(absent(start), cessations=[note(start)]))
    assert "AAA" in result.rebalances[2].holdings
    assert result.returns[2] == pytest.approx(-result.rebalances[2].holdings["AAA"] * 100 / result.rebalances[2].equity)


def test_resumption_after_the_mark_values_the_frozen_name_at_its_first_close():
    start = E2 - 5
    later = lambda i: None if start <= i < T + 10 else (60 if i >= T + 10 else 100)
    result = run(build(later, cessations=[note(start)]))
    held = result.rebalances[2].holdings["AAA"]
    assert result.returns[2] == pytest.approx(-held * 40 / result.rebalances[2].equity)


def test_documented_consideration_beats_resumption_at_the_mark():
    start = E2 - 5
    later = lambda i: None if start <= i < T + 10 else 100
    result = run(build(later, cessations=[note(start), cash(T + 5, T + 6, per_share=130)]))
    held = result.rebalances[2].holdings["AAA"]
    assert result.returns[2] == pytest.approx(held * 30 / result.rebalances[2].equity)


def test_sensitivity_sells_at_the_last_close_with_normal_sell_costs():
    m = gone(Cessation("AAA", "cancelled", "c", effective=S[E0 + 9]))
    primary, sensitivity = run(m, COSTLY), run(m, COSTLY, last_close_exit=True)
    shares = sensitivity.rebalances[0].holdings["AAA"]
    assert sensitivity.rebalances[1].trades["AAA"] == pytest.approx(-shares * 100)
    assert sensitivity.rebalances[1].costs > primary.rebalances[1].costs
    assert sensitivity.returns[0] > primary.returns[0]


def test_sensitivity_has_no_exit_execution_for_a_name_first_frozen_at_the_mark():
    m = build(absent(E2 + 3), cessations=[note(E2 + 3)])
    run(m)  # the primary run follows the terminal rule
    aborts(Reason.UNSETTLED_RULE, m, detail="first freezes at the terminal mark", last_close_exit=True)


def test_an_unheld_target_without_an_open_is_dropped_and_listed():
    m = build(others={"NEW": flat})
    m.members[ENDS[13]] = m.members[ENDS[13]] - {"NEW"}
    r = m.rows["NEW"][S[E1]]
    m.rows["NEW"][S[E1]] = Row(r.symbol, r.series, 0.0, r.close, r.prevclose, r.qty, r.isin)
    second = run(m).rebalances[1]
    assert second.dropped == ("NEW",) and "NEW" not in second.holdings


def test_a_held_name_using_an_earlier_adv_window_is_listed():
    m = build()
    del m.rows["AAA"][S[E1 - 5]]
    result = run(m, COSTLY)
    assert [name for name, _ in result.rebalances[1].adv_fallbacks] == ["AAA"]
    assert result.rebalances[0].adv_fallbacks == ()


def test_appending_a_later_action_changes_no_earlier_trade():
    """A2 §12 future-action invariance."""
    plain = run(build(), COSTLY)
    later = run(build(step(E2 + 3, 50), [act(Kind.BONUS, E2 + 3, a=1, b=1)]), COSTLY)
    assert later.rebalances == plain.rebalances


# ---------- look-ahead ----------

def cut(m, k):
    """Delete every input dated after the k-th execution (the next session is kept as the mark)."""
    ranks = sorted(m.members)[:k + 1]
    execution = m.sessions.index(ranks[-1]) + 1
    end = execution + 1
    sessions = m.sessions[:end + 1]
    last = sessions[-1]
    return Market(sessions, {s: {d: r for d, r in rows.items() if d <= last} for s, rows in m.rows.items()},
                  {s: [a for a in v if a.ex_date <= m.sessions[execution]] for s, v in m.actions.items()},
                  {r: m.members[r] for r in ranks}, last,
                  {s: [c for c in v if c.effective <= m.sessions[execution]] for s, v in m.cessations.items()},
                  reviews=m.reviews)


def scramble(m, k, seed):
    """Change every price dated after the k-th execution and delete later actions."""
    rng = random.Random(seed)
    execution = m.sessions.index(sorted(m.members)[k]) + 1
    day = m.sessions[execution]

    def moved(rows):  # one factor per security: a level shift after `day`, consistent with PREVCLOSE
        f, first, out = rng.uniform(0.85, 1.15), True, {}
        for d, r in sorted(rows.items()):
            if d <= day:
                out[d] = r
                continue
            out[d] = Row(r.symbol, r.series, r.open * f, r.close * f, r.prevclose if first else r.prevclose * f,
                         r.qty * rng.uniform(0.5, 1.5), r.isin)
            first = False
        return out

    return replace(m, rows={s: moved(rows) for s, rows in m.rows.items()},
                   actions={s: [a for a in v if a.ex_date <= day] for s, v in m.actions.items()})


@pytest.mark.parametrize("change", ["delete", "scramble"])
def test_later_inputs_change_no_earlier_trade(change):
    """The one allowed exception is terminal valuation, which may use information up to 31 March 2023."""
    compared = 0
    for seed in range(60):
        m, _ = random_market.make(seed)
        config = Config(min_eligible=5, top_divisor=3)
        full = run(m, config)
        k = 1 + seed % 3
        day = m.sessions[m.sessions.index(sorted(m.members)[k]) + 1]
        other = cut(m, k) if change == "delete" else scramble(m, k, seed)
        try:
            got = run(other, config)
        except PitAbort:  # the deleted future can leave a later gate unmet; that stops a run, it changes no trade
            continue
        before = [r for r in full.rebalances if r.day <= day]
        assert [r for r in got.rebalances if r.day <= day] == before, seed
        compared += 1
    assert compared >= 40


def test_terminal_mark_is_the_allowed_exception():
    start = E2 - 5
    a, b = (run(build(lambda i, p=p: None if start <= i < T + 10 else (p if i >= T + 10 else 100),
                      cessations=[note(start)])) for p in (60, 90))
    assert a.rebalances == b.rebalances and a.terminal_equity < b.terminal_equity


# ---------- aborts ----------

def aborts(reason, m, config=FREE, detail="", **kw):
    with pytest.raises(PitAbort) as e:
        run(m, config, **kw)
    assert reason in {p.reason for p in e.value.problems}, e.value.problems
    assert any(detail in p.detail for p in e.value.problems), e.value.problems


def test_gates():
    aborts(Reason.NEVER_STARTS, build(), replace(FREE, min_eligible=7))
    falls = build(absent(E0 + 5, E0 + 8), others={"BBB": absent(E0 + 5, E0 + 8), "CCC": absent(E0 + 5, E0 + 8)})
    aborts(Reason.TOO_FEW_ELIGIBLE, falls)


def test_frozen_value_above_the_allocatable_amount_is_unsettled():
    # all six holdings rise and freeze, so they are worth more than 99.5% of equity; NEW is the only target
    up = lambda i: None if i >= E1 - 2 else (110 if i >= E0 + 3 else 100)
    prices = {**{n: up for n in NAMES}, "NEW": flat}
    m = market(prices, [13, 14, 15], n=T + 40,
               cessations={n: [Cessation(n, "suspension", "c", effective=S[E1 - 2])] for n in NAMES})
    m.members[ENDS[13]] = m.members[ENDS[13]] - {"NEW"}
    aborts(Reason.UNSETTLED_RULE, m, replace(FREE, min_eligible=1), detail="frozen value")


def test_invested_gate_below_99_percent(monkeypatch):
    monkeypatch.setattr(simulator, "GATE_INVESTED", (0.999, 1.0))
    aborts(Reason.INVESTED_GATE, build(), detail="invested fraction")


def test_two_execution_carry_without_a_source():
    aborts(Reason.CARRY_UNDOCUMENTED, build(absent(E1 - 3, E2 + 3)), detail="two executions")


def test_name_month_without_an_observation():
    aborts(Reason.CARRY_UNDOCUMENTED, build(absent(E0 + 1, E2 + 1)), detail="name-month")


def test_conflicting_and_insufficient_evidence():
    cancelled = Cessation("AAA", "cancelled", "c", effective=S[E0 + 9])
    aborts(Reason.CONFLICTING_EVIDENCE, build(absent(E0 + 5, E1 + 5), cessations=[note(E0 + 5), cancelled]),
           detail="trades after")
    two = [note(E0 + 5), cash(E0 + 9, E1), cash(E0 + 9, E1, per_share=90)]
    aborts(Reason.CONFLICTING_EVIDENCE, build(absent(E0 + 5), cessations=two), detail="two different")
    short = replace(cash(E0 + 9, E1), cash_date=None)
    aborts(Reason.MISSING_TERMS, gone(short), detail="insufficient")


def test_acquirer_without_an_adv_window_cannot_be_sold():
    record = swap(E0 + 9, E1 - 3, acquirer="NEW")
    m = gone(record)
    m.rows["NEW"] = bars("NEW", lambda i: 100 if i >= E0 else None, days=S[:T + 40])
    aborts(Reason.NO_ADV, m)


def test_missing_action_review_applies_to_held_names():
    crash = build(step(X, 50))  # a 50% fall with no action
    events = simulator.security_events(crash, "AAA", held=lambda day: True)
    assert [p.reason for p in events.problems] == [Reason.MISSING_ACTION_UNCHECKED]


@pytest.mark.parametrize("detail,build_it", [
    ("on the execution day", lambda: gone(swap(E1, E1 + 3))),
    ("no valid close", lambda: gone(swap(E0 + 9, E1 - 3), others={"ACQ": absent(E0 + 9, E0 + 10)})),
    ("corporate action between", lambda: replace(gone(swap(E0 + 9, E1 - 3)), actions={
        "ACQ": [Action("ACQ", Kind.BONUS, S[E0 + 12], "c", a=1, b=1)]})),
    ("capital reduction with cash", lambda: gone(Cessation("AAA", "reduction", "c", effective=S[E0 + 9], ratio=0.5,
                                                           cash_per_share=10, cash_date=S[E1]))),
    ("dated between", lambda: build(absent(E0 + 3, E2), cessations=[note(E1 + 2)])),
    ("is that a carry", lambda: _no_open(E1, E2)),
    ("include it", lambda: build(absent(E1, E2))),
    ("mark a scheduled execution", lambda: build(lambda i: None if i in (E2, T) else 100)),
])
def test_unsettled_cases_abort(detail, build_it):
    aborts(Reason.UNSETTLED_RULE, build_it(), detail=detail)


def _no_open(*days):
    m = build()
    for i in days:
        r = m.rows["AAA"][S[i]]
        m.rows["AAA"][S[i]] = Row(r.symbol, r.series, 0.0, r.close, r.prevclose, r.qty, r.isin)
    return m


def test_case_resolved_but_paid_after_the_data_end_is_unsettled():
    start = E2 - 5
    record = replace(cash(T + 5, T + 6), cash_date=date(2030, 1, 1))
    aborts(Reason.UNSETTLED_RULE, build(absent(start), cessations=[note(start), record]), detail="proceeds after")


def test_no_target_tradeable_is_unsettled():
    m = build()
    for s in NAMES:
        r = m.rows[s][S[E1]]
        m.rows[s][S[E1]] = Row(r.symbol, r.series, 0.0, r.close, r.prevclose, r.qty, r.isin)
    aborts(Reason.UNSETTLED_RULE, m, detail="no target can be traded")


def test_a_swap_acquirer_is_held_for_every_phase_one_check():
    start = E0 + 5
    m = gone(swap(E0 + 9, E1 - 3, acquirer="NEW"))
    m.rows["NEW"] = bars("NEW", flat, days=S[:T + 40])  # never on a list: held only through the swap
    assert simulator.walk(simulator.Data(m), FREE).held["NEW"]
    short = gone(swap(E0 + 9, E1 - 3, acquirer="NEW"))
    short.rows["NEW"] = bars("NEW", lambda i: 100 if i >= E0 else None, days=S[:T + 40])
    assert Reason.NO_ADV in {p.reason for p in simulator.walk(simulator.Data(short), FREE).problems}


# ---------- ledger capital reductions (A2 §1) ----------

def reduction(ratio, i=E0 + 9, **kw):
    return Cessation("AAA", "reduction", "c", effective=S[i], ratio=ratio, **kw)


def test_a_ledger_reduction_to_zero_shares_writes_the_position_off():
    result = run(gone(reduction(0.0)))
    assert result.returns[0] == pytest.approx(-0.995 / 6)
    assert "AAA" not in result.rebalances[1].holdings


@pytest.mark.parametrize("also_an_action", [False, True])
def test_a_ledger_reduction_changes_the_share_count_exactly_once(also_an_action):
    actions = [act(Kind.REDUCTION, X, old_shares=4, new_shares=1)] if also_an_action else []
    result = run(build(absent(X - 2, E1 + 5, step(X, 400)), actions, [note(X - 2), reduction(0.25, X)]))
    flat_equity(result)


def test_a_reduction_whose_ledger_and_action_ratios_differ_is_conflicting():
    m = build(absent(X - 2, E1 + 5, step(X, 400)), [act(Kind.REDUCTION, X, old_shares=4, new_shares=1)],
              [note(X - 2), reduction(0.5, X)])
    found = simulator.security_events(m, "AAA").problems
    assert [p.reason for p in found] == [Reason.CONFLICTING_EVIDENCE]


# ---------- case ledger (A2 §1: every case) ----------

def cases(m):
    return {c["security"]: c for c in simulator.walk(simulator.Data(m), FREE).cases}


def test_a_name_paid_out_before_its_first_frozen_execution_is_in_the_case_ledger():
    got = cases(gone(cash(E0 + 9, E0 + 12)))
    assert got["AAA"]["first_frozen"] == S[E1].isoformat() and len(got["AAA"]["records"]) == 2


def test_a_name_first_frozen_at_the_terminal_mark_is_in_the_case_ledger():
    got = cases(build(absent(E2 + 3), cessations=[note(E2 + 3)]))
    assert got["AAA"]["first_frozen"] == S[T].isoformat()
