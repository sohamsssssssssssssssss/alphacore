"""One or more tests per Amendment 4 decision, on the small hand-made market of test_holding_rules."""
from dataclasses import replace

import pytest

from experiments.pit import actions as ac
from experiments.pit import loader, report, runner, simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.actions import Action, Kind

from .archive_helpers import NAMES, WINDOW, universe_file, write_archive
from .market_helpers import bars
from .test_holding_rules import (COSTLY, E0, E1, E2, FREE, S, T, X, _no_open, aborts, absent, act, build, cash,
                                 flat, flat_equity, gone, note, reduction, run, step, swap, Cessation)
from .test_runner import phase_one, repo  # noqa: F401  (fixture)


def acq(price=200, **extra):
    return {"ACQ": lambda i: price, **extra}


def with_acquirer(m, *actions):
    return replace(m, actions={**m.actions, "ACQ": list(actions)})


def acq_action(kind, i, **kw):
    return Action("ACQ", kind, S[i], "c", **kw)


# 1 ------------------------------------------------------------------------------------------------
def test_sensitivity_values_a_name_first_dark_at_the_mark_at_its_last_close_without_costs():
    m = build(absent(E2 + 3), cessations=[note(E2 + 3)])
    sensitivity = run(m, COSTLY, last_close_exit=True)
    assert sensitivity.terminal_equity == pytest.approx(sensitivity.rebalances[-1].equity, rel=1e-12)
    assert run(m, COSTLY).terminal_equity < sensitivity.terminal_equity  # the primary run writes it to 0


# 2 ------------------------------------------------------------------------------------------------
def test_frozen_value_above_995_aborts_as_a_gate_not_as_unsettled():
    from .test_holding_rules import ENDS, NAMES as SIX, market
    up = lambda i: None if i >= E1 - 2 else (110 if i >= E0 + 3 else 100)
    m = market({**{n: up for n in SIX}, "NEW": flat}, [13, 14, 15], n=T + 40,
               cessations={n: [Cessation(n, "suspension", "c", effective=S[E1 - 2])] for n in SIX})
    m.members[ENDS[13]] = m.members[ENDS[13]] - {"NEW"}
    aborts(Reason.LOCKED_ABOVE_TARGET, m, replace(FREE, min_eligible=1), detail="99.5%")


# 3, 4, 7 ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("dark", [(E1 - 3, E2 + 3), (E0 + 1, E2 + 1)], ids=["two executions", "name-month"])
def test_a_sensitivity_run_needs_no_suspension_source(dark):
    m = build(absent(*dark))
    aborts(Reason.CARRY_UNDOCUMENTED, m)
    assert run(m, last_close_exit=True).rebalances


def test_a_source_in_effect_at_the_second_carried_execution_is_enough_and_changes_no_trade():
    early, late = (run(build(absent(E0 + 3, E2 + 5), cessations=[note(i)]), COSTLY) for i in (E0 + 3, E1 + 2))
    assert early.rebalances == late.rebalances


def test_a_source_starting_after_the_second_execution_is_not_enough():
    aborts(Reason.CARRY_UNDOCUMENTED, build(absent(E0 + 3, E2 + 5), cessations=[note(E2 + 1)]))


def test_a_suspension_lifted_by_later_trading_is_not_in_effect():
    aborts(Reason.CARRY_UNDOCUMENTED, build(absent(E0 + 3, E2 + 5), cessations=[note(E0 - 20)]))


def test_a_name_month_includes_its_opening_execution_and_excludes_its_closing_one():
    aborts(Reason.CARRY_UNDOCUMENTED, build(absent(E1, E2)))             # only the closing execution trades
    assert run(build(absent(E1 + 1, E2))).rebalances                     # only the opening execution trades
    assert run(build(absent(E1, E2), cessations=[note(E1)])).rebalances


def test_a_source_inside_a_name_month_with_no_second_carry_stays_unsettled():
    aborts(Reason.UNSETTLED_RULE, build(absent(E0 + 3, E2), cessations=[note(E1 + 2)]), detail="inside the name-month")


# 5, 6 ---------------------------------------------------------------------------------------------
def test_missed_opens_with_trading_need_no_source():
    assert run(_no_open(E1, E2)).rebalances
    m = build(absent(E1 + 1, E2 + 5))                                    # trades only on the first carried day
    r = m.rows["AAA"][S[E1]]
    m.rows["AAA"][S[E1]] = replace(r, open=0.0)
    assert "AAA" not in run(m).rebalances[2].trades


def test_the_terminal_mark_is_not_a_scheduled_execution():
    assert run(build(lambda i: None if i in (E2, T) else 100)).rebalances


# 8a, 9 --------------------------------------------------------------------------------------------
def test_a_swap_effective_on_an_execution_day_is_applied_after_that_open():
    m = gone(swap(E1, E2 + 5, ratio=0.5), others=acq())
    result = run(m)
    first, second, third = result.rebalances
    assert "AAA" in second.holdings and "AAA" not in second.trades and second.claims == 0
    assert "AAA" not in third.holdings and third.claims == pytest.approx(first.holdings["AAA"] * 100)
    flat_equity(result)


def test_shares_plus_cash_are_two_claims_and_neither_is_taken_at_the_effective_open():
    record = replace(swap(E1, E2 + 5, ratio=0.5), cash_per_share=10, cash_date=S[E2 + 5])
    result = run(gone(record, others=acq()))
    first, second, third = result.rebalances
    assert second.claims == 0
    assert third.claims == pytest.approx(first.holdings["AAA"] * (100 + 10))


# 8b -----------------------------------------------------------------------------------------------
def test_an_acquirer_without_a_close_on_the_effective_date_is_valued_at_its_next_one():
    price = absent(E0 + 9, E0 + 11, step(E0 + 11, 220, 200))
    result = run(gone(swap(E0 + 9, E2 - 3, ratio=0.5), others={"ACQ": price}))
    first, second = result.rebalances[:2]
    assert second.claims == pytest.approx(first.holdings["AAA"] * 0.5 * 220)


def test_no_acquirer_close_within_five_sessions_aborts():
    aborts(Reason.NO_ACQUIRER_CLOSE, gone(swap(E0 + 9, E2 - 3), others={"ACQ": absent(E0 + 9, E0 + 15)}))


def test_a_substitute_close_not_yet_known_at_the_execution_stays_unsettled():
    m = gone(swap(E1 - 2, E1 + 5), others={"ACQ": absent(E1 - 2, E1 + 1)})
    aborts(Reason.UNSETTLED_RULE, m, detail="not yet known")


def test_an_acquirer_split_before_the_substitute_close_multiplies_the_claimed_shares():
    price = absent(E0 + 9, E0 + 11, step(E0 + 10, 100, 200))
    m = with_acquirer(gone(swap(E0 + 9, E2 - 3, ratio=0.5), others={"ACQ": price}),
                      acq_action(Kind.SPLIT, E0 + 10, old_shares=1, new_shares=2))
    result = run(m)
    assert result.rebalances[1].claims == pytest.approx(result.rebalances[0].holdings["AAA"] * 0.5 * 2 * 100)
    flat_equity(result)


# 8c -----------------------------------------------------------------------------------------------
def test_an_acquirer_split_before_delivery_multiplies_the_shares_and_keeps_the_claim_value():
    m = with_acquirer(gone(swap(E0 + 9, E1 + 5, ratio=0.5), others={"ACQ": step(E1 - 2, 100, 200)}),
                      acq_action(Kind.SPLIT, E1 - 2, old_shares=1, new_shares=2))
    result = run(m)
    first, second = result.rebalances[:2]
    assert second.claims == pytest.approx(first.holdings["AAA"] * 0.5 * 200)
    flat_equity(result)
    assert simulator.walk(simulator.Data(m), FREE).uncredited == []


def test_an_acquirer_dividend_before_delivery_is_not_credited_and_is_listed():
    m = with_acquirer(gone(swap(E0 + 9, E1 + 5, ratio=0.5), others={"ACQ": step(E1 - 2, 190, 200)}),
                      acq_action(Kind.DIVIDEND, E1 - 2, amount=10))
    result = run(m)
    assert result.returns[1] < 0 and result.returns[0] == pytest.approx(0, abs=1e-12)
    assert simulator.walk(simulator.Data(m), FREE).uncredited == [
        {"security": "ACQ", "swapped_from": "AAA", "date": S[E1 - 2].isoformat()}]


# 9: capital reduction with cash --------------------------------------------------------------------
def cash_reduction(**kw):
    terms = dict(ratio=0.5, cash_per_share=10, cash_date=S[E1 + 3], share_date=S[E2 - 3])
    return reduction(terms.pop("ratio"), **{**terms, **kw})


def reduced(**kw):
    return build(absent(E0 + 10, E2 + 5), cessations=[note(E0 + 10), cash_reduction(**kw)])


def test_a_reduction_with_cash_delivers_new_shares_and_cash_once():
    result = run(reduced())
    first, second, third = result.rebalances
    held = first.holdings["AAA"]
    assert second.claims == pytest.approx(held * (0.5 * 100 + 10))
    assert third.claims == 0 and third.holdings["AAA"] == pytest.approx(0.5 * held)


def test_a_reduction_with_cash_without_a_share_date_is_missing_terms():
    aborts(Reason.MISSING_TERMS, reduced(share_date=None))


def test_a_reduction_with_cash_on_a_trading_name_stays_unsettled():
    aborts(Reason.UNSETTLED_RULE, build(cessations=[cash_reduction()]), detail="trades")


def test_a_reduction_with_cash_also_typed_as_a_plain_reduction_is_conflicting():
    m = replace(reduced(), actions={"AAA": [act(Kind.REDUCTION, E0 + 9, old_shares=2, new_shares=1)]})
    aborts(Reason.CONFLICTING_EVIDENCE, m, detail="with cash")


# 10 -----------------------------------------------------------------------------------------------
def test_consideration_effective_by_the_data_end_counts_even_if_paid_later():
    from datetime import date
    start = E2 - 5
    record = replace(cash(T + 5, T + 6, per_share=130), cash_date=date(2030, 1, 1))
    result = run(build(absent(start), cessations=[note(start), record]))
    assert result.returns[2] == pytest.approx(result.rebalances[2].holdings["AAA"] * 30 / result.rebalances[2].equity)


# 11 -----------------------------------------------------------------------------------------------
def only_new_without_open():
    from .test_holding_rules import ENDS
    m = build(others={"NEW": flat})
    m.members[ENDS[13]] = m.members[ENDS[13]] - {"NEW"}
    m.members[ENDS[14]] = frozenset({"NEW"})
    m.rows["NEW"][S[E1]] = replace(m.rows["NEW"][S[E1]], open=0.0)
    return m


def test_non_targets_are_sold_even_if_no_target_can_be_traded(monkeypatch):
    aborts(Reason.INVESTED_GATE, only_new_without_open(), replace(FREE, min_eligible=1))
    monkeypatch.setattr(simulator, "GATE_INVESTED", (0.0, 1.0))
    second = run(only_new_without_open(), replace(COSTLY, min_eligible=1)).rebalances[1]
    assert second.dropped == ("NEW",) and second.holdings == {} and len(second.trades) == 6
    assert second.costs > 0 and second.cash == pytest.approx(second.equity)


# 12 -----------------------------------------------------------------------------------------------
def test_contributions_are_annualised_mean_monthly_net_returns():
    m = build(step(E1 + 3, 130))
    arm = report.run_arm(simulator.Data(m), replace(COSTLY, top_divisor=2))
    months = arm["monthly"]
    basket = 12 * sum(x["basket_net"] for x in months) / len(months)
    benchmark = 12 * sum(x["benchmark_net"] for x in months) / len(months)
    assert arm["contributions"] == pytest.approx(
        {"basket": basket, "benchmark": benchmark, "difference": basket - benchmark})


# capital reductions within 60 days -----------------------------------------------------------------
def reductions(**kw):
    second = Action("AAA", Kind.REDUCTION, S[X + 10], "c", old_shares=2, new_shares=1, **kw)
    return build(absent(X - 2, E1 + 5), [second], [note(X - 2), reduction(0.5, X)])


def test_two_reductions_within_60_days_are_not_merged():
    assert [p.reason for p in simulator.security_events(reductions(), "AAA").problems] == [Reason.MOVED_EX_DATE] * 2


def test_two_reductions_with_evidence_of_separate_events_both_apply():
    got = simulator.security_events(reductions(separate_evidence="s"), "AAA")
    assert got.problems == [] and [e.g for e in got.events] == [2.0, 2.0]


def test_a_dated_revision_replaces_the_ledger_reduction():
    got = simulator.security_events(reductions(revises=S[X], announced=S[X - 5], established_by="circular"), "AAA")
    assert got.problems == [] and [(e.effective, e.g) for e in got.events] == [(S[X + 10], 2.0)]


def test_two_reductions_with_different_ratios_and_no_evidence_abort():
    m = build(absent(X - 2, E1 + 5), [act(Kind.REDUCTION, X + 10, old_shares=4, new_shares=1)],
              [note(X - 2), reduction(0.5, X)])
    assert [p.reason for p in simulator.security_events(m, "AAA").problems] == [Reason.MOVED_EX_DATE] * 2
    assert loader.revision_warnings(simulator.action_records(m)) == [
        ("AAA", "capital_reduction", S[X], S[X + 10])]


# no-effect records ---------------------------------------------------------------------------------
def test_every_dropped_no_effect_record_is_logged():
    m = build(step(X, 96), [act(Kind.DIVIDEND, X, amount=4), act(Kind.NO_EFFECT, X),
                            act(Kind.NO_EFFECT, X + 5), act(Kind.NO_EFFECT, X + 5, component="x")])
    got = simulator.security_events(m, "AAA")
    assert [x["ex_date"].isoformat() for x in got.idle] == [S[X].isoformat(), S[X + 5].isoformat()]


# export rows by type -------------------------------------------------------------------------------
@pytest.mark.parametrize("purpose,kinds", [
    ("Annual General Meeting", ["no_effect_scheme"]),
    ("Interest Payment", ["no_effect_scheme"]),
    ("Annual General Meeting/Dividend - Rs 5/- Per Share", ["dividend"]),
    ("Interim Dividend - Rs.2 Per Share And Special Dividend - Rs 3 Per Share", ["dividend", "dividend"]),
    ("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Re 1/- Per Share", ["split"]),
    ("Bonus 1:1", ["bonus"]), ("Rights 1:4 @ Premium Rs 100/-", ["rights"]), ("Demerger", ["demerger"]),
    ("Scheme Of Arrangement - Demerger", ["demerger"]), ("Consolidation Of Shares", ["split"]),
    ("Capital Reduction", ["capital_reduction"]),
    ("Scheme Of Arrangement", None), ("Amalgamation", None), ("Distribution", None),
    ("Dividend/Something Else", None), ("Bonus Debentures", None), ("", None),
    ("Annual General Meeting - Scheme Of Arrangement", None), ("Bonus Split", None),
])
def test_purpose_types(purpose, kinds):
    got = ac.purpose_kinds(purpose)
    assert got is None if kinds is None else sorted(k.value for k in got) == kinds


DAY = "2013-06-03"


def typed(kind, **kw):
    return {"symbol": "N00", "kind": kind, "ex_date": DAY, "source": "c", **kw}


@pytest.mark.parametrize("purpose,records,reason", [
    ("Bonus 1:1", [typed("no_effect_scheme")], "ACTION_TYPE_MISMATCH"),
    ("Scheme Of Arrangement", [typed("no_effect_scheme")], "UNREADABLE_PURPOSE"),
    ("Scheme Of Arrangement", [], "UNREADABLE_PURPOSE"),
    ("Annual General Meeting", [], "MISSING_TERMS"),
])
def test_export_rows_match_typed_records_by_type(tmp_path, repo, purpose, records, reason):  # noqa: F811
    from datetime import date
    got = phase_one(tmp_path, repo, export_rows=[("N00", purpose, date(2013, 6, 3))], terms={"actions": records})
    assert got["status"] == "fail" and reason in {p["reason"] for p in got["problems"]}, got["problems"]


def test_phase_one_lists_dropped_no_effect_records(tmp_path, repo):  # noqa: F811
    got = phase_one(tmp_path, repo, terms={"actions": [typed("no_effect_scheme"), typed("no_effect_scheme")]})
    assert got["status"] == "pass"
    assert got["dropped_no_effect"] == [{"symbol": "N00", "ex_date": DAY}]
    assert got["uncredited_acquirer_events"] == []


# hashed bytes --------------------------------------------------------------------------------------
def test_the_parsed_bytes_are_the_hashed_bytes_even_if_a_file_changes_during_the_load(tmp_path, monkeypatch):
    root = write_archive(tmp_path / "a")
    universe = universe_file(tmp_path, NAMES)
    before = loader.load(root, universe, WINDOW)
    read = loader.Archive.read

    def read_then_change(self, path):
        data = read(self, path)
        (self.root / path).write_bytes(b"changed during the load")
        return data

    monkeypatch.setattr(loader.Archive, "read", read_then_change)
    after = loader.load(root, universe, WINDOW)
    assert (after.input_hash, after.members, after.rows, after.problems) == (
        before.input_hash, before.members, before.rows, before.problems)


def test_a_name_replaced_before_the_next_execution_has_no_second_carry():
    m = build(absent(E0 + 3), cessations=[note(E1 + 2), cash(E1 + 9, E2 + 5)])
    aborts(Reason.UNSETTLED_RULE, m, detail="inside the name-month")


def test_a_name_trading_after_a_deferred_swap_is_conflicting():
    m = build(absent(E0 + 5, E2 - 3), cessations=[note(E0 + 5), swap(E1, E2 + 5)], others=acq())
    aborts(Reason.CONFLICTING_EVIDENCE, m, detail="trades after its consideration")


def test_an_old_reduction_with_cash_is_not_applied_to_a_later_holding():
    old = reduction(0.5, E0 - 20, cash_per_share=10, cash_date=S[E0], share_date=S[E0])
    result = run(build(absent(E2 - 5), cessations=[note(E2 - 5), old]))
    second, third = result.rebalances[1:]
    assert third.claims == 0 and third.holdings["AAA"] == pytest.approx(second.holdings["AAA"])


def test_phase_one_fails_and_warns_about_a_ledger_reduction_near_a_typed_one(tmp_path, repo):  # noqa: F811
    ledger = {"security": "N05", "kind": "reduction", "source": "c", "effective": "2013-06-03", "ratio": 0.5}
    action = {"symbol": "N05", "kind": "capital_reduction", "ex_date": "2013-06-20", "old_shares": 4,
              "new_shares": 1, "source": "c"}
    got = phase_one(tmp_path, repo, terms={"cessations": [ledger], "actions": [action]})
    assert got["revision_warnings"] == [{"symbol": "N05", "kind": "capital_reduction",
                                         "ex_dates": ["2013-06-03", "2013-06-20"]}]
    assert got["status"] == "fail" and "MOVED_EX_DATE" in {p["reason"] for p in got["problems"]}


def test_the_symbol_on_a_date_follows_a_rename(tmp_path):
    from datetime import date

    from .archive_helpers import DAYS, closes
    renamed = date(2013, 6, 3)
    series = closes()
    old = series.pop("N00")
    series["N00"] = {d: p for d, p in old.items() if d < renamed}
    series["M00"] = {d: p for d, p in old.items() if d >= renamed}
    root = write_archive(tmp_path / "a", series=series, isins={"N00": "INEX", "M00": "INEX"},
                         changes="N00,N00,M00,03-JUN-2013\n")
    loaded = loader.load(root, universe_file(tmp_path, NAMES), WINDOW)
    before, after = DAYS[DAYS.index(renamed) - 1], DAYS[-1]
    assert (loaded.symbol("INEX", before), loaded.symbol("INEX", renamed), loaded.symbol("INEX", after),
            loaded.symbol("INEX")) == ("N00", "M00", "M00", "M00")


@pytest.mark.parametrize("price,other", [
    (step(E0 - 20, 200), reduction(0.5, E0 - 20)),  # two old shares become one, so the price doubles
    (flat, reduction(0.5, E0 - 20, cash_per_share=10, cash_date=S[E1 + 3], share_date=S[E2 - 3])),
], ids=["plain ledger reduction", "second with cash"])
def test_a_reduction_with_cash_near_another_ledger_reduction_is_conflicting(price, other):
    m = build(absent(E0 + 10, E2 + 5, price), cessations=[note(E0 + 10), cash_reduction(), other])
    aborts(Reason.CONFLICTING_EVIDENCE, m, detail="within 60 days")


def test_acquirer_events_are_listed_for_a_swap_that_takes_effect_after_the_last_execution():
    m = build(absent(E2 + 1), cessations=[note(E2 + 1), swap(E2 + 3, E2 + 6, ratio=0.5)], others=acq())
    m = with_acquirer(m, acq_action(Kind.DIVIDEND, E2 + 4, amount=10))
    assert simulator.walk(simulator.Data(m), FREE).uncredited == [
        {"security": "ACQ", "swapped_from": "AAA", "date": S[E2 + 4].isoformat()}]
