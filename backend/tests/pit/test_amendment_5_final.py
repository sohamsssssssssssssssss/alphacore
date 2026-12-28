"""Amendment 5, final decisions on action rows (15-20) and the last unsettled case. Hand-worked, synthetic."""
from dataclasses import replace
from datetime import date

import pytest

from experiments.pit import actions as ac
from experiments.pit import audit, reader, simulator
from experiments.pit.aborts import Reason
from experiments.pit.actions import Kind

from .archive_helpers import closes, export, write_archive
from .test_amendment_4 import cash_reduction
from .test_amendment_5 import loaded, of, problems
from .test_holding_rules import E0, E1, FREE, S, T, aborts, act, build, flat_equity, note, run, step
from .test_runner import phase_one, repo  # noqa: F401  (fixture)

DAY = date(2013, 6, 3)
X = S.index(S[E1]) - 14  # an ex-date between two executions


def held(tmp_path, rows, price):
    """The loader's actions for `rows`, moved onto the held test name at session X."""
    got = loaded(tmp_path, rows)
    assert problems(got) == []
    return build(price, [replace(a, symbol="AAA", ex_date=S[X]) for a in of(got)])


# 15: repeated export rows ---------------------------------------------------------------------------
def dividend(i, text, **kw):
    return act(Kind.DIVIDEND, i, amount=2, component="interim", from_text=text, **kw)


@pytest.mark.parametrize("first,second,clash", [(True, True, False), (True, False, True), (False, False, True)],
                         ids=["export and export", "typed and export", "typed and typed"])
def test_only_two_export_rows_are_two_events_within_60_days(first, second, clash):
    kept, found = ac.moved_ex_dates([dividend(1, first), dividend(9, second)])
    assert len(kept) == 2 and bool(found) is clash


def test_phase_one_counts_both_rows_and_lists_the_pair(tmp_path, repo):  # noqa: F811
    rows = [("N00", "Interim Dividend - Rs 0.10 Per Share", d) for d in (DAY, date(2013, 7, 1))]
    got = phase_one(tmp_path, repo, export_rows=rows)
    assert got["status"] == "pass", got["problems"]
    assert got["repeated_export_rows"] == [
        {"symbol": "N00", "kind": "dividend", "ex_dates": ["2013-06-03", "2013-07-01"]}]


# 16: bonus and split --------------------------------------------------------------------------------
BONUS = act(Kind.BONUS, 1, a=1, b=1)
SPLIT = act(Kind.SPLIT, 1, old_shares=2, new_shares=10)


def test_bonus_and_split_without_an_order_multiply():
    assert ac.combine([BONUS, SPLIT], 1000) == (pytest.approx(0.1), pytest.approx(0.1))
    assert ac.combine([SPLIT, BONUS], 1000) == (pytest.approx(0.1), pytest.approx(0.1))


def test_bonus_and_split_conserve_wealth(tmp_path):
    m = held(tmp_path, ["Bonus 1:1", "Face Value Split From Rs 10 To Rs 2"], step(X, 10))
    result = run(m)
    flat_equity(result)
    assert result.rebalances[0].holdings["AAA"] > 0


# 17: dividend and rights ----------------------------------------------------------------------------
def rights(price, **kw):
    return act(Kind.RIGHTS, 1, a=1, b=4, issue_price=price, **kw)


def cash(amount):
    return act(Kind.DIVIDEND, 1, amount=amount)


@pytest.mark.parametrize("amount,price,pre,post", [
    (1, 49.5, 0.891, 0.889),   # (4x99 + 49.5)/500; 449.5/500 - 0.01
    (1, 99.5, 0.99, 0.989),    # at P - D = 99 the right lapses when the dividend goes first
], ids=["subscribed", "lapses after the dividend"])
def test_dividend_first_and_both_orders(amount, price, pre, post):
    group = [cash(amount), rights(price)]
    assert ac.same_day_bases(group, 100) == pytest.approx((pre, post))
    assert ac.combine(group, 100) == (pytest.approx(pre), 1.0)


@pytest.mark.parametrize("amount,price", [(20, 10), (20, 90), (100, 10)],
                         ids=["6% apart", "lapses, 2.6% apart", "dividend at the price"])
def test_dividend_and_rights_far_apart_need_a_document(amount, price):
    with pytest.raises(ac.PitError) as e:
        ac.combine([cash(amount), rights(price)], 100)
    assert e.value.problem.reason == Reason.SAME_DAY_BASIS


@pytest.mark.parametrize("group", [
    [cash(1), BONUS, SPLIT], [cash(1), BONUS, rights(50)], [BONUS, rights(50)], [BONUS, BONUS],
], ids=["dividend, bonus, split", "dividend, bonus, rights", "bonus and rights", "two bonuses"])
def test_what_16_and_17_do_not_cover_still_aborts(group):
    with pytest.raises(ac.PitError) as e:
        ac.combine(group, 100)
    assert e.value.problem.reason == Reason.SAME_DAY_ORDER


def test_dividend_and_rights_conserve_wealth(tmp_path):
    rows = ["Dividend - Rs 1 Per Share", "Rights 1:4 @ Price Rs 49.50 Per Share"]
    flat_equity(run(held(tmp_path, rows, step(X, 89.1))))


def test_phase_one_lists_both_orders(tmp_path, repo):  # noqa: F811
    series = closes()
    p = series["N00"][date(2013, 5, 31)]
    f = (4 * (p - 0.1) + p / 2) / 5 / p
    series["N00"] = {d: (v * f if d >= DAY else v) for d, v in series["N00"].items()}
    rows = [("N00", "Dividend - Rs 0.10 Per Share", DAY), ("N00", f"Rights 1:4 @ Price Rs {p / 2:.2f} Per Share", DAY)]
    got = phase_one(tmp_path, repo, series=series, export_rows=rows)
    assert got["status"] == "pass", got["problems"]
    case, = got["same_day_bases"]
    assert case["event"] == "rights" and case["pre"] != case["post"]


# 18: reduction and consolidation in one row ---------------------------------------------------------
MONNET = "Capital Reduction Rs 10 To Rs 3.30 / Consolidation Rs 3.30 To Rs.10"


def test_the_reader_keeps_the_face_values_of_a_reduction():
    first, second = reader.read_purpose(MONNET)
    assert (first.kind, first.face_from, first.face_to) == (Kind.REDUCTION, 10, 3.3)
    assert (second.kind, second.new_shares, second.old_shares) == (Kind.SPLIT, 3.3, 10)


@pytest.mark.parametrize("row", [MONNET, "Consolidation Rs 3.30 To Rs.10 / Capital Reduction Rs 10 To Rs 3.30"])
def test_a_linked_reduction_and_consolidation_compose(tmp_path, row):
    got = loaded(tmp_path, [row])
    assert problems(got) == []
    assert ac.combine(of(got), 100) == (pytest.approx(10 / 3.3), pytest.approx(10 / 3.3))


@pytest.mark.parametrize("row", [
    "Capital Reduction Rs 10 To Rs 3 / Consolidation Rs 5 To Rs 20",   # the values do not link
    "Capital Reduction Rs 10 To Rs 5 / Face Value Split From Rs 5 To Rs 1",  # a split, not a consolidation
    "Capital Reduction Rs 1 To Rs 5 / Consolidation Rs 5 To Rs 10",    # not a cut
    "Capital Reduction / Consolidation Rs 5 To Rs 10",
])
def test_other_reduction_rows_stay_unclear(tmp_path, row):
    with pytest.raises(ac.PitError):
        ac.combine(of(loaded(tmp_path, [row])), 100)


def test_reduction_and_consolidation_conserve_wealth(tmp_path):
    flat_equity(run(held(tmp_path, [MONNET], step(X, 1000 / 3.3))))


# 19: one payment listed twice -----------------------------------------------------------------------
@pytest.mark.parametrize("rows,component", [
    (["Dividend - Rs 5 Per Share", "Special Dividend - Rs 5 Per Share"], "special"),
    (["Dividend - Rs 5 Per Share", "Dividend - Rs 5 Per Share (Purpose Revised)"], ""),
    (["Dividend - Rs 5 Per Share"] * 2, ""),
], ids=["one typed", "two untyped", "identical"])
def test_the_same_amount_twice_with_one_untyped_is_one_payment(tmp_path, rows, component):
    got = loaded(tmp_path, rows)
    one, = of(got)
    assert problems(got) == [] and (one.amount, one.component, one.listed_twice) == (5, component, (5,))


@pytest.mark.parametrize("rows", [
    ["Dividend - Rs 5 Per Share"] * 3,
    ["Dividend - Rs 5 Per Share / Special Dividend - Rs 3 Per Share", "Dividend - Rs 5 Per Share"],
    ["Dividend - Rs 5 Per Share", "Interim Dividend - Rs 5 Per Share", "Special Dividend - Rs 5 Per Share"],
], ids=["three rows", "a row with two payments", "two stated types"])
def test_more_than_two_single_rows_need_a_document(tmp_path, rows):
    assert [p.reason for p in problems(loaded(tmp_path, rows))] == [Reason.UNRESOLVED_RECORDS]


def test_two_stated_types_of_one_amount_are_two_payments(tmp_path):
    got = loaded(tmp_path, ["Interim Dividend - Rs 5 Per Share", "Special Dividend - Rs 5 Per Share"])
    assert problems(got) == [] and ac.combine(of(got), 100)[0] == pytest.approx(0.9)


def test_the_marker_is_not_a_term():
    a = act(Kind.DIVIDEND, 1, amount=5)
    assert ac._terms(replace(a, listed_twice=(5,))) == ac._terms(a)


@pytest.mark.parametrize("share,status", [(0.01, "pass"), (0.03, "fail")])
def test_phase_one_tests_the_twice_listed_amount_against_2_percent(tmp_path, repo, share, status):  # noqa: F811
    series = closes()
    amount = round(series["N00"][date(2013, 5, 31)] * share, 2)
    p = series["N00"][date(2013, 5, 31)]
    series["N00"] = {d: (v * (1 - amount / p) if d >= DAY else v) for d, v in series["N00"].items()}
    rows = [("N00", f"Dividend - Rs {amount:.2f} Per Share", DAY),
            ("N00", f"Special Dividend - Rs {amount:.2f} Per Share", DAY)]
    got = phase_one(tmp_path, repo, series=series, export_rows=rows)
    assert got["status"] == status, got["problems"]
    case, = got["dividends_listed_twice"]
    assert case == {"symbol": "N00", "ex_date": "2013-06-03", "amount": amount, "over_2pct": status == "fail"}
    if status == "fail":
        assert "UNRESOLVED_RECORDS" in {x["reason"] for x in got["problems"]}


# the last unsettled case ----------------------------------------------------------------------------
def resumes(i):
    return 100 if i <= X else None if i < X + 8 else 112.5  # 0.8 new shares at 112.5 + 10 cash = 100


def reduced(price=resumes, actions=(), **kw):
    terms = {"effective": S[X], "ratio": 0.8, "cash_date": S[X + 5], "share_date": S[X + 6], **kw}
    return build(price, actions, cessations=[note(X + 1), replace(cash_reduction(), **terms)])


def booked(m, sensitivity=False):
    """One share held into the reduction, booked at the next execution. The sale there aborts (A6)."""
    data = simulator.Data(m)
    book = simulator._Book(data, 0.0)
    book.holdings, book.day = {"AAA": 1.0}, S[E0]
    book.advance(S[E1], consider=not sensitivity)
    value = book.cash + book.holdings["AAA"] * data.open("AAA", S[E1])
    return book.holdings["AAA"], book.cash, value, book.claims


@pytest.mark.parametrize("sensitivity", [False, True])
def test_a_resumed_reduction_is_booked_from_its_effective_date(sensitivity):
    assert booked(reduced(), sensitivity) == (pytest.approx(0.8), pytest.approx(10), pytest.approx(100), [])


def test_a_split_after_resumption_applies_once():
    split = act(Kind.SPLIT, X + 10, old_shares=1, new_shares=2)
    price = lambda i: resumes(i) if i < X + 10 else 56.25  # noqa: E731
    assert booked(reduced(price, [split]))[:3] == (pytest.approx(1.6), pytest.approx(10), pytest.approx(100))


def test_a_claim_delivered_after_the_execution_is_refused():
    aborts(Reason.CONFLICTING_EVIDENCE, reduced(share_date=S[X + 9]), detail="before the share date")


@pytest.mark.parametrize("kw", [{"share_date": None}, {"cash_date": None}, {"ratio": 0.0}],
                         ids=["no share date", "no cash date", "no new shares"])
def test_terms_that_cannot_be_booked_abort(kw):
    aborts(Reason.MISSING_TERMS, reduced(**kw))


def test_an_effective_date_on_an_execution_day_is_refused():
    price = lambda i: 100 if i <= E1 else None if i < E1 + 8 else 112.5  # noqa: E731
    m = reduced(price, effective=S[E1], cash_date=S[E1 + 5], share_date=S[E1 + 6])
    aborts(Reason.CONFLICTING_EVIDENCE, m, detail="execution day")


def test_no_close_on_the_effective_date_aborts():
    price = lambda i: 100 if i < X else None if i < X + 8 else 112.5  # noqa: E731
    aborts(Reason.NO_ACQUIRER_CLOSE, reduced(price))


def test_unsettled_rule_is_gone():
    assert not hasattr(Reason, "UNSETTLED_RULE")


# audit ----------------------------------------------------------------------------------------------
def test_audit_under_the_final_decisions(tmp_path):
    rows = [("N00", "Bonus 1:1", DAY), ("N00", "Face Value Split From Rs 10 To Rs 2", DAY),
            ("N01", "Dividend - Rs 1 Per Share", DAY), ("N01", "Rights 1:4 @ Price Rs 50 Per Share", DAY),
            ("N02", "Dividend - Rs 1 Per Share", DAY), ("N02", "Special Dividend - Rs 1 Per Share", DAY),
            ("N03", "Interim Dividend - Rs 7 Per Share", DAY), ("N03", "Interim Dividend - Rs 7 Per Share", date(2013, 7, 1)),
            ("N04", MONNET, DAY)]
    write_archive(tmp_path / "a")
    (tmp_path / "nse.csv").write_text(export(rows))
    got = audit.audit([tmp_path / "nse.csv"], sorted((tmp_path / "a" / "lists").iterdir())[:1])
    assert got["groups"] == {"readable": 5, "table": 0, "needs document": 0, "decided in phase 1": 4, "unreadable": 0}
    assert got["listed_twice"] == [{"symbol": "N02", "ex_date": "2013-06-03", "amount": 1}]
    assert got["repeated_export_rows"] == [
        {"symbol": "N03", "kind": "dividend", "ex_dates": ["2013-06-03", "2013-07-01"]}]
    assert "N03" in audit.render(got)


@pytest.mark.parametrize("group", [
    [BONUS, SPLIT], [cash(1), rights(49.5)], [cash(1), rights(99.5)], [cash(2), cash(3), rights(60)],
], ids=["bonus and split", "subscribed", "lapsed", "two dividends and rights"])
def test_the_reference_agrees_on_16_and_17(group):
    from . import reference_simulator as reference
    group = [replace(x, component=c) for x, c in zip(group, ("interim", "special", "", ""))]
    assert reference.same_day(group, 100) == pytest.approx(ac.combine(group, 100))


def test_a_consolidation_that_comes_first_links_too(tmp_path):
    got = loaded(tmp_path, ["Capital Reduction Rs 10 To Rs 3 / Consolidation Rs 5 To Rs 10"])
    assert ac.combine(of(got), 100) == (pytest.approx(2), pytest.approx(2))


def test_two_consolidations_beside_a_reduction_are_not_linked(tmp_path):
    row = "Capital Reduction Rs 10 To Rs 5 / Consolidation Rs 5 To Rs 10 / Consolidation Rs 10 To Rs 20"
    assert [a.order for a in of(loaded(tmp_path, [row]))] == [None] * 3  # none of them is given an order


def test_no_effect_rows_are_not_listed_as_repeats():
    pair = [act(Kind.NO_EFFECT, i, from_text=True) for i in (1, 9)]
    assert ac.export_repeats(pair) == []


def test_a_share_date_on_the_first_resumed_day_is_booked():
    assert booked(reduced(share_date=S[X + 8]))[2] == pytest.approx(100)


@pytest.mark.parametrize("sensitivity", [False, True])
def test_phase_one_sees_bad_terms_of_a_resumed_reduction(sensitivity):
    found = simulator.walk(simulator.Data(reduced(ratio=0.0)), FREE, sensitivity=sensitivity).problems
    assert Reason.MISSING_TERMS in {p.reason for p in found}


def test_the_walk_sees_a_reduction_resumed_before_the_terminal_mark():
    last = max(i for i in range(E1, T) if S[i] < S[T] and S[i].month != S[T].month) - 8  # after the last execution
    price = lambda i: 100 if i <= last else None if i < last + 7 else 112.5  # noqa: E731
    m = reduced(price, effective=S[last], ratio=0.0, cash_date=S[last + 2], share_date=S[last + 3])
    assert Reason.MISSING_TERMS in {p.reason for p in simulator.walk(simulator.Data(m), FREE).problems}


def test_a_reduction_after_the_mark_is_worth_its_cash_and_the_first_close_after_it():
    price = lambda i: None if T - 3 <= i < T + 3 or T + 3 < i < T + 12 else 100 if i < T + 3 else 112.5  # noqa: E731
    m = build(price, cessations=[note(T - 3), replace(cash_reduction(), effective=S[T + 3], ratio=0.8,
                                                     cash_date=S[T + 5], share_date=S[T + 6])])
    flat_equity(run(m))  # 0.8 new shares at 112.5 and 10 in cash (Amendment 12, answer 5)


def test_a_reduction_long_before_the_purchase_is_not_applied_at_the_mark():
    old = 40  # before the first purchase, its signal year and its ADV window
    price = lambda i: (100 if i <= old else None if i < old + 8 or T - 3 <= i < T + 3 else 112.5)  # noqa: E731
    m = build(price, cessations=[note(T - 3), replace(cash_reduction(), effective=S[old], ratio=0.8,
                                                     cash_date=S[old + 5], share_date=S[old + 6])])
    result = run(m)
    assert "AAA" in result.rebalances[-1].holdings
    flat_equity(result)  # valued at the later close of 112.5, not at 0.8 x 100 + 10

