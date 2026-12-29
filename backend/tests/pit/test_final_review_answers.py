"""Amendment 6, answers to the final review: one block per answer, then the rules that had no test."""
from dataclasses import replace
from datetime import date

import pytest

from experiments.pit import actions as ac
from experiments.pit import identity as idn
from experiments.pit import loader, report, simulator
from experiments.pit import monthly_lists as ml
from experiments.pit.aborts import Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.bhavcopy import Row
from experiments.pit.inputs import Cessation, Market
from engines.cost_model import CostModel

from .archive_helpers import DAYS, NAMES, WINDOW, closes, universe_file, write_archive
from .helpers import stops
from .market_helpers import S, bars, month_ends
from .test_holding_rules import COSTLY, E0, E1, E2, ENDS, FREE, T, absent, build, flat, flat_equity, note, run
from .test_review_r1 import finished, phase_one, reasons  # noqa: F401
from .test_runner import archive, checked, repo, yahoo  # noqa: F401
from .test_runner import run as run_phase_two


def reduction(at, ratio=0.8, cash=10, cash_at=None, share_at=None):
    return Cessation("AAA", "reduction", "c", effective=S[at], ratio=ratio, cash_per_share=cash,
                     cash_date=S[cash_at or at + 11], share_date=S[share_at or at + 13])


# ---------- 1: a claim is booked from what is known at the execution ----------

X = E1 - 5  # its five sessions have passed by E1 (A8)


def after_reduction(back):
    """Trades on the effective date X at 112.5 (100 before), then is dark until session `back`."""
    return lambda i: 100 if i < X else 112.5 if i == X or i >= back else None


def cash_cut(back):
    return build(after_reduction(back), cessations=[note(X + 1), reduction(X)])


def test_a_trade_after_the_execution_changes_nothing_at_it():
    never, later = run(cash_cut(E1 + 12), COSTLY), run(cash_cut(E1 + 1), COSTLY)
    assert later.rebalances[:2] == never.rebalances[:2]


@pytest.mark.parametrize("back", [E1 + 1, E1 + 12])
def test_the_claim_booked_at_the_execution_conserves_wealth(back):
    result = run(cash_cut(back))
    held = result.rebalances[0].holdings["AAA"]
    assert result.rebalances[1].claims == pytest.approx(100 * held) and "AAA" not in result.rebalances[1].holdings
    flat_equity(result)


def test_a_name_that_has_traded_again_by_the_execution_has_no_claim():
    m = build(lambda i: 100 if i < X else None if i == E1 else 112.5, cessations=[note(E1), reduction(X)])
    assert run(m).rebalances[1].claims == 0


def test_another_action_on_the_effective_date_of_a_booked_claim_aborts():
    m = build(after_reduction(E1 + 12), [Action("AAA", Kind.DIVIDEND, S[X], "c", amount=1)],
              [note(X + 1), reduction(X)])
    with pytest.raises(simulator.PitAbort) as e:
        run(m)
    assert Reason.CONFLICTING_EVIDENCE in [p.reason for p in e.value.problems]


# ---------- 2: a cash or cancellation record on a name that keeps trading ----------

CASH = Cessation("AAA", "cash", "c", effective=S[X], cash_per_share=100, cash_date=S[X + 5])
CANCELLED = Cessation("AAA", "cancelled", "c", effective=S[X])
NOTHING = Cessation("AAA", "reduction", "c", effective=S[X])
SWAP = Cessation("AAA", "swap", "c", effective=S[X], ratio=1.0, acquirer="BBB", share_date=S[X + 5])


def flagged(m):
    return [p.reason for p in simulator.security_events(m, "AAA").problems]


@pytest.mark.parametrize("record", [CASH, CANCELLED, NOTHING, SWAP],
                         ids=["cash", "cancelled", "reduction_to_nothing", "swap"])
def test_consideration_on_a_name_that_keeps_trading_is_a_problem(record):
    assert flagged(build(cessations=[record])) == [Reason.CONFLICTING_EVIDENCE]
    assert simulator.security_events(build(cessations=[record]), "AAA").problems[0].on is None  # in scope if ever
    assert flagged(build(absent(X + 1, X + 20), cessations=[record])) == [Reason.CONFLICTING_EVIDENCE]


@pytest.mark.parametrize("price", [absent(X + 1), absent(X + 1, T + 3)], ids=["never_again", "only_after_the_mark"])
def test_consideration_on_a_name_that_stops_is_not(price):
    assert flagged(build(price, cessations=[CASH])) == []
    assert flagged(build(price, cessations=[SWAP])) == []


def test_phase_one_aborts_on_it_when_the_name_is_in_scope(tmp_path):
    record = {"security": "N59", "kind": "cancelled", "source": "s", "effective": "2013-06-14"}
    assert ("CONFLICTING_EVIDENCE", "N59") in reasons(phase_one(tmp_path, terms={"cessations": [record]}))


def test_phase_one_aborts_on_a_swap_record_on_a_trading_name_in_scope(tmp_path):
    record = {"security": "N59", "kind": "swap", "source": "s", "effective": "2013-06-14", "ratio": 1,
              "acquirer": "N58", "share_date": "2013-07-01"}
    assert ("CONFLICTING_EVIDENCE", "N59") in reasons(phase_one(tmp_path, terms={"cessations": [record]}))


# ---------- 3: the mark keeps the carried close ----------

def test_a_close_with_no_open_at_the_mark_is_carried_and_listed_with_date_and_age():
    m = build()
    m.rows["AAA"][S[T]] = replace(m.rows["AAA"][S[T]], open=0.0)
    result = run(m)
    assert result.carried_at_mark == [("AAA", S[T - 1])]
    assert {"date": S[T].isoformat(), "security": "AAA", "source_date": S[T - 1].isoformat(), "age_sessions": 1} in \
        report._side(simulator.Data(m), result)["carried_prices"]


# ---------- 4: the as-of date of a monthly list ----------

def load(tmp_path, **kw):
    root = write_archive(tmp_path / "a", **kw)
    return loader.load(root, universe_file(tmp_path, NAMES), WINDOW)


@pytest.mark.parametrize("ym,dated", [((2013, 4), date(2013, 4, 18)), ((2013, 4), date(2013, 4, 25)),
                                      ((2013, 5), date(2013, 5, 26))],
                         ids=["registered_april_list", "april_within_5_days", "may_5_days"])
def test_a_list_dated_close_enough_is_accepted(tmp_path, ym, dated):
    assert load(tmp_path, list_days={ym: dated}).members["point_in_time"]


@pytest.mark.parametrize("ym,dated", [((2013, 4), date(2013, 4, 17)), ((2013, 4), date(2013, 4, 19)),
                                      ((2013, 5), date(2013, 5, 25))], ids=["april_17", "april_19", "may_6_days"])
def test_a_list_dated_too_early_aborts(tmp_path, ym, dated):
    stops(Reason.LIST_SCHEMA, load, tmp_path, list_days={ym: dated})


# ---------- 5: a review record needs its source ----------

def gapped():
    series = closes()
    series["N59"] = {d: p / 2 if d >= date(2013, 6, 14) else p for d, p in series["N59"].items()}
    return series


REVIEW = {"symbol": "N59", "date": "2013-06-14", "result": "no_missing_action"}
SOURCE = {"files": [{"name": "PR140613.zip", "sha256": "a" * 64}], "finding": "no action found"}


def gap_reasons(tmp_path, review):
    got = phase_one(tmp_path, series=gapped(), terms={"reviews": [review]})
    return {reason for reason, symbol in reasons(got) if symbol == "N59"}


@pytest.mark.parametrize("broken", [{}, {"files": []}, {"finding": "no action found"}, {"files": SOURCE["files"]},
                                    {**SOURCE, "files": [{"name": "x"}]}, {**SOURCE, "files": [{"sha256": "a" * 64}]},
                                    {**SOURCE, "files": [{"name": "x", "sha256": "a"}]}, {**SOURCE, "files": []},
                                    {**SOURCE, "finding": "looked"}])
def test_a_review_without_its_source_does_not_clear_the_gap(tmp_path, broken):
    assert any(r.startswith("MISSING_ACTION") for r in gap_reasons(tmp_path, {**REVIEW, **broken}))


def test_a_sourced_review_clears_the_gap(tmp_path):
    got = phase_one(tmp_path, series=gapped(), terms={"reviews": [{**REVIEW, **SOURCE}]})
    assert got["status"] == "pass", got["problems"]


# ---------- 6: selling resumed shares before 63 sessions exist ----------

R = E1 - 14  # effective; trades again 8 sessions later, so 7 valid sessions up to the rank date of E1


def resumed_market():
    record = reduction(R, cash_at=R + 5, share_at=R + 6)
    m = build(lambda i: 100 if i <= R else None if i < R + 8 else 112.5, cessations=[note(R + 1), record])
    for d in S[R + 8:len(m.sessions)]:
        m.rows["AAA"][d] = replace(m.rows["AAA"][d], qty=500_000)
    return m


SHORT = (1_000_000 + 6 * 500_000) / 7


def adv(m, held=True):
    return simulator.Data(m).adv("AAA", S[E1 - 1], S[E1], held)


@pytest.mark.parametrize("sensitivity", [False, True])
def test_the_resumed_shares_are_sold_on_the_short_window_and_listed(sensitivity):
    m = resumed_market()
    result = run(m, COSTLY, last_close_exit=sensitivity)
    second = result.rebalances[1]
    assert second.trades["AAA"] < 0 and "AAA" not in second.holdings
    assert second.adv_short == (("AAA", 7),) and second.adv_fallbacks == ()
    assert report._side(simulator.Data(m), result)["adv_short"] == [
        {"date": S[E1].isoformat(), "security": "AAA", "sessions": 7}]


def test_the_short_window_is_the_mean_volume_since_the_effective_date():
    assert adv(resumed_market()) == pytest.approx(SHORT)


def test_a_buy_still_needs_a_full_window():
    stops(Reason.NO_ADV, adv, resumed_market(), False)


def test_no_session_since_the_effective_date_aborts():
    m = resumed_market()
    for d in S[R:E1]:
        m.rows["AAA"].pop(d, None)
    stops(Reason.NO_ADV, adv, m)


def test_one_session_since_the_effective_date_is_enough():
    m = resumed_market()
    for d in S[R + 1:E1]:
        m.rows["AAA"].pop(d, None)
    assert adv(m) == pytest.approx(1_000_000)


def test_63_sessions_without_a_complete_window_abort():
    m = resumed_market()
    del m.rows["AAA"][S[R + 40]]
    for d in S[R + 1:R + 8]:
        m.rows["AAA"].pop(d, None)
    rank = R + 8 + 62  # the sessions from R + 8 less one, plus the effective date itself: 62 + 1
    m.members[S[rank]] = m.members[ENDS[13]]
    stops(Reason.NO_ADV, simulator.Data(m).adv, "AAA", S[rank], S[rank + 1], True)


def test_the_short_window_is_in_execution_day_share_units():
    m = resumed_market()
    split = Action("AAA", Kind.SPLIT, S[R + 11], "c", old_shares=1, new_shares=5)
    for d in S[R + 11:len(m.sessions)]:
        m.rows["AAA"][d] = replace(m.rows["AAA"][d], open=22.5, close=22.5, prevclose=22.5)
    m.rows["AAA"][S[R + 11]] = replace(m.rows["AAA"][S[R + 11]], prevclose=112.5)
    m = replace(m, actions={"AAA": [split]})
    # R, then R+8..R+10 before the split (x5), then R+11..R+13 after it
    assert adv(m) == pytest.approx((5 * (1_000_000 + 3 * 500_000) + 3 * 500_000) / 7)


# ---------- 7: a negative target budget, and no trade step raises equity ----------

def book_with(m, **values):
    """A book holding the given rupee values at a price of 100."""
    book = simulator._Book(simulator.Data(m), 0.0)
    book.holdings = {name: v / 100 for name, v in values.items()}
    return book


def trade(book, basket):
    cm = CostModel(k_impact=COSTLY.k_impact, brokerage_per_trade=0.0, stt_rate=COSTLY.stt_rate)
    return book.trade(ENDS[13], S[E0], basket, cm, COSTLY, False)


def test_frozen_value_just_under_the_cap_leaves_a_negative_budget_and_aborts():
    m = build(absent(E0))
    book = book_with(m, AAA=9_949_950, BBB=50_050)  # L = 0.995 E - 50; selling BBB costs more than 50
    stops(Reason.LOCKED_ABOVE_TARGET, trade, book, ["CCC"])


def raising(step):
    def wrapped(state, *args, **kw):
        out, info = step(state, *args, **kw)
        return {**out, "cash": out["cash"] + 1.0}, {**info, "costs": 0.0}
    return wrapped


def test_a_rebalance_step_that_raises_equity_aborts(monkeypatch):
    monkeypatch.setattr(simulator, "_rebalance_step", raising(simulator._rebalance_step))
    stops(Reason.INVESTED_GATE, run, build())  # no costs, so one rupee more is equity from nowhere


def test_a_sell_only_step_that_raises_equity_aborts(monkeypatch):
    monkeypatch.setattr(simulator, "_sell_only", raising(simulator._sell_only))
    m = build(absent(E0, E0 + 1), others={"CCC": absent(E0, E0 + 1)})  # AAA frozen, BBB sold, CCC has no open
    book = book_with(m, AAA=9_930_000, BBB=70_000)
    problem = stops(Reason.INVESTED_GATE, book.trade, ENDS[13], S[E0], ["CCC"],
                    CostModel(k_impact=0, brokerage_per_trade=0.0, stt_rate=0), FREE, False)
    assert "raised equity" in problem.detail


# ---------- 8: cash counts; reduction shares with no valid close are 0 ----------

E = E2 + 3  # between the last execution and the mark


def marked(price, record, at):
    result = run(build(price, cessations=[note(at + 1), record]))
    last = result.rebalances[2]
    return result.returns[2] * last.equity, result


@pytest.mark.parametrize("stop", [E + 1, E], ids=["closes_on_the_effective_date", "no_close_from_it"])
def test_shares_with_no_later_close_count_nothing_and_the_cash_counts(stop):
    change, result = marked(absent(stop), reduction(E, 0.5, share_at=T + 5, cash_at=T + 5), E)
    held = result.rebalances[2].holdings["AAA"]
    assert change == pytest.approx(held * (10 - 100))


def test_new_shares_that_trade_only_after_the_mark_are_valued_at_that_close():
    later = lambda i: 100 if i <= E else None if i < T + 4 else 60
    change, result = marked(later, reduction(E, 0.5, share_at=T + 3, cash_at=T + 3), E)
    assert change == pytest.approx(result.rebalances[2].holdings["AAA"] * (0.5 * 60 + 10 - 100))


@pytest.mark.parametrize("back,share_value", [(None, 0), (T + 4, 30)], ids=["never", "after_the_mark"])
def test_a_booked_claim_not_delivered_by_the_mark_follows_the_same_rule(back, share_value):
    at = E2 - 10
    price = absent(at + 1) if back is None else lambda i: 100 if i <= at else None if i < back else 60
    change, result = marked(price, reduction(at, 0.5, cash_at=at + 2, share_at=T + 5), at)
    held = result.rebalances[1].holdings["AAA"]
    assert result.rebalances[2].claims == pytest.approx(held * 50)  # booked at the execution, A4 §9
    assert change == pytest.approx(held * (share_value - 50))


def test_a_claim_keeps_its_value_if_the_name_traded_again_before_the_mark():
    at = E2 - 10
    price = lambda i: 100 if i <= at else 60 if i == E2 + 3 else None
    change, _ = marked(price, reduction(at, 0.5, cash_at=at + 2, share_at=T + 5), at)
    assert change == pytest.approx(0, abs=1e-6)


# ---------- 9: the ledger record is enough for a cash reduction ----------

LEDGER = {"security": "N59", "kind": "reduction", "source": "s", "effective": "2013-06-14", "ratio": 0.8,
          "cash_per_share": 10, "cash_date": "2013-06-24", "share_date": "2013-06-20"}
TYPED = {"symbol": "N59", "kind": "capital_reduction", "ex_date": "2013-06-14", "source": "s", "old_shares": 10,
         "new_shares": 8, "with_cash": True}
ROW = [("N59", "Capital Reduction", date(2013, 6, 14))]


@pytest.mark.parametrize("actions", [[], [TYPED]], ids=["ledger_only", "agreeing_typed_record"])
def test_a_ledger_cash_reduction_on_a_trading_name_needs_no_typed_record(tmp_path, actions):
    got = phase_one(tmp_path, terms={"cessations": [LEDGER], "actions": actions}, export_rows=ROW)
    assert got["status"] == "pass", got["problems"][:3]


@pytest.mark.parametrize("wrong", [{"new_shares": 5}, {"with_cash": False}], ids=["ratio", "no_cash"])
def test_a_typed_record_that_disagrees_with_the_ledger_aborts(tmp_path, wrong):
    got = phase_one(tmp_path, terms={"cessations": [LEDGER], "actions": [{**TYPED, **wrong}]}, export_rows=ROW)
    assert ("CONFLICTING_EVIDENCE", "N59") in reasons(got)


def test_an_agreeing_typed_record_changes_nothing():
    typed = Action("AAA", Kind.REDUCTION, S[X], "c", old_shares=10, new_shares=8, with_cash=True)
    ledger = cash_cut(E1 + 12)
    both = replace(ledger, actions={"AAA": [typed]})
    assert simulator.action_records(both)["AAA"] == []
    assert run(both, COSTLY) == run(ledger, COSTLY)


# ---------- 10: the wording of RESULT.md ----------

def test_result_md_calls_membership_a_retrospective_reconstruction(finished):  # noqa: F811
    assert "a retrospective reconstruction of effective membership" in finished[1]


# ---------- 11: two holders of one symbol ----------

class TwoHolders:
    """AAA was company "old" and is company "new"; the date resolves it to "new"."""

    def __call__(self, symbol, on):
        return "new"

    def displaced(self, symbol, on):
        return True

    def holders(self, symbol):
        return {"old", "new"}


def mapped(company, names):
    listed = [ml.MonthlyList(date(2013, 4, 30), frozenset({"AAA"}), named=frozenset({(holder, name)}))
              for holder, name in names.items()]

    class Lookup(TwoHolders):
        def __call__(self, symbol, on):
            return symbol if symbol in names else "new"

    row = {"symbol": "AAA", "company": company, "purpose": "p", "ex_date": date(2013, 6, 3)}
    rows, problems, _ = ac.map_action_rows([row], Lookup(), listed, idn.SymbolChanges([]))
    return [r["security"] for r in rows], [(p.reason, p.symbol) for p in problems]


def test_the_company_name_picks_the_other_holder():
    assert mapped("Old Co Limited", {"old": "Old Co Ltd.", "new": "New Co Ltd."}) == (["old"], [])


def test_a_company_name_two_holders_share_is_no_match():
    assert mapped("Co Ltd.", {"old": "Co Ltd.", "new": "Co Ltd."}) == ([], [(Reason.UNMATCHED_SYMBOL, "AAA")] * 2)  # one each (A12, 4)


def test_a_pdf_list_names_a_holder_whose_row_ends_in_an_industry():
    lines = ["Constituents of CNX 500", "April 18, 2013"]
    lines += [f"S{i:03d} Company {i} Ltd. CEMENT 1.00 0.20" for i in range(500)]
    assert ("S007", "Company 7 Ltd.") in ml.parse_pdf_lines(lines).named


def test_an_adv_short_entry_is_reported_under_its_symbol(checked, tmp_path, monkeypatch):  # noqa: F811
    side = report._side

    def with_entry(data, result):
        out = side(data, result)
        out["adv_short"] = [{"date": "2013-06-03", "security": "INEN59", "sessions": 7}]
        return out

    monkeypatch.setattr(report, "_side", with_entry)
    result = run_phase_two(checked, tmp_path / "out", yahoo=yahoo(tmp_path), expected_yahoo_rows=None)
    assert result["arms"]["point_in_time"]["basket"]["adv_short"][0]["security"] == "N59"


# ---------- the four rules that had no test ----------

def test_a_month_end_with_no_later_session_is_skipped():
    m = build()
    m.members[m.sessions[-1]] = m.members[ENDS[13]]
    assert [rank for rank, _ in simulator.schedule(simulator.Data(m))] == [ENDS[13], ENDS[14], ENDS[15]]


@pytest.mark.parametrize("notional,sold", [(0.5e-9, False), (2e-9, True)])
def test_a_sale_below_the_dust_share_of_equity_is_not_made(notional, sold):
    equity = 1e7
    state = {"cash": 0.0, "holdings": {"AAA": notional * equity / 100}}
    cm = CostModel(k_impact=0, brokerage_per_trade=0.0, stt_rate=0)
    out, _ = simulator._sell_only(state, {"AAA": 100.0}, {"AAA": 1e9}, equity, cm, 0)
    assert ("AAA" not in out["holdings"]) is sold


def test_tied_signals_are_ordered_by_the_symbol_of_the_rank_date():
    ends = month_ends(S)
    rows = {"2": bars("AAA", flat), "1": bars("BBB", flat)}  # ids in the opposite order to the symbols
    m = Market(S, rows, {}, {ends[13]: frozenset(rows)}, S[-1])
    assert simulator.Data(m).eligible(ends[13])[1] == ["2", "1"]
