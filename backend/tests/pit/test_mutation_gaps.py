"""Boundaries of Amendment 9 §9 and §10 that mutants of the changed lines survived."""
import hashlib
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from experiments.pit import runner, simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.inputs import Cessation
from tests.pit.market_helpers import S
from tests.pit.test_amendment_4 import cash_reduction
from tests.pit.test_holding_rules import E0, E1, E2, T, absent, build, note
from tests.pit.test_runner import (NOTE, archive, checked, event, git, phase_one, repo, run,  # noqa: F401 (fixtures)
                                   stopped)

FREE = simulator.Config(min_eligible=4, top_divisor=1, spread_bps=0, k_impact=0, stt_rate=0)
X = E1 - 3
CASH = Cessation("AAA", "cash", "order", effective=S[X], cash_per_share=100, cash_date=S[X + 8])
SWAP = Cessation("AAA", "swap", "order", effective=S[X], ratio=1.0, share_date=S[X + 8], acquirer="ACQ")


def data(aaa=absent(X), actions=(), cessations=(CASH,), **kw):
    return simulator.Data(build(aaa, list(actions), list(cessations), **kw))


# ---------- competing records that differ only in their share basis ----------

@pytest.mark.parametrize("change", [dict(basis_confirmed="order p.1"), dict(terms_dated=S[X - 1])],
                         ids=["basis", "dated"])
@pytest.mark.parametrize("record, day", [
    (CASH, X - 1),  # not yet due: only the check over all records sees them
    (replace(cash_reduction(), effective=S[X]), X),  # a reduction is only in the check over the due ones
], ids=["cash-not-due", "reduction-due"])
def test_records_that_differ_in_share_basis_conflict(record, day, change):
    d = data(cessations=[record, replace(record, **change)])
    with pytest.raises(PitAbort) as e:
        d.consideration("AAA", S[day])
    assert e.value.problems[0].reason is Reason.CONFLICTING_EVIDENCE


def test_a_blank_confirmation_names_no_source():
    d = data(actions=[Action("AAA", Kind.SPLIT, S[X - 6], "c", old_shares=1, new_shares=2)])
    assert d.off_basis(replace(CASH, basis_confirmed="  "), "AAA").reason is Reason.MISSING_TERMS


def test_an_event_before_the_data_starts_is_not_counted_for_undated_terms():
    d = data()
    d.m.scheme_dates["ACQ"] = {S[0].replace(year=S[0].year - 1)}
    assert d.off_basis(SWAP, "AAA") is None


def test_an_event_on_the_effective_session_is_not_off_basis_for_a_later_document():
    d = data()
    d.m.scheme_dates["ACQ"] = {S[X]}
    assert d.off_basis(replace(SWAP, terms_dated=S[X + 2]), "AAA") is None


# ---------- a claim inside a delayed open ----------

D = X - 2  # demerger ex-date; the first open is D + 3


def delayed(who):
    price = lambda i: 100 if i < D else None if i < D + 3 else 70
    d = data(**(dict(aaa=price) if who == "AAA" else dict(others={who: price})))
    d.m.actions[who] = [Action(who, Kind.DEMERGER, S[D], "c")]
    return d


def test_cash_inside_the_companys_own_delayed_open():
    assert delayed("AAA").inside_delayed_open(replace(CASH, effective=S[D + 1]), "AAA").reason is Reason.SAME_DAY_ORDER


def test_a_cancellation_inside_a_delayed_open_pays_nothing_to_order():
    record = Cessation("AAA", "cancelled", "c", effective=S[D + 1])
    assert delayed("AAA").inside_delayed_open(record, "AAA") is None


def test_a_closed_day_takes_effect_on_the_next_session():
    """S[D] is the ex-date session; the day before it that is closed acts on it too."""
    i = next(i for i in range(5, X) if (S[i] - S[i - 1]).days > 1)
    price = lambda k: 100 if k < i else None if k < i + 3 else 70
    d = data(others={"ACQ": price})
    d.m.actions["ACQ"] = [Action("ACQ", Kind.DEMERGER, S[i], "c")]
    record = replace(SWAP, effective=S[i - 5], share_date=S[i - 1] + (S[i] - S[i - 1]) / 2)
    assert record.share_date not in S
    assert d.inside_delayed_open(record, "AAA").reason is Reason.SAME_DAY_ORDER


def test_an_acquirer_without_prices_is_left_to_the_price_rules():
    assert data().inside_delayed_open(replace(SWAP, acquirer="NONE"), "AAA") is None


# ---------- an event of the replaced company after its record ----------

def after(at, f=0.96, g=1.0, record=CASH, day=X + 3):
    d = data()
    d.events["AAA"] = [SimpleNamespace(effective=S[at], f=f, g=g)]
    return d.after_record(record, "AAA", S[day])


def test_the_events_after_a_record_include_the_booking_day_only():
    assert after(X + 3).reason is Reason.CONFLICTING_EVIDENCE
    assert after(X) is None  # the effective session stays with the same-day rule
    assert after(X + 4) is None


def test_a_share_factor_alone_changes_the_holding_and_no_factor_does_not():
    assert after(X + 1, f=1.0, g=0.5).reason is Reason.CONFLICTING_EVIDENCE
    assert after(X + 1, f=1.0, g=1.0) is None


def test_a_cancellation_is_not_changed_by_a_later_event():
    assert after(X + 1, record=Cessation("AAA", "cancelled", "c", effective=S[X])) is None


# ---------- a company's own cash reduction at the mark ----------

def own(aaa, at):
    record = replace(cash_reduction(), effective=S[at], share_date=S[at + 9], cash_date=S[at + 9])
    return data(aaa, cessations=[note(at), record]), record


def test_a_name_dark_from_the_mark_has_nothing_to_settle_there():
    d, _ = own(absent(T), T)
    assert d.undecided_at_mark("AAA", set()) is None


def test_shares_delivered_at_the_mark_on_the_effective_date_are_refused():
    d, record = own(absent(10_000), T)
    record = replace(record, kind="swap", acquirer="AAA")
    got = d.bought_on_date(record, "AAA", set(), {"AAA": S[T]})
    assert got.reason is Reason.EFFECTIVE_ON_EXECUTION


def test_an_applied_reduction_is_not_asked_about_again():
    d, record = own(lambda i: 100, T)
    assert d.undecided_at_mark("AAA", set()).reason is Reason.EFFECTIVE_ON_EXECUTION
    assert d.undecided_at_mark("AAA", {("AAA", record.effective)}) is None


def test_a_record_on_a_closed_day_does_not_count_the_next_session_as_after_it():
    i = next(i for i in range(5, X) if (S[i] - S[i - 1]).days > 1)
    closed = S[i - 1] + (S[i] - S[i - 1]) / 2
    d = data()
    d.events["AAA"] = [SimpleNamespace(effective=S[i], f=1.0, g=0.5)]
    assert d.after_record(replace(CASH, effective=closed), "AAA", S[X]) is None


# ---------- the replaced company's own scheme row, the only event that needs no confirmation ----------

def scheme(d, on, who="AAA"):
    d.m.scheme_dates[who] = {on}
    return d.off_basis(CASH if who == "AAA" else SWAP, "AAA")


@pytest.mark.parametrize("days, exempt", [(60, True), (61, False)])
def test_the_own_scheme_row_is_the_records_within_sixty_days(days, exempt):
    d = data(absent(5))  # dark long before the effective date, so the row does not keep trading
    assert (scheme(d, S[X] - timedelta(days=days)) is None) is exempt


def test_an_own_scheme_row_that_kept_trading_needs_a_confirmation():
    assert scheme(data(), S[X - 9]).reason is Reason.MISSING_TERMS


def test_an_acquirers_scheme_row_is_never_the_records():
    d = data(absent(5))  # the replaced company is dark too
    assert scheme(d, S[X - 9], "ACQ").reason is Reason.MISSING_TERMS


def weekend():
    """(a session that follows a closed day, that closed day)."""
    i = next(i for i in range(5, X) if (S[i] - S[i - 1]).days > 1)
    return i, S[i] - timedelta(days=1)


def test_an_event_on_the_session_a_closed_effective_date_falls_on_is_not_before_it():
    i, closed = weekend()
    d = data()
    d.m.scheme_dates["ACQ"] = {S[i]}
    assert d.off_basis(replace(SWAP, effective=closed, terms_dated=S[i + 2]), "AAA") is None


def test_an_event_on_a_closed_day_counts_from_the_session_it_takes_effect_on():
    i, closed = weekend()
    d = data()
    d.m.scheme_dates["ACQ"] = {closed}
    assert d.off_basis(replace(SWAP, terms_dated=S[i]), "AAA").reason is Reason.MISSING_TERMS


def test_a_name_that_resumed_before_the_mark_has_nothing_to_settle_there():
    d, _ = own(absent(T - 10, T), T - 10)
    assert d.undecided_at_mark("AAA", set()) is None


def test_the_sensitivity_walk_does_not_ask_what_the_mark_can_settle():
    d, _ = own(lambda i: 100, T)
    assert Reason.EFFECTIVE_ON_EXECUTION in {p.reason for p in simulator.walk(d, FREE).problems}
    assert Reason.EFFECTIVE_ON_EXECUTION not in {p.reason for p in simulator.walk(d, FREE, True).problems}


def test_a_document_dated_the_day_of_a_later_event_may_include_it():
    d = data()
    d.m.scheme_dates["ACQ"] = {S[X + 2]}
    assert d.off_basis(replace(SWAP, terms_dated=S[X + 2]), "AAA").reason is Reason.MISSING_TERMS


def test_only_a_scheme_row_of_its_own_needs_no_confirmation():
    d = data(absent(5))
    d.m.actions["AAA"] = [Action("AAA", Kind.SPLIT, S[X - 9], "c", old_shares=1, new_shares=2)]
    assert d.off_basis(CASH, "AAA").reason is Reason.MISSING_TERMS


# ---------- shares that arrive at the mark, after the acquirer's own reduction ----------

def book_over(d, m):
    book = simulator._Book(d, FREE.budget)
    for rank, day in simulator.schedule(d):
        book.advance(day, consider=True)
        book.trade(rank, day, sorted(d.eligible(rank)[1]), simulator.CostModel(
            k_impact=0, brokerage_per_trade=0.0, stt_rate=0), FREE, False)
    book.terminal_value(m.terminal, consider=True)


def test_shares_booked_at_the_mark_after_a_reduction_never_traded_again():
    x, red = E2 + 3, E2 + 6
    swap = Cessation("AAA", "swap", "order", effective=S[x], ratio=1.0, share_date=S[x + 1], acquirer="ACQ")
    d = data(absent(x), cessations=[note(x), swap], others={"ACQ": lambda i: 100 if i < red else None})
    d.m.members.update({r: v - {"ACQ"} for r, v in d.m.members.items()})
    record = replace(cash_reduction(), security="ACQ", effective=S[red], share_date=S[red + 9], cash_date=S[red + 9])
    d.m.cessations["ACQ"] = [replace(note(red), security="ACQ"), record]
    d = simulator.Data(d.m)
    detail = "shares bought or delivered on or after"
    walked = simulator.walk(d, FREE).problems
    with pytest.raises(PitAbort) as e:
        book_over(d, d.m)
    assert detail in e.value.problems[0].detail, e.value.problems
    assert any(detail in p.detail for p in walked), walked


def test_the_walk_checks_a_record_booked_at_the_mark_for_later_events():
    x = E2 + 3
    d = data(absent(x), [Action("AAA", Kind.SPLIT, S[x + 1], "c", old_shares=1, new_shares=2)],
             [note(x), replace(CASH, effective=S[x], cash_date=S[x + 8])])
    assert (Reason.CONFLICTING_EVIDENCE, "AAA") in {(p.reason, p.symbol) for p in simulator.walk(d, FREE).problems}


def test_the_book_asks_about_the_mark_only_at_the_mark():
    d, _ = own(lambda i: 100, T)
    book = simulator._Book(d, FREE.budget)
    book.holdings = {"AAA": 1.0}
    book.advance(S[E1], consider=True)
    assert book.holdings == {"AAA": 1.0}


# ---------- phase 2 refusals ----------

def test_a_reserved_output_directory_is_refused_before_anything_is_reserved(checked, tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "RESERVED").write_text("x")
    with pytest.raises(runner.Refused, match="already started"):
        run(checked, tmp_path / "out")
    assert not list((checked[3] / ".git").glob("registry17-*"))


@pytest.mark.parametrize("log", [None, "A note that quotes {} outside a row.\n"], ids=["no-log", "quoted-only"])
def test_a_seal_without_its_row_in_the_attempts_log_is_refused(checked, tmp_path, log):
    record, repo = checked[2], checked[3]
    attempts = repo / runner.ATTEMPTS
    if log is None:
        attempts.unlink()
    else:
        attempts.write_text(log.format(hashlib.sha256(record.read_bytes()).hexdigest()))
    git(repo, "add", "-A", "research")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "log")
    git(repo, "push", "-q", "origin", "HEAD:main")
    with pytest.raises(runner.Refused, match="not one that phase 1 logged"):
        run(checked, tmp_path / "out")


def test_a_cash_amount_of_zero_is_an_amount(tmp_path, repo):
    record = event("swap", "2013-10-10", ratio=1, share_date="2013-11-01", cash_date="2013-11-01",
                   cash_per_share=0, acquirer="N06")
    got = phase_one(tmp_path, repo, series=stopped("N05", date(2013, 9, 16)), terms={"cessations": [NOTE, record]})
    assert not any("without its amount" in p["detail"] for p in got.get("problems", [])), got
