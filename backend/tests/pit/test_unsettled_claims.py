"""Amendment 9 §10: claims the documents do not settle abort, and phase 1 lists them."""
from dataclasses import replace

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.inputs import Cessation
from tests.pit.market_helpers import S
from tests.pit.test_amendment_4 import cash_reduction
from tests.pit.test_holding_rules import E0, E1, E2, FREE, T, absent, build, note

HELD = Reason.EFFECTIVE_ON_EXECUTION
ORDER = Reason.SAME_DAY_ORDER
AFTER = Reason.CONFLICTING_EVIDENCE


def refused(m, reason, name):
    """The walk lists it, and the book refuses on its own."""
    d = simulator.Data(m)
    assert (reason, name) in {(p.reason, p.symbol) for p in simulator.walk(d, FREE).problems}
    with pytest.raises(PitAbort) as e:
        book = simulator._Book(d, FREE.budget)
        for rank, day in simulator.schedule(d):
            book.advance(day, consider=True)
            book.trade(rank, day, sorted(d.eligible(rank)[1]), simulator.CostModel(
                k_impact=0, brokerage_per_trade=0.0, stt_rate=0), FREE, False)
        book.terminal_value(m.terminal, consider=True)
    assert (reason, name) in {(p.reason, p.symbol) for p in e.value.problems}, e.value.problems


def without(m, name="ACQ"):
    m.members.update({r: v - {name} for r, v in m.members.items()})
    return m


def own(effective, share=None):
    """1 new share for 2 old, and 10 in cash."""
    share = effective + 9 if share is None else share
    return replace(cash_reduction(), effective=S[effective], share_date=S[share], cash_date=S[share])


# ---------- shares received after a company's own cash reduction ----------

def delivered_after(x, red):
    """ACQ cuts capital at `red`, trades again 8 sessions later; AAA is swapped into the new ACQ at `x`."""
    price = lambda i: 100 if i < red else None if red < i < red + 8 else 130
    swap = Cessation("AAA", "swap", "order", effective=S[x], ratio=1.0, share_date=S[x + 1], acquirer="ACQ",
                     terms_dated=S[x - 1])
    reduction = replace(own(red, red + 7), ratio=0.5)
    m = without(build(absent(x), cessations=[note(x), swap], others={"ACQ": price}))
    m.cessations["ACQ"] = [replace(note(red + 1), security="ACQ"), replace(reduction, security="ACQ")]
    return m


@pytest.mark.parametrize("x, red", [(E0 + 14, E0 + 2), (E2 + 14, E2 + 2)], ids=["at-an-execution", "at-the-mark"])
def test_delivered_new_shares_are_not_reduced_again(x, red):
    refused(delivered_after(x, red), HELD, "ACQ")


# ---------- a company's own cash reduction at the terminal mark ----------

@pytest.mark.parametrize("x, dark", [(T, (T, T + 1)), (T - 2, (T - 2, T + 1)), (T, (T + 1, T + 8))],
                         ids=["first-trade-after", "effective-before", "trades-on-the-mark-then-dark"])
def test_an_own_reduction_the_mark_cannot_settle(x, dark):
    price = lambda i: None if dark[0] <= i < dark[1] else 100 if i < x else 130
    refused(build(price, cessations=[note(dark[0]), own(x)]), HELD, "AAA")


# ---------- a claim inside a delayed open ----------

D = E0 + 5  # ACQ demerger ex-date; its first open is D + 3


def inside(x, share, extra=()):
    price = lambda i: 100 if i < D else None if i < D + 3 else 70
    swap = Cessation("AAA", "swap", "order", effective=S[x], ratio=1.0, share_date=S[share], acquirer="ACQ",
                     terms_dated=S[x - 1], basis_confirmed="order")
    m = without(build(absent(x), cessations=[note(x), swap], others={"ACQ": price}))
    m.actions["ACQ"] = [Action("ACQ", Kind.DEMERGER, S[D], "c"), *extra]
    return m


@pytest.mark.parametrize("x, share", [(D + 1, D + 4), (D - 2, D + 2), (D - 2, D)],
                         ids=["effective-inside", "delivery-inside", "delivery-on-the-ex-date"])
def test_a_claim_inside_a_delayed_open(x, share):
    refused(inside(x, share), ORDER, "ACQ")


def test_a_split_inside_a_delayed_demerger_is_not_counted_twice():
    split = Action("ACQ", Kind.SPLIT, S[D + 1], "c", old_shares=1, new_shares=2)
    refused(inside(D - 2, D + 2, [split]), ORDER, "ACQ")


def test_a_delivery_on_the_delayed_open_itself_is_settled():
    d = simulator.Data(inside(D - 2, D + 3))
    assert not simulator.walk(d, FREE).problems


# ---------- an event of the replaced company after its record ----------

@pytest.mark.parametrize("kind", ["cash", "swap"])
@pytest.mark.parametrize("event", [
    dict(kind=Kind.SPLIT, old_shares=1, new_shares=2), dict(kind=Kind.DIVIDEND, amount=4)], ids=["split", "dividend"])
def test_an_event_after_the_record_is_not_applied_to_it(kind, event):
    x = E1 - 3
    terms = dict(cash=dict(cash_per_share=100.0, cash_date=S[x + 8]),
                 swap=dict(ratio=1.0, share_date=S[x + 8], acquirer="ACQ"))[kind]
    m = build(absent(x), [Action("AAA", source="c", ex_date=S[x + 1], **event)],
              [note(x), Cessation("AAA", kind, "order", effective=S[x], basis_confirmed="order", **terms)])
    refused(without(m), AFTER, "AAA")


# ---------- records ----------

def test_a_document_dated_after_a_later_split_needs_a_confirmation():
    x = E1 - 3
    swap = Cessation("AAA", "swap", "order", effective=S[x], ratio=2.0, share_date=S[x + 8], acquirer="ACQ",
                     terms_dated=S[x + 2])
    m = without(build(absent(x), cessations=[note(x), swap], others={"ACQ": lambda i: 100 if i < x + 1 else 50}))
    m.actions["ACQ"] = [Action("ACQ", Kind.SPLIT, S[x + 1], "c", old_shares=1, new_shares=2)]
    refused(m, Reason.MISSING_TERMS, "AAA")


def two_records(flip, split, *changes):
    """Two documents state the same terms; `split` cuts the acquirer's share basis before the effective date."""
    x = E1 - 3
    swap = Cessation("AAA", "swap", "order", effective=S[x], ratio=2.0 if split else 1.0, share_date=S[x + 8], acquirer="ACQ")
    records = [replace(swap, **c) for c in changes]
    m = without(build(absent(x), cessations=[note(x), *records[::-1 if flip else 1]],
                      others={"ACQ": lambda i: 100 if i < x - 2 or not split else 50}))
    if split:
        m.actions["ACQ"] = [Action("ACQ", Kind.SPLIT, S[x - 2], "c", old_shares=1, new_shares=2)]
    return m


BOTH = pytest.mark.parametrize("flip", [False, True], ids=["as-written", "reversed"])


@BOTH
@pytest.mark.parametrize("split, changes", [
    (False, [dict(terms_dated=S[E1 - 9]), dict(terms_dated=S[E1 - 6])]),
    (True, [dict(terms_dated=S[E1 - 9], basis_confirmed="order p.1"), dict(terms_dated=S[E1 - 9])])],
    ids=["no-event", "one-confirmed"])
def test_two_records_with_the_same_terms_are_one(flip, split, changes):
    d = simulator.Data(two_records(flip, split, *changes))
    assert not simulator.walk(d, FREE).problems
    r = simulator.simulate(d.m, FREE)
    assert r.returns == pytest.approx([0] * len(r.returns), abs=1e-12)


@BOTH
def test_a_blank_confirmation_does_not_outrank_a_sourced_one(flip):
    m = two_records(flip, True, dict(basis_confirmed="  "), dict(basis_confirmed="order p.1"))
    assert not simulator.walk(simulator.Data(m), FREE).problems


@BOTH
def test_one_record_off_basis_and_no_confirmation_aborts(flip):
    m = two_records(flip, True, dict(terms_dated=S[E1 - 4]), dict(terms_dated=S[E1 - 9]))
    refused(m, Reason.MISSING_TERMS, "AAA")
