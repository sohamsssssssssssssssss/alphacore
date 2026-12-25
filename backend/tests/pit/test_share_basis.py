"""Amendment 9 §9: documented terms are used only if their share basis is that of the effective date."""
from dataclasses import replace
from datetime import date

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.inputs import Cessation
from tests.pit.market_helpers import S
from tests.pit.test_holding_rules import E1, FREE, T, absent, build, flat_equity, note, run, step
from tests.pit.test_runner import NOTE, event, phase_one, repo, stopped  # noqa: F401  (repo is a fixture)

X = E1 - 3  # the effective date: the name is dark from it and the claim is booked at E1
CHANGE = X - 6
AFTER_MARK = len(S) - 1


def split(symbol, at):
    return Action(symbol, Kind.SPLIT, S[at], "c", old_shares=1, new_shares=2)


def swap(x=X, changed=CHANGE, *, ratio=2.0, events=None, dated=None, confirmed=""):
    """AAA into ACQ (100 before `changed`, 50 from it); `ratio` 2 is on the basis after a 2-for-1 split."""
    share = x + 8 if x < T - 10 else AFTER_MARK
    record = Cessation("AAA", "swap", "order", effective=S[x], ratio=ratio, share_date=S[share], acquirer="ACQ",
                       terms_dated=None if dated is None else S[dated], basis_confirmed=confirmed)
    dark = min(x, T - 2)
    m = build(absent(dark), cessations=[note(dark), record], others={"ACQ": step(changed, 50)})
    m.members.update({r: v - {"ACQ"} for r, v in m.members.items()})
    m.actions["ACQ"] = [split("ACQ", changed)] if events is None else events
    return m


def cash(*, confirmed="", dated=None, events=None):
    """AAA splits 2 for 1, then is paid 50 a share: right only if 50 is per new share."""
    record = Cessation("AAA", "cash", "order", effective=S[X], cash_per_share=50, cash_date=S[X + 8],
                       terms_dated=None if dated is None else S[dated], basis_confirmed=confirmed)
    return build(absent(X, price=step(CHANGE, 50)), actions=[split("AAA", CHANGE)] if events is None else events,
                 cessations=[note(X), record])


def refused(m, reason=Reason.MISSING_TERMS, name="AAA"):
    """The walk lists it, under the replaced company unless said, and the book refuses on its own."""
    d = simulator.Data(m)
    assert {(p.reason, p.symbol) for p in simulator.walk(d, FREE).problems} == {(reason, name)}
    with pytest.raises(PitAbort) as e:
        book = simulator._Book(d, FREE.budget)
        for rank, day in simulator.schedule(d):
            book.advance(day, consider=True)
            book.trade(rank, day, sorted(d.eligible(rank)[1]), simulator.CostModel(
                k_impact=0, brokerage_per_trade=0.0, stt_rate=0), FREE, False)
        book.terminal_value(m.terminal, consider=True)
    assert [(p.reason, p.symbol) for p in e.value.problems] == [(reason, name)]


@pytest.mark.parametrize("dated", [None, CHANGE - 4, CHANGE], ids=["no-date", "dated-before", "dated-that-day"])
def test_an_acquirer_split_after_the_terms_needs_a_confirmation(dated):
    refused(swap(dated=dated))


@pytest.mark.parametrize("m", [
    lambda: swap(confirmed="order p.3: ratio on the new shares"),
    lambda: swap(dated=CHANGE + 1),  # the document is later than the split
], ids=["confirmed", "dated-after"])
def test_terms_on_the_effective_basis_are_used_as_written(m):
    flat_equity(run(m()))


@pytest.mark.parametrize("kind", [Kind.SPLIT, Kind.BONUS, Kind.REDUCTION, Kind.RIGHTS, Kind.DEMERGER])
def test_every_share_event_counts(kind):
    terms = dict(a=1, b=1, issue_price=50, old_shares=2, new_shares=1)
    refused(swap(events=[Action("ACQ", kind, S[CHANGE], "c", **terms)]))


def test_an_acquirers_scheme_row_counts():
    m = swap(events=[])
    m.scheme_dates["ACQ"] = {S[CHANGE]}
    refused(m)


def test_a_dividend_does_not_count():
    run(swap(ratio=1.0, events=[Action("ACQ", Kind.DIVIDEND, S[CHANGE], "c", amount=1)]))


def test_an_event_on_the_effective_session_stays_with_the_same_day_rule():
    refused(swap(changed=X, dated=X - 1), Reason.SAME_DAY_ORDER, "ACQ")


def test_an_event_after_the_effective_date_is_not_the_terms_business():
    flat_equity(run(swap(changed=X + 3, ratio=1.0, dated=X - 1)))


@pytest.mark.parametrize("x", [T - 5, T + 2], ids=["booked-at-the-mark", "effective-after-the-mark"])
def test_a_swap_valued_at_the_mark_needs_it_too(x):
    refused(swap(x=x, changed=T - 9))


def test_a_split_of_the_replaced_company_needs_it_for_a_swap_and_for_cash():
    refused(cash())
    m = swap(events=[], ratio=1.0)
    m.actions["AAA"] = [split("AAA", CHANGE)]
    refused(m)


def test_confirmed_cash_is_paid_per_share_held():
    flat_equity(run(cash(confirmed="scheme order, per new share")))


def test_an_acquirer_split_does_not_touch_cash_terms():
    m = build(absent(X), cessations=[note(X), Cessation("AAA", "cash", "c", effective=S[X], cash_per_share=100,
                                                        cash_date=S[X + 8], acquirer="ACQ")])
    m.actions["ACQ"] = [split("ACQ", CHANGE)]
    m.members.update({r: v - {"ACQ"} for r, v in m.members.items()})
    flat_equity(run(m))


def test_the_replaced_companys_own_scheme_row_is_the_records():
    m = build(absent(X - 2), cessations=[note(X - 2), Cessation("AAA", "cash", "c", effective=S[X],
                                                                cash_per_share=100, cash_date=S[X + 8])])
    m.scheme_dates["AAA"] = {S[X - 2]}
    run(m)


def test_a_cancellation_states_no_terms():
    m = build(absent(X, price=step(CHANGE, 50)), actions=[split("AAA", CHANGE)],
              cessations=[note(X), Cessation("AAA", "cancelled", "c", effective=S[X])])
    run(m)


# ---------- undated terms: any share event, at any date ----------

def own(split_at, *, dated=None, confirmed=""):
    """AAA: half a share plus 40 cash at X (last close 120, then dark); shares X+9, cash X+15, one 4-for-1 split."""
    record = Cessation("AAA", "reduction", "order", effective=S[X], ratio=0.5, cash_per_share=40,
                       share_date=S[X + 9], cash_date=S[X + 15], terms_dated=None if dated is None else S[dated],
                       basis_confirmed=confirmed)
    price = absent(X + 1, X + 8, lambda i: 100 if i < X else 120 if i < split_at else 30)
    return build(price, actions=[Action("AAA", Kind.SPLIT, S[split_at], "c", old_shares=1, new_shares=4)],
                 cessations=[note(X + 1), record])


BETWEEN, AFTER_CASH = X + 11, X + 17


@pytest.mark.parametrize("m", [
    lambda: own(BETWEEN),                                      # after the shares, before the cash
    lambda: own(AFTER_CASH),
    lambda: swap(changed=T + 30, ratio=1.0),                   # an acquirer split long after, past the mark
], ids=["before-the-cash", "after-the-cash", "acquirer-much-later"])
def test_undated_terms_are_doubted_by_a_share_event_at_any_date(m):
    refused(m())


@pytest.mark.parametrize("m", [
    lambda: own(BETWEEN, dated=X - 1),
    lambda: own(BETWEEN, confirmed="order p.2: per old share"),
    lambda: own(AFTER_CASH, dated=X - 1),
    lambda: swap(changed=T + 30, ratio=1.0, dated=X - 1),
    lambda: swap(changed=10**6, ratio=1.0, events=[]),         # no share event at all
], ids=["dated", "confirmed", "dated-split-after-cash", "dated-acquirer", "no-share-event"])
def test_undated_terms_with_nothing_to_doubt_them_still_run(m):
    flat_equity(run(m()))


def test_terms_dated_after_a_split_between_the_shares_and_the_cash_are_doubted():
    refused(own(BETWEEN, dated=BETWEEN))


@pytest.mark.parametrize("day, doubted", [(S[X], True), (S[0], True), (date(S[0].year - 1, 1, 2), False)],
                         ids=["on-the-effective-session", "first-day-of-the-data", "before-the-data"])
def test_where_an_event_can_be_to_doubt_undated_terms(day, doubted):
    m = swap(events=[Action("ACQ", Kind.BONUS, day, "c", a=1, b=1)], changed=10**6, ratio=1.0)
    record = m.cessations["AAA"][1]
    assert (simulator.Data(m, events={}).off_basis(record, "AAA") is not None) is doubted


def test_an_undated_own_reduction_is_not_an_event_against_its_own_terms():
    m = own(AFTER_CASH)
    m.actions["AAA"] = []  # no share event but the record itself
    m = replace(m, rows={**m.rows, "AAA": {d: replace(r, open=120, high=120, low=120, close=120) if d > S[X] else r
                                           for d, r in m.rows["AAA"].items()}})
    record = m.cessations["AAA"][1]
    assert simulator.Data(m).off_basis(record, "AAA") is None  # as the ledger states it
    flat_equity(run(m))                                        # and as the claim it is booked as


# ---------- the ledger reader and phase 1 ----------

def rows(tmp_path, repo, **record):
    return phase_one(tmp_path, repo, series=stopped("N05", date(2013, 9, 16)),
                     terms={"cessations": [NOTE, event("cash", "2013-10-10", cash_per_share=50,
                                                       cash_date="2013-11-01", **record)]})


@pytest.mark.parametrize("record", [dict(basis_confirmed=True), dict(terms_dated="soon")], ids=["bare-true", "no-date"])
def test_a_confirmation_needs_a_source_and_the_date_is_a_date(tmp_path, repo, record):
    got = rows(tmp_path, repo, **record)
    assert got["status"] == "fail" and {p["reason"] for p in got["problems"]} == {"SCHEMA"}


def test_the_ledger_reader_takes_both_fields(tmp_path, repo):
    assert rows(tmp_path, repo, terms_dated="2013-09-20", basis_confirmed="order p.1")["status"] == "pass"


@pytest.mark.parametrize("kind", ["swap", "reduction"])
def test_a_cash_date_needs_an_amount(tmp_path, repo, kind):
    record = event(kind, "2013-10-10", ratio=1, share_date="2013-11-01", cash_date="2013-11-01",
                   **({"acquirer": "N06"} if kind == "swap" else {}))
    got = phase_one(tmp_path, repo, series=stopped("N05", date(2013, 9, 16)), terms={"cessations": [NOTE, record]})
    assert got["status"] == "fail" and any("without its amount" in p["detail"] for p in got["problems"]), got["problems"]
