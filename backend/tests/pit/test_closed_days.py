"""
Amendment 9 §7 and §8: a date on a closed day takes effect on the next session, and a name bought on the effective
date of its capital reduction with cash already holds the new shares.

`closed(m, i)` removes the session S[i], so S[i] is a closed day and S[i + 1] the first session after it.
"""
from functools import partial
from dataclasses import replace

import pytest

from experiments.pit import cases, report, simulator
from experiments.pit.aborts import PitAbort, Reason, Scope
from experiments.pit.actions import Action, Kind
from experiments.pit.inputs import Cessation, Config
from tests.pit.market_helpers import S, market
from tests.pit.test_amendment_4 import cash_reduction
from tests.pit.test_claim_factors import swap_into
from tests.pit.test_holding_rules import E0, E1, E2, FREE, T, absent, build, note, step

# undated terms with later share events need a confirmation (A9 §9); these are on the effective-date basis
Cessation = partial(Cessation, basis_confirmed="synthetic terms")


def closed(m, i):
    day = S[i]
    return replace(m, sessions=[d for d in m.sessions if d != day],
                   rows={s: {d: r for d, r in v.items() if d != day} for s, v in m.rows.items()},
                   terminal=S[i + 1] if m.terminal == day else m.terminal)


def outcome(m, config=FREE):
    try:
        return [round(r, 9) + 0.0 for r in simulator.simulate(m, config).returns]
    except PitAbort as e:
        return sorted({(p.reason.value, p.symbol) for p in e.problems})


def both(build_at, i, config=FREE):
    """The outcome with the date on the closed day S[i], which must be that of the same date on S[i + 1]."""
    on_closed, on_session = (outcome(closed(build_at(S[d]), i), config) for d in (i, i + 1))
    assert on_closed == on_session
    return on_closed


def test_a_scheme_row_on_a_closed_day_is_not_applied_again_to_shares_bought_after_it():
    flat = {n: (lambda i: 100.0) for n in "BCDE"}
    probe = market({"A": lambda i: 100.0, **flat}, [12, 13, 14, 15])
    x = S.index(simulator.schedule(simulator.Data(probe))[0][1])

    def at(day):
        return market({"A": lambda i: 100.0 if i < x + 1 else 50.0, **flat}, [12, 13, 14, 15],
                      actions={"A": [Action("A", Kind.DEMERGER, day, "row", if_trading=True)]})

    assert both(at, x, Config(min_eligible=4, top_divisor=1))[0] == pytest.approx(0, abs=1e-6)


def reduction_on(day, **kw):
    terms = {"cash_date": S[E2 + 3], "share_date": S[E2 + 4], **kw}
    return replace(cash_reduction(**terms), effective=day)


def test_a_resumed_reduction_dated_before_an_execution_is_not_skipped():
    at = lambda day: build(absent(E0 + 2, E0 + 11, step(E0 + 2, 180)), cessations=[note(E0 + 2), reduction_on(day, share_date=S[E0 + 5])])
    assert ("CONFLICTING_EVIDENCE", "AAA") in both(at, E0)


def test_a_source_dated_on_a_closed_day_before_the_next_execution_does_not_cover_the_name_month():
    at = lambda day: build(absent(E2), cessations=[Cessation("AAA", "suspension", "c", effective=day)])
    assert ("CARRY_UNDOCUMENTED", "AAA") in both(at, T)


@pytest.mark.parametrize("split_closed", [False, True])
def test_another_action_on_the_same_session_as_a_reduction_is_not_silently_lost(split_closed):
    i = E0 + 7

    def run(reduction_day, split_day):
        m = build(absent(i + 2, E2 + 5), cessations=[note(i + 2), reduction_on(S[reduction_day])],
                  actions=[Action("AAA", Kind.SPLIT, S[split_day], "c", old_shares=1, new_shares=2)])
        return outcome(closed(m, i))

    got = run(i + 1, i) if split_closed else run(i, i + 1)
    assert got == run(i + 1, i + 1)
    assert ("CONFLICTING_EVIDENCE", "AAA") in got


def test_a_factor_dated_on_a_closed_share_date_must_be_confirmed_at_delivery():
    j = E1 + 5

    def at(day):
        m = swap_into(E1 - 3, share=j, dark=(j + 2, j + 7), scheme=j, price=lambda i: 100)
        m.scheme_dates["ACQ"] = {day}
        swap = m.cessations["AAA"][1]
        m.cessations["AAA"][1] = replace(swap, share_date=day)
        return m

    for d in (j, j + 1):
        assert ("EFFECTIVE_ON_EXECUTION", "ACQ") in outcome(closed(at(S[d]), j))


@pytest.mark.parametrize("i", [E0, E2], ids=["next-execution", "terminal-mark"])
def test_a_name_bought_on_the_effective_date_of_its_cash_reduction_is_not_converted(i):
    def at(day):
        m = build(absent(i + 2), cessations=[note(i + 2), reduction_on(day)])
        m.members.update({r: v - {"AAA"} for r, v in m.members.items() if r < S[i - 1]})  # first bought at S[i + 1]
        return m

    assert ("EFFECTIVE_ON_EXECUTION", "AAA") in both(at, i)
    m = closed(at(S[i]), i)
    data = simulator.Data(m)
    assert Reason.EFFECTIVE_ON_EXECUTION in {p.reason for p in simulator.walk(data, FREE).problems}  # phase 1 lists it
    # the book refuses on its own
    with pytest.raises(PitAbort) as e:
        book = simulator._Book(data, FREE.budget)
        for rank, day in simulator.schedule(data):
            book.advance(day, consider=True)
            book.trade(rank, day, sorted(data.eligible(rank)[1]), simulator.CostModel(
                k_impact=0, brokerage_per_trade=0.0, stt_rate=0), FREE, False)
        book.terminal_value(m.terminal, consider=True)
    assert [p.reason for p in e.value.problems] == [Reason.EFFECTIVE_ON_EXECUTION]


# ---------- a claim and an action that take effect on one session ----------

def swapped(effective, share_date, action=None, who="ACQ", price_at=E0 + 8):
    m = build(absent(E0 + 7), cessations=[note(E0 + 7), Cessation("AAA", "swap", "c", effective=effective, ratio=1.0,
                                                                  acquirer="ACQ", share_date=share_date)],
              others={"ACQ": step(price_at, 50)})
    if action:
        m.actions[who] = [action]
    return m


def split(day, who="ACQ"):
    return Action(who, Kind.SPLIT, day, "c", old_shares=1, new_shares=2)


def after_mark(effective, ex_date):
    return build(absent(T - 3), cessations=[note(T - 3), Cessation("AAA", "cash", "c", effective=effective,
                                                                   cash_per_share=100, cash_date=S[T + 20])],
                 actions=[Action("AAA", Kind.SPLIT, ex_date, "c", old_shares=1, new_shares=2)])


n = E0 + 7  # closed, with the session n + 1 after it
j = E1 - 4
UNORDERED = {
    "ledger-reduction": (lambda: closed(acquirer_event("ledger-reduction", S[n]), n), "ACQ"),
    "effective-and-acquirer-split": (lambda: closed(swapped(S[n], S[E1 - 3], split(S[n])), n), "ACQ"),
    "action-before-record": (lambda: closed(closed(swapped(S[n + 1], S[E1 - 3], split(S[n]), price_at=n + 2), n + 1), n),
                             "ACQ"),
    "record-closed-action-on-the-session": (lambda: closed(swapped(S[n], S[E1 - 3], split(S[n + 1])), n), "ACQ"),
    "share-date-and-acquirer-demerger": (lambda: closed(swapped(S[E0 + 9], S[j], Action("ACQ", Kind.DEMERGER, S[j], "c"),
                                                                price_at=j + 1), j), "ACQ"),
    "after-the-mark": (lambda: closed(after_mark(S[T + 4], S[T + 4]), T + 4), "AAA"),
}


@pytest.mark.parametrize("name", UNORDERED)
def test_a_claim_and_an_action_on_one_session_with_a_closed_date_are_not_ordered(name):
    make, who = UNORDERED[name]
    m = make()
    assert (Reason.SAME_DAY_ORDER, who) in {(p.reason, p.symbol) for p in
                                            simulator.walk(simulator.Data(m), FREE).problems}
    data = simulator.Data(m)  # the book refuses on its own
    with pytest.raises(PitAbort) as e:
        book = simulator._Book(data, FREE.budget)
        for rank, day in simulator.schedule(data):
            book.advance(day, consider=True)
            book.trade(rank, day, sorted(data.eligible(rank)[1]), simulator.CostModel(
                k_impact=0, brokerage_per_trade=0.0, stt_rate=0), FREE, False)
        book.terminal_value(m.terminal, consider=True)
    assert [(p.reason, p.symbol) for p in e.value.problems] == [(Reason.SAME_DAY_ORDER, who)]


def test_an_acquirer_action_a_session_after_a_closed_effective_date_is_ordered():
    m = closed(swapped(S[n], S[E1 - 3], split(S[n + 2])), n)
    assert simulator.walk(simulator.Data(m), FREE).problems == []


# ---------- an ordinary session: the ratio may be before or after the event ----------

def acquirer_event(name, day):
    """The swap effective S[n], with one acquirer event of this kind dated `day`."""
    m = swapped(S[n], S[E1 - 3])
    if name == "scheme-row":
        m.scheme_dates["ACQ"] = {day}
    elif name == "ledger-reduction":
        m.cessations["ACQ"] = [Cessation("ACQ", "reduction", "c", effective=day, ratio=0.5)]
    else:
        m.actions["ACQ"] = [{
            "split": Action("ACQ", Kind.SPLIT, day, "c", old_shares=1, new_shares=2),
            "consolidation": Action("ACQ", Kind.SPLIT, day, "c", old_shares=2, new_shares=1),
            "bonus": Action("ACQ", Kind.BONUS, day, "c", a=1, b=1),
            "rights": Action("ACQ", Kind.RIGHTS, day, "c", a=1, b=4, issue_price=50),
            "demerger": Action("ACQ", Kind.DEMERGER, day, "c"),
            "reduction": Action("ACQ", Kind.REDUCTION, day, "c", old_shares=4, new_shares=1),
            "dividend": Action("ACQ", Kind.DIVIDEND, day, "c", amount=4),
        }[name]]
    return m


def unordered_listed(m):
    return [p.symbol for p in simulator.walk(simulator.Data(m), FREE).problems if p.reason is Reason.SAME_DAY_ORDER]


SHARE_EVENTS = ["split", "consolidation", "bonus", "rights", "demerger", "reduction", "ledger-reduction", "scheme-row"]


@pytest.mark.parametrize("name", SHARE_EVENTS)
def test_a_share_count_event_on_the_effective_session_aborts(name):
    m = acquirer_event(name, S[n])
    assert unordered_listed(m) == ["ACQ"]
    assert ("SAME_DAY_ORDER", "ACQ") in outcome(m)


@pytest.mark.parametrize("day", [n - 1, n + 1], ids=["session-before", "session-after"])
@pytest.mark.parametrize("name", SHARE_EVENTS)
def test_a_share_count_event_a_session_away_is_ordered(name, day):
    assert unordered_listed(acquirer_event(name, S[day])) == []


def test_a_dividend_on_the_effective_session_is_as_it_was():
    m = acquirer_event("dividend", S[n])
    assert unordered_listed(m) == []
    assert outcome(m) == pytest.approx([-0.162378472, 0.0, 0.0])  # the value before this rule


@pytest.mark.parametrize("record", ["swap", "cash"])
def test_the_replaced_companys_own_split_on_the_effective_session_aborts(record):
    m = swapped(S[n], S[E1 - 3], split(S[n], "AAA"), who="AAA")
    if record == "cash":
        m.cessations["AAA"][1] = Cessation("AAA", "cash", "c", effective=S[n], cash_per_share=100, cash_date=S[E1 - 3])
    assert unordered_listed(m) == ["AAA"]


def test_its_own_scheme_row_beside_the_record_is_the_records():
    m = swapped(S[n], S[E1 - 3])
    m.scheme_dates["AAA"] = {S[n]}
    assert unordered_listed(m) == []


def unordered(m):
    record = next(c for c in m.cessations["AAA"] if c.kind != "suspension")
    if record.kind == "reduction":
        record = replace(record, kind="swap", acquirer="AAA")
    return simulator.Data(m).unordered(record, "AAA")


def test_a_scheme_row_of_the_acquirer_counts_as_an_action():
    m = closed(swapped(S[n], S[E1 - 3]), n)
    m.scheme_dates["ACQ"] = {S[n]}
    assert unordered(m).symbol == "ACQ"


@pytest.mark.parametrize("make", [
    lambda: closed(swapped(S[n], S[E1 - 3], Action("ACQ", Kind.NO_EFFECT, S[n], "c")), n),
    lambda: closed(swapped(S[n], S[E1 - 3], split(S[n + 2], "AAA"), who="AAA"), n),  # its own, a session later
    lambda: closed(build(absent(n + 1), cessations=[note(n + 1), reduction_on(S[n], share_date=S[n])]), n),
], ids=["no-effect-row", "own-action-a-session-later", "a-reduction-is-not-another-action-to-itself"])
def test_what_needs_no_order_is_not_stopped(make):
    assert unordered(make()) is None


# ---------- places that already agree ----------

OUT = E0 + 7  # a closed day in the middle of a name-month


def gone(record):
    return build(absent(OUT), cessations=[note(OUT), record])


AGREE = {
    "cash": lambda day: gone(Cessation("AAA", "cash", "c", effective=day, cash_per_share=90, cash_date=S[E1 + 5])),
    "cash-date": lambda day: gone(Cessation("AAA", "cash", "c", effective=S[E0 + 3], cash_per_share=90, cash_date=day)),
    "cancelled": lambda day: gone(Cessation("AAA", "cancelled", "c", effective=day)),
    "swap": lambda day: gone(Cessation("AAA", "swap", "c", effective=day, ratio=1.0, acquirer="ACQ",
                                       share_date=S[E1 - 3])),
    "share-date": lambda day: gone(Cessation("AAA", "swap", "c", effective=S[E0 + 3], ratio=1.0, acquirer="ACQ",
                                             share_date=day)),
    "suspension": lambda day: build(absent(OUT, E1 + 5), cessations=[Cessation("AAA", "suspension", "c",
                                                                               effective=day)]),
    "split": lambda day: build(step(OUT + 1, 50), actions=[Action("AAA", Kind.SPLIT, day, "c", old_shares=1,
                                                                  new_shares=2)]),
    "typed-and-ledger-reduction": lambda day: build(
        step(OUT + 1, 180), cessations=[reduction_on(day)],
        actions=[Action("AAA", Kind.REDUCTION, S[OUT + 1], "c", old_shares=2, new_shares=1, with_cash=True)]),
}


@pytest.mark.parametrize("name", AGREE)
def test_a_closed_day_date_gives_the_outcome_of_the_next_session(name):
    both(AGREE[name], OUT)


def test_a_problem_dated_on_a_closed_day_is_in_scope_from_the_next_session():
    m = closed(build(), OUT)
    scope = Scope([], m.sessions)
    scope.add({"AAA"}, S[OUT + 1], S[OUT + 9])
    assert scope("AAA", S[OUT])
    assert not scope("AAA", S[OUT - 1])
    scope = Scope([], m.sessions)
    scope.add({"AAA"}, S[OUT - 5], S[OUT])  # a span that ends on the closed day still holds it
    assert scope("AAA", S[OUT])


def test_another_listed_event_of_the_acquirer_is_reported_even_if_confirmed_after_the_share_date():
    j = E1 - 4
    m = swap_into(E1 - 10, share=j, dark=(j + 1, j + 3), price=step(j, 50))
    m.cessations.pop("ACQ")
    m.actions["ACQ"] = [Action("ACQ", Kind.DEMERGER, S[j], "row", if_trading=True)]
    walk = simulator.walk(simulator.Data(m), FREE)
    assert walk.problems == []
    assert [(x["security"], x["date"]) for x in walk.uncredited] == [("ACQ", S[j].isoformat())]


def test_a_wholly_negative_interval_states_the_stronger_evidence():
    failed = report.verdict({"ci_lower": -0.5, "ci_upper": 0.2})
    worse = report.verdict({"ci_lower": -0.5, "ci_upper": -0.1})
    assert worse[0] == failed[0] and worse[1] == [*failed[1], report.WHOLLY_NEGATIVE]
    assert report.verdict({"ci_lower": -0.5, "ci_upper": 0.0}) == failed


def dividend(day, who):
    return Action(who, Kind.DIVIDEND, day, "c", amount=4)


def test_a_closed_day_dividend_of_the_acquirer_on_the_effective_session_is_still_unordered():
    assert unordered(closed(swapped(S[n], S[E1 - 3], dividend(S[n], "ACQ")), n)).symbol == "ACQ"


def test_a_closed_day_dividend_of_the_replaced_company_matters_only_after_the_mark():
    before = closed(swapped(S[n], S[E1 - 3], dividend(S[n], "AAA"), who="AAA"), n)
    assert unordered(before) is None
    after = after_mark(S[T + 4], S[T + 4])
    after.actions["AAA"] = [dividend(S[T + 4], "AAA")]
    assert unordered(closed(after, T + 4)).symbol == "AAA"


def test_a_cancellation_needs_no_order():
    m = swapped(S[n], S[E1 - 3], split(S[n], "AAA"), who="AAA")
    m.cessations["AAA"][1] = Cessation("AAA", "cancelled", "c", effective=S[n])
    assert unordered(m) is None


def shown(m):
    walk = simulator.walk(simulator.Data(m), FREE)
    (row,) = cases.rows(m, lambda s, day: s, [], walk.problems)
    return row[0], row[1], row[2]


@pytest.mark.parametrize("record_day, action_day", [(n, n + 1), (n, n), (n + 1, n)],
                         ids=["record-closed", "both-closed", "action-closed"])
def test_cases_dates_an_unordered_pair_by_the_action(record_day, action_day):
    name, on, event = shown(closed(swapped(S[record_day], S[E1 - 3], split(S[action_day])), n))
    assert (name, on) == ("ACQ", S[action_day].isoformat()) and f"split action {on}" in event, event


def test_cases_dates_an_unconfirmed_factor_by_the_factor():
    x = E1 - 10
    m = swap_into(x, dark=(E1 - 8, 10_000), share=len(S) - 1)
    name, on, event = shown(m)
    assert (name, on) == ("ACQ", S[x + 1].isoformat()) and f"reduction record {on}" in event, event
