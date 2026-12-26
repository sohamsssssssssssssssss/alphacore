"""Amendment 9 §10 (own record while shares are owed) and §9 (undated terms, later events)."""
from dataclasses import replace

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.inputs import Cessation
from tests.pit import test_fuzz
from tests.pit.market_helpers import S, market
from tests.pit.test_amendment_4 import cash_reduction
from tests.pit.test_holding_rules import E0, E1, E2, FREE, T, absent, build, note
from tests.pit.test_unsettled_claims import refused, without

HELD = Reason.EFFECTIVE_ON_EXECUTION


def chain(old, new, x, share, red, back, kind="reduction"):
    """`old` swaps 1:1 into `new` at x; `new`'s own record takes effect at `red` and it trades again at `back`."""
    prices = {n: lambda i: 100 for n in (old, new, "CCC", "DDD", "EEE", "FFF")}
    prices[old] = absent(x)
    prices[new] = lambda i: 100 if i < red else None if i < back else 120
    swap = Cessation(old, "swap", "order", effective=S[x], ratio=1.0, share_date=S[share], acquirer=new,
                     terms_dated=S[x - 1])
    if kind == "reduction":  # half a new share and 40 in cash
        own = replace(cash_reduction(), security=new, effective=S[red], ratio=0.5, cash_per_share=40,
                      share_date=S[red + 3], cash_date=S[red + 3])
    else:
        own = Cessation(new, "cash", "order", effective=S[red], cash_per_share=100.0, cash_date=S[red + 3])
    return market(prices, [13, 14, 15], n=T + 40, cessations={
        old: [replace(note(x), security=old), swap], new: [replace(note(red), security=new), own]})


NAMES = pytest.mark.parametrize("old, new", [("N01", "N00"), ("N00", "N01")], ids=["acquirer-first", "acquirer-last"])


@NAMES
@pytest.mark.parametrize("kind", ["reduction", "cash"])
def test_delivered_then_converted_in_one_interval(old, new, kind):
    refused(chain(old, new, E1 - 8, E1 - 5, E1 - 3, E1 + 1, kind), HELD, new)


@NAMES
@pytest.mark.parametrize("kind", ["reduction", "cash"])
def test_due_from_a_company_whose_record_converts(old, new, kind):
    """Shares are delivered in the next interval; the company is not otherwise held."""
    m = chain(old, new, E1 - 8, E1 + 5, E1 - 3, E1 + 1, kind)
    m.members.update({r: v - {new} for r, v in m.members.items()})
    refused(m, HELD, new)


@NAMES
def test_the_same_at_the_terminal_mark(old, new):
    refused(chain(old, new, T - 8, T - 5, T - 3, T + 1), HELD, new)


@NAMES
def test_a_record_in_a_later_interval_is_settled(old, new):
    m = chain(old, new, E1 - 8, E1 - 5, E2 - 3, E2 - 1)
    assert not simulator.walk(simulator.Data(m), FREE).problems


# ---------- undated terms and a later share event ----------

def undated(split_at, **changes):
    """1 AAA for 1 ACQ with no document date; ACQ splits 2:1 after the effective date."""
    x = E1 - 8
    swap = Cessation("AAA", "swap", "order", effective=S[x], ratio=2.0, share_date=S[x + 4], acquirer="ACQ")
    m = without(build(absent(x), cessations=[note(x), replace(swap, **changes)],
                      others={"ACQ": lambda i: 100 if i < split_at else 50}))
    m.actions["ACQ"] = [Action("ACQ", Kind.SPLIT, S[split_at], "c", old_shares=1, new_shares=2)]
    return m


@pytest.mark.parametrize("split_at", [E1 - 6, E1 - 2], ids=["before-delivery", "after-delivery"])
def test_undated_terms_and_a_later_split_abort(split_at):
    refused(undated(split_at), Reason.MISSING_TERMS, "AAA")


@pytest.mark.parametrize("split_at, changes", [
    (E1 - 6, dict(basis_confirmed="order p.1", ratio=1.0)), (E1 - 6, dict(terms_dated=S[E1 - 9], ratio=1.0))], ids=["confirmed", "dated-before"])
def test_terms_that_need_nothing_more(split_at, changes):
    m = undated(split_at, **changes)
    assert not simulator.walk(simulator.Data(m), FREE).problems
    r = simulator.simulate(m, FREE)
    assert r.returns == pytest.approx([0] * len(r.returns), abs=1e-12)


def test_phase_one_checks_an_own_reduction_booked_at_the_mark_that_resumes_later():
    """Fuzz seed 123, shrunk: a split, then an undated own reduction just before the mark; trading resumes after it."""
    price = lambda i: None if T <= i < T + 24 else 100 if i < T - 20 else 50
    split = Action("AAA", Kind.SPLIT, S[T - 20], "c", old_shares=1, new_shares=2)
    reduction = replace(cash_reduction(), effective=S[T - 1], share_date=S[T - 1], cash_date=S[T - 1],
                        basis_confirmed="")
    refused(build(price, [split], [note(T), reduction]), Reason.MISSING_TERMS, "AAA")


def test_the_mark_lists_the_same_problems_in_either_name_order():
    """Fuzz seed 2172, shrunk: an own reduction, then another name swaps into the company before the mark."""
    base = dict(wk=0, wkc=0, mult=1.0, terms=None, conf=False, dup=0, doc=True, lag=0, dsh=0, dca=0)
    events = [dict(base, k="ownred", n="N02", i=353, wk=1, keeps=False, r=0.5, cf=0.4, gap=5),
              dict(base, k="swap", n="N04", i=357, acq="N02", cf=0.0)]
    m = test_fuzz.build({"seed": 2172, "conserve": True, "names": ["N02", "N04", "N05", "N06"], "events": events,
                         "base": dict({f"N0{i}": 100.0 for i in range(7)}, N03=200.0), "noise": {}, "stops": []})

    def listed(market, role):
        return {(p.reason, role.get(p.symbol, p.symbol), p.on)
                for p in simulator.walk(simulator.Data(market), test_fuzz.FREE).problems}
    swapped = {"N02": "Z02", "N04": "A04"}
    assert listed(m, {}) == listed(renamed(m, swapped), {new: old for old, new in swapped.items()})


def renamed(m, names):
    new = lambda s: names.get(s, s)
    return replace(
        m, rows={new(s): {d: replace(x, symbol=new(s)) for d, x in v.items()} for s, v in m.rows.items()},
        actions={new(s): [replace(a, symbol=new(s)) for a in v] for s, v in m.actions.items()},
        members={d: frozenset(map(new, v)) for d, v in m.members.items()},
        cessations={new(s): [replace(c, security=new(s), acquirer=c.acquirer and new(c.acquirer)) for c in v]
                    for s, v in m.cessations.items()},
        scheme_dates={new(s): v for s, v in m.scheme_dates.items()})


def test_own_shares_still_due_when_a_later_record_takes_effect():
    price = lambda i: None if E1 - 2 <= i < E1 + 4 or i >= E2 - 3 else 100
    own = replace(cash_reduction(), effective=S[E1 - 3], share_date=S[E2 + 5], cash_date=S[E2 + 5])
    cancel = Cessation("AAA", "cancelled", "order", effective=S[E2 - 3])
    refused(build(price, cessations=[note(E1 - 3), own, cancel]), HELD, "AAA")


def test_a_claim_booked_in_an_earlier_interval_is_still_due():
    m = chain("N01", "N00", E1 - 8, E2 + 5, E2 - 3, E2 + 1, "cash")
    m.members.update({r: v - {"N00"} for r, v in m.members.items()})
    refused(m, HELD, "N00")


def into_a_company_with_a_record(x, share, effective, dark, record_of_old=None):
    """N01 swaps into N00, which is not otherwise held and has a cash record dated `effective`."""
    m = chain("N01", "N00", x, share, effective, effective + 1, "cash")
    m.members.update({r: v - {"N00"} for r, v in m.members.items()})
    old = chain("N01", "N00", x, share, effective, effective + 1, "cash")
    m.rows["N00"] = {d: r for d, r in old.rows["CCC"].items() if d < S[dark]}
    m.rows["N00"] = {d: replace(r, symbol="N00", isin="ISIN-N00") for d, r in m.rows["N00"].items()}
    return m


@pytest.mark.parametrize("x, share, effective, dark", [
    (E1 - 8, E1 - 5, E0 - 3, E1 - 4),   # converted at an execution, the record long in effect
    (T - 8, T - 5, E2 - 3, T - 4),      # converted at the mark, the record long in effect
    (T - 8, T - 5, T + 3, T - 4)],      # applied by the terminal valuation, effective after the mark
    ids=["execution", "mark", "after-the-mark"])
def test_a_company_converted_while_owed_whatever_the_record_date(x, share, effective, dark):
    refused(into_a_company_with_a_record(x, share, effective, dark), HELD, "N00")


def test_a_swap_applied_by_the_terminal_valuation_owes_its_acquirer():
    m = chain("N01", "N00", T + 3, T + 6, T - 6, T - 5, "cash")
    m.members.update({r: v - {"N00"} for r, v in m.members.items()})
    m.rows["N01"] = {d: r for d, r in m.rows["CCC"].items() if d < S[T - 4]}
    m.rows["N01"] = {d: replace(r, symbol="N01", isin="ISIN-N01") for d, r in m.rows["N01"].items()}
    m.rows["N00"] = {d: replace(r, symbol="N00", isin="ISIN-N00") for d, r in m.rows["CCC"].items()}
    refused(m, HELD, "N00")


def test_the_interval_is_open_at_its_start_and_closed_at_its_end():
    d = simulator.Data(chain("N01", "N00", E1 - 8, E1 - 5, E1 - 3, E1 + 1, "cash"))
    moved = lambda after, day, converted=(): [p.symbol for p in d.moved_while_owed({"N00"}, set(converted), after, day)]
    assert moved(S[E1 - 3], S[E1]) == []                 # effective at the start: the interval before
    assert moved(S[E1 - 6], S[E1 - 3]) == ["N00"]        # effective at the end: this one
    assert moved(S[E1], S[E2], converted={"N00"}) == ["N00"]  # converted now, whatever the record's date
    d.m.cessations["N00"] = [Cessation("N00", "reduction", "order", effective=S[E1 - 3])]  # no consideration
    assert moved(S[E1 - 6], S[E1]) == ["N00"]


@pytest.mark.parametrize("event", [E1 - 2, E1 - 1, T + 30], ids=["on-the-cash-date", "after-it", "past-the-mark"])
def test_undated_cash_terms_are_doubted_by_any_later_event(event):
    record = Cessation("AAA", "cash", "order", effective=S[E1 - 6], cash_per_share=100.0, cash_date=S[E1 - 2])
    d = simulator.Data(build(absent(E1 - 6), [Action("AAA", Kind.BONUS, S[event], "c", a=1, b=1)], [record]))
    assert d.off_basis(record, "AAA") is not None
