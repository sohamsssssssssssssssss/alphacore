"""The nine findings of the final review at 69d08ee. Synthetic data only."""
import hashlib
import json
import os
import random
import subprocess
import sys
from functools import partial
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from experiments.pit import loader, report, runner, simulator
from experiments.pit.aborts import PitAbort, Problem, Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.bhavcopy import Row
from experiments.pit.inputs import Cessation, Config, Market
from engines.cost_model import CostModel

from . import random_market
from .archive_helpers import DAYS, FILLER, MONTHS, NAMES, WINDOW, closes, universe_file, write_archive
from .market_helpers import S as S_, market, month_ends
from .random_market import EXEC, S
from .test_amendment_4 import cash_reduction
from .test_amendment_5 import DAY, DIK, cash_record, loaded, stopping
from .test_holding_rules import E1, E2, FREE, absent, build, note
from .test_runner import declare, repo, yahoo  # noqa: F401

# undated terms with later share events need a confirmation (A9 §9); these are on the effective-date basis
Cessation = partial(Cessation, basis_confirmed="synthetic terms")

BASKET = Config(min_eligible=5, top_divisor=3)


# ---------- 1: nothing later than a decision date may change it ----------

def walk_to(market, config, last):
    """[(day, eligible, order, Rebalance)] up to `last`, stepping the book as simulate does, without the
    whole-window walk, so data missing after `last` cannot stop it."""
    data = simulator.Data(market)
    cm = CostModel(k_impact=config.k_impact, brokerage_per_trade=0.0, stt_rate=config.stt_rate)
    book, out = simulator._Book(data, config.budget), []
    for rank, day in simulator.schedule(data):
        if day > last:
            break
        try:
            eligible, order = data.eligible(rank)
            if len(eligible) < config.min_eligible:
                continue
            book.advance(day, consider=True)
            basket = sorted(order[:len(order) // config.top_divisor])
            out.append((day, eligible, order, book.trade(rank, day, basket, cm, config, False)))
        except PitAbort as exc:
            out.append((day, "abort", sorted((p.reason.value, p.symbol) for p in exc.problems)))
            break
    return out


def known(record, last):
    """Was this ledger record known by `last`? (effective, announced or suspended by then)"""
    return any(d and d <= last for d in (record.effective, record.announced, record.suspended))


def after_cut(market, last, seed):
    """The same market with every input dated after `last` removed or replaced by random ones."""
    rng = random.Random(seed)
    rows = {}
    for s, by_day in market.rows.items():
        kept = {d: r for d, r in by_day.items() if d <= last}
        for d in market.sessions:
            if d > last and rng.random() < 0.6:
                p = round(rng.uniform(5, 900), 2)
                kept[d] = Row(s, "EQ", p, p, p, rng.choice([1_000, 900_000]), f"ISIN-{s}")
        rows[s] = kept
    actions = {s: [a for a in v if a.ex_date <= last] for s, v in market.actions.items()}
    cessations = {s: [c for c in v if known(c, last)] for s, v in market.cessations.items()}
    reviews = {k: v for k, v in market.reviews.items() if k[1] <= last}
    names = sorted(market.rows)
    members = {r: m if r <= last else frozenset(rng.sample(names, len(names) // 2))
               for r, m in market.members.items()}
    return replace(market, rows=rows, actions=actions, cessations=cessations, reviews=reviews, members=members)


def with_cash_reduction(market, name, x, gap, factor=0.9, ratio=0.8):
    """`name` trades on session x (the effective date, ex price), then is dark until x + gap."""
    rows, price = {}, None
    for i, day in enumerate(S):
        row = market.rows[name].get(day)
        if row is None or x < i < x + gap:
            continue
        if i >= x:
            row = replace(row, open=round(row.open * factor, 2), close=round(row.close * factor, 2))
        rows[day] = replace(row, prevclose=price or row.prevclose)
        price = row.close
    record = Cessation(name, "reduction", "order", effective=S[x], ratio=ratio, cash_per_share=10,
                       cash_date=S[x + gap], share_date=S[x + gap],
                       basis_confirmed="synthetic terms, on the effective-date basis")  # A9 §9
    note = Cessation(name, "suspension", "circular", effective=S[x + 1])
    return replace(market, rows={**market.rows, name: rows},
                   cessations={**market.cessations, name: [note, record]})


# a forced effective date, relative to an execution; 0 is on it (Amendment 8), weighted so that it is often reached
OFFSETS = [-8, -7, -6, -5, -5, 0, 0, 1, 2, 3]


def plain_names(market, tags):
    """Names with no action, record or tagged feature: free to take a forced cash reduction."""
    busy = {s for _, s, _ in tags} | set(market.actions) | set(market.cessations)
    return sorted(s for s in market.rows if s not in busy and not s.startswith("ACQ"))


def resumption_market(x, gap, seed=0, count=6):
    """Six forced cash reductions, so that the basket and the benchmark hold some of them."""
    market, tags = random_market.make(seed)
    for name in plain_names(market, tags)[:count]:
        market = with_cash_reduction(market, name, x, gap)
    return market


@pytest.mark.parametrize("gap", [2, 6])
@pytest.mark.parametrize("before", [5, 8], ids=["five sessions before", "eight sessions before"])  # decided (A8)
def test_a_later_resumption_changes_no_earlier_holding(gap, before):
    k = 2
    x = EXEC[k] - before  # x trades; the execution finds the name dark
    last = S[EXEC[k]]
    def made(back):  # without S04, whose own reduction in the random market is undecided at an execution (A8)
        m = resumption_market(x, back)
        return replace(m, members={d: v - {"S04"} for d, v in m.members.items()})

    never = made(60)
    resumed = made(max(gap, before + 1))  # identical through the execution
    for config in (BASKET, Config(min_eligible=5, top_divisor=1)):
        want = walk_to(never, config, last)
        assert len(want) == k + 1 and all(t[1] != "abort" for t in want)
        assert walk_to(resumed, config, last) == want


@pytest.mark.parametrize("seed", range(60))
def test_data_after_an_execution_changes_nothing_up_to_it(seed):
    rng = random.Random(seed)
    market, tags = random_market.make(seed)
    for name in plain_names(market, tags)[:5]:
        x = rng.choice(EXEC[1:]) + rng.choice(OFFSETS)
        market = with_cash_reduction(market, name, x, rng.randint(1, 7), rng.uniform(0.7, 0.99))
    config = BASKET if seed % 2 else Config(min_eligible=5, top_divisor=1)
    for k, day in enumerate(EXEC):
        last = S[day]
        assert walk_to(after_cut(market, last, seed * 100 + k), config, last) == walk_to(market, config, last), last


def test_the_forced_reductions_are_really_exercised():
    """The invariance test is worth nothing if no forced name is held or resumed."""
    held = claimed = 0
    for seed in range(20):
        rng = random.Random(seed)
        market, tags = random_market.make(seed)
        forced = []
        for name in plain_names(market, tags)[:5]:
            x = rng.choice(EXEC[1:]) + rng.choice(OFFSETS)
            market = with_cash_reduction(market, name, x, rng.randint(1, 7), rng.uniform(0.7, 0.99))
            forced.append((name, x))
        steps = walk_to(market, Config(min_eligible=5, top_divisor=1), market.sessions[-1])
        for name, x in forced:
            before = [t for t in steps if t[1] != "abort" and t[0] < S[x]]
            held += bool(before and name in before[-1][3].holdings)
            claimed += any(t[1] != "abort" and t[0] > S[x] and t[3].claims for t in steps)
    assert held >= 10 and claimed >= 5, (held, claimed)


# ---------- Amendment 8: a holder into an execution on an undecided effective date ----------

EOE = "EFFECTIVE_ON_EXECUTION"
ALL = Config(min_eligible=5, top_divisor=1)


def eoe(problems):
    return sorted((p.symbol, p.on) for p in problems if p.reason.value == EOE)


def walked(m, config=ALL):
    return eoe(simulator.walk(simulator.Data(m), config).problems)


def aborted(steps):
    """(day, [(reason, symbol)]) of walk_to's last step, if it aborted."""
    return (steps[-1][0], steps[-1][2]) if steps and steps[-1][1] == "abort" else None


def leader_reduced(back):
    """A leads the momentum ranking, so both arms of the book hold it; a cash reduction takes effect on an
    execution day, on which A trades. It is next seen `back` sessions later."""
    flat = {n: (lambda i: 100.0) for n in "BCDEF"}
    probe = market({"A": lambda i: 100.0, **flat}, [12, 13, 14, 15])
    x = S_.index(simulator.schedule(simulator.Data(probe))[1][1])

    def a(i):
        return 100.0 + i / 10 if i < x else None if x < i < x + back else (100.0 + x / 10) * 0.9

    records = [Cessation("A", "suspension", "circular", effective=S_[x + 1]),
               Cessation("A", "reduction", "order", effective=S_[x], ratio=0.8, cash_per_share=10,
                         cash_date=S_[x + 40], share_date=S_[x + 40])]
    return x, market({"A": a, **flat}, [12, 13, 14, 15], cessations={"A": records})


@pytest.mark.parametrize("divisor", [3, 1], ids=["basket", "benchmark"])
def test_a_holder_into_an_execution_on_the_effective_date_aborts_in_every_future(divisor):
    config = Config(min_eligible=4, top_divisor=divisor)
    (x, traded), (_, gone) = leader_reduced(1), leader_reduced(30)  # identical through the execution on x
    want = walk_to(traded, config, S_[x])
    assert aborted(want) == (S_[x], [(EOE, "A")])
    assert walk_to(gone, config, S_[x]) == want == walk_to(after_cut(traded, S_[x], 1), config, S_[x])
    assert walked(traded, config) == [("A", S_[x])] == walked(gone, config)
    with pytest.raises(PitAbort, match=EOE):
        simulator.simulate(traded, config)


def test_a_scheme_row_aborts_whether_or_not_the_name_trades_that_day():
    x = EXEC[2]
    flat = {n: (lambda i: 100.0) for n in "BCDE"}
    for dark in ((), (x,), (x + 1, x + 2)):
        m = market({"A": lambda i: None if i in dark else 100.0 if i < x else 50.0, **flat}, [12, 13, 14, 15],
                   actions={"A": [Action("A", Kind.DEMERGER, S_[x], "row", if_trading=True)]})
        assert walked(m, Config(min_eligible=4, top_divisor=1)) == [("A", S_[x])], dark


def test_the_book_aborts_even_if_a_record_takes_the_name_out_at_that_open():
    x = EXEC[2]
    gone = Cessation("A", "cancelled", "order", effective=S_[x])
    flat = {n: (lambda i: 100.0) for n in "BCDE"}
    m = market({"A": lambda i: 100.0 if i < x else None, **flat}, [12, 13, 14, 15], cessations={"A": [gone]},
               actions={"A": [Action("A", Kind.DEMERGER, S_[x], "row", if_trading=True)]})
    config = Config(min_eligible=4, top_divisor=1)
    assert aborted(walk_to(m, config, S_[x])) == (S_[x], [(EOE, "A")])
    assert walked(m, config) == [("A", S_[x])]


def test_a_holding_is_not_adjusted_from_later_sessions_on_the_effective_date():
    x, m = leader_reduced(1)
    assert simulator.Data(m).holder_asof("A", S_[x]) == S_[x]


def first_execution(m):
    return simulator.schedule(simulator.Data(m))[0][1]


def test_a_name_bought_on_the_date_is_not_held_into_it_and_gets_no_late_factor():
    flat = {n: (lambda i: 100.0) for n in "BCDE"}
    probe = market({"A": lambda i: 100.0, **flat}, [12, 13, 14, 15])
    x = S_.index(first_execution(probe))
    m = market({"A": lambda i: 100.0 if i < x else 50.0, **flat}, [12, 13, 14, 15],
               actions={"A": [Action("A", Kind.DEMERGER, S_[x], "row", if_trading=True)]})
    config = Config(min_eligible=4, top_divisor=1)
    assert walked(m, config) == []
    data = simulator.Data(m)
    book, cm = simulator._Book(data, config.budget), CostModel(brokerage_per_trade=0.0)
    (rank, day), (_, following) = simulator.schedule(data)[:2]
    assert day == S_[x]
    book.advance(day, True)
    bought = dict(book.trade(rank, day, sorted(data.eligible(rank)[1]), cm, config, False).holdings)
    assert "A" in bought
    book.advance(following, True)
    assert book.holdings == pytest.approx(bought)


def test_a_date_that_is_not_a_session_is_the_first_session_after_it():
    k = next(k for k in range(1, len(EXEC)) if S[EXEC[k]] - S[EXEC[k] - 1] > timedelta(days=1))
    x = EXEC[k]
    market_ = resumption_market(x, 1)
    weekend = {s: [replace(c, effective=S[x] - timedelta(days=1)) if c.effective == S[x] else c for c in v]
               for s, v in market_.cessations.items()}
    m = replace(market_, cessations=weekend)
    assert [t for t in walked(m) if t[1] == S[x]]


def test_shares_delivered_at_that_open_are_held_into_it():
    x = EXEC[2]
    swap = Cessation("A", "swap", "order", effective=S_[x - 3], ratio=1.0, acquirer="Z", share_date=S_[x])
    flat = {n: (lambda i: 100.0) for n in "BCDE"}
    m = market({"A": lambda i: 100.0 if i < x - 3 else None, "Z": lambda i: 100.0 if i < x else 50.0, **flat},
               [12, 13, 14, 15], cessations={"A": [swap]},
               actions={"Z": [Action("Z", Kind.DEMERGER, S_[x], "row", if_trading=True)]})
    m = replace(m, members={d: v - {"Z"} for d, v in m.members.items()})  # held only through the swap
    config = Config(min_eligible=4, top_divisor=1)
    # listed twice, both dated by the factor: the claim's share count uses it too (A8), and Z is held into it
    assert walked(m, config) == [("Z", S_[x]), ("Z", S_[x])]
    assert aborted(walk_to(m, config, S_[x])) == (S_[x], [(EOE, "Z")])


def test_no_abort_when_the_name_is_not_held():
    x = EXEC[2]
    m = resumption_market(x, 1)
    forced = {c.security for v in m.cessations.values() for c in v if c.kind == "reduction" and c.cash_per_share
              and c.effective == S[x]}
    without = replace(m, members={d: v - forced for d, v in m.members.items()})
    assert forced and not forced & {name for name, _ in walked(without)}


@pytest.mark.parametrize("kind", ["cash", "cancelled", "swap"])
def test_a_consideration_record_without_a_scheme_row_is_read_as_before(kind):
    x = EXEC[2]
    record = Cessation("A", kind, "order", effective=S_[x], ratio=1.0, cash_per_share=10, cash_date=S_[x + 5],
                       acquirer="B" if kind == "swap" else None, share_date=S_[x + 5])
    flat = {n: (lambda i: 100.0) for n in "BCDE"}
    m = market({"A": lambda i: 100.0 if i < x else None, **flat}, [12, 13, 14, 15], cessations={"A": [record]})
    assert walked(m, Config(min_eligible=4, top_divisor=1)) == []


def test_the_terminal_mark_may_still_read_later_sessions():
    flat = {n: (lambda i: 100.0) for n in "BCDE"}
    probe = market({"A": lambda i: 100.0, **flat}, [12, 13, 14, 15])
    x = S_.index(probe.terminal)
    m = market({"A": lambda i: 100.0 if i < x else 50.0, **flat}, [12, 13, 14, 15],
               actions={"A": [Action("A", Kind.DEMERGER, probe.terminal, "row", if_trading=True)]})
    config = Config(min_eligible=4, top_divisor=1)
    assert walked(m, config) == []
    result = simulator.simulate(m, config)
    assert result.terminal_equity == pytest.approx(result.rebalances[-1].equity, rel=0.01)  # factor applied at the mark


def test_the_general_test_really_reaches_the_new_abort():
    reached = 0
    for seed in range(60):
        rng = random.Random(seed)
        market_, tags = random_market.make(seed)
        for name in plain_names(market_, tags)[:5]:
            x = rng.choice(EXEC[1:]) + rng.choice(OFFSETS)
            market_ = with_cash_reduction(market_, name, x, rng.randint(1, 7), rng.uniform(0.7, 0.99))
        steps = walk_to(market_, BASKET if seed % 2 else ALL, market_.sessions[-1])
        reached += bool(aborted(steps)) and EOE in {r for r, _ in aborted(steps)[1]}
    assert reached >= 10, reached


# the loader's half: whether the scheme row is dropped or kept as a factor is only known later
@pytest.mark.parametrize("record", [True, False], ids=["with a consideration record", "without"])
def test_the_archive_aborts_the_same_whatever_happens_after_the_execution(tmp_path, record):
    records = [cash_record(DAY.isoformat())] if record else []
    got = {}
    for name, series in (("stops", stopping(DAY)), ("trades", None)):
        loaded_ = loaded(tmp_path / name, ["Scheme Of Amalgamation"], series=series, cessations=records)
        out = runner.build_record(runner.Prepared(loaded_, Config()), Config())
        got[name] = [p for p in out["problems"] if p["reason"] == EOE]
        assert out["status"] == "fail"
        assert {arm for arm in runner.ARMS if eoe(runner.Prepared(loaded_, Config()).walks[arm].problems)} == set(runner.ARMS)
    assert [(p["symbol"], p["date"]) for p in got["stops"]] == [("N00", DAY.isoformat())]
    assert got["stops"] == got["trades"]


def test_no_abort_for_a_row_on_a_name_no_list_holds(tmp_path):
    series = closes()
    series["OUT"] = dict(series["N01"])
    root = write_archive(tmp_path / "a", series=series, export_rows=[("OUT", "Scheme Of Amalgamation", DAY)])
    loaded_ = loader.load(root, universe_file(tmp_path, NAMES), WINDOW)
    out = runner.build_record(runner.Prepared(loaded_, Config()), Config())
    assert EOE not in {p["reason"] for p in out["problems"] + out["out_of_scope"]}


# the loader's half of 1: a scheme row beside a consideration record is a factor only if the name keeps trading
def test_a_scheme_row_factor_waits_for_the_trade_that_decides_it(tmp_path):
    record = cash_record("2013-06-05")
    got = loaded(tmp_path, ["Scheme Of Amalgamation"], cessations=[record])
    market = Market(got.sessions, got.rows, got.actions, got.members["point_in_time"], got.terminal, got.cessations)
    security = next(s for s in got.cessations)

    def kinds(through):
        return [a.kind for a in simulator.action_records(market, through).get(security, [])]

    assert kinds(DAY) == []  # it traded on the ex-date; nothing after is known yet
    assert kinds(got.sessions[got.sessions.index(DAY) + 1]) == [DIK] == kinds(None)


# the same at loader level, where symbol changes and lists are inputs too
@pytest.mark.parametrize("seed", range(4))
def test_archive_data_after_a_date_changes_nothing_up_to_it(tmp_path, seed):
    rng = random.Random(seed)
    last = rng.choice([d for d in DAYS if date(2013, 5, 15) <= d <= date(2013, 8, 1)])
    renamed = next(d for d in DAYS if d > last)
    old, new = rng.sample(NAMES, 2)
    series = closes()
    for name in NAMES:
        series[name] = {d: p if d <= last else round(rng.uniform(5, 900), 2) for d, p in series[name].items()}
    series["LATER"] = {d: series[old].pop(d) for d in [d for d in series[old] if d >= renamed]}
    lists = {m: NAMES + FILLER if date(*m, 28) <= last else rng.sample(NAMES, 40) + FILLER + [f"Q{i:02d}" for i in range(20)]
             for m in MONTHS}
    changed = loader.load(write_archive(tmp_path / "b", series=series, lists=lists,
                                        changes=f"X,{old},LATER,{renamed:%d-%b-%Y}\n",
                                        export_rows=[(new, "Bonus 1:1", renamed)]),
                          universe_file(tmp_path, NAMES), WINDOW)
    plain = loader.load(write_archive(tmp_path / "a"), universe_file(tmp_path, NAMES), WINDOW)

    def steps(got):
        market = Market(got.sessions, got.rows, got.actions, got.members["point_in_time"], got.terminal,
                        got.cessations)
        return walk_to(market, BASKET, last)

    before = steps(plain)
    assert before and all(t[1] != "abort" for t in before) and before[0][3].trades
    assert steps(changed) == before


# ---------- 2: an acquirer on neither list is in scope while it values a claim ----------

@pytest.mark.parametrize("effective,share_date,bad,terms,in_scope", [
    ("2013-06-10", "2013-08-15", date(2013, 6, 17), "2013-06-04", True),    # before delivery
    ("2013-06-10", "2014-01-15", date(2013, 6, 17), "2013-06-04", True),    # never delivered
    ("2013-09-10", "2014-01-15", date(2013, 9, 16), "2013-06-04", True),    # claim that only the terminal mark values
    ("2013-06-10", "2014-01-15", date(2013, 6, 3), "2013-06-04", False),    # before the terms: nothing used yet
    ("2013-06-10", "2014-01-15", date(2013, 6, 4), "2013-06-04", True),     # from the terms on (Amendment 12, 2)
    ("2013-06-10", "2014-01-15", date(2013, 6, 3), None, True),             # undated: the whole window (Amendment 12, 2)
], ids=["before delivery", "undelivered", "terminal claim", "control", "since the terms", "undated"])
def test_an_acquirer_is_in_scope_while_it_values_a_claim(tmp_path, effective, share_date, bad, terms, in_scope):
    series = closes()
    series["OUT"] = dict(series["N01"])
    series["N00"] = {d: p for d, p in series["N00"].items() if d < date.fromisoformat(effective)}
    swap = {"security": "N00", "kind": "swap", "source": "c", "effective": effective, "ratio": 1.0,
            "acquirer": "OUT", "share_date": share_date, "terms_dated": terms}
    root = write_archive(tmp_path / "a", series=series, terms={"cessations": [swap]},
                         export_rows=[("OUT", "Something Nobody Can Read", bad)])
    loaded_ = loader.load(root, universe_file(tmp_path, NAMES), WINDOW)
    record = runner.build_record(runner.Prepared(loaded_, Config()), Config())
    listed = [p for p in record["problems" if in_scope else "out_of_scope"] if p["symbol"] == "OUT"]
    assert [p["reason"] for p in listed] == ["UNREADABLE_PURPOSE"], record["problems"]


# ---------- 3: symbol links are followed until nothing new is found ----------

def renamed(series, chain, isin, dates):
    """Split one history among the symbols of `chain`, changing on `dates`; returns the change-list rows."""
    whole = series.pop(chain[0])
    bounds = [DAYS[0], *dates, date.max]
    for name, first, end in zip(chain, bounds, bounds[1:]):
        series[name] = {d: p for d, p in whole.items() if first <= d < end}
    return "".join(f"X,{a},{b},{d:%d-%b-%Y}\n" for a, b, d in zip(chain, chain[1:], dates)), {n: isin for n in chain}


def test_a_long_chain_of_symbol_changes_is_followed_both_ways(tmp_path):
    series = closes()
    dates = [DAYS[i] for i in (280, 300, 320, 340, 360, 380)]
    forward, isins = renamed(series, ["N00", "F1", "F2", "F3", "F4", "F5", "F6"], "INEN00", dates)
    series["B0"] = series.pop("N01")
    backward, more = renamed(series, ["B0", "B1", "B2", "B3", "B4", "B5", "N01"], "INEN01", dates)
    got = loader.load(write_archive(tmp_path / "a", series=series, changes=forward + backward, isins={**isins, **more}),
                      universe_file(tmp_path, NAMES), WINDOW)
    assert sorted(got.rows["INEN00"]) == DAYS
    assert sorted(got.rows["INEN01"]) == DAYS


# ---------- 4: the frozen list is resolved at its own date ----------

def test_a_ticker_reused_after_the_window_means_its_holder_at_the_list_date(tmp_path):
    series = closes()
    series["BOLD"] = dict(series["N01"])
    changes = ("X,N00,ANEW,01-Jan-2024\nX,BOLD,N00,01-Jan-2025\n"       # N00 is now what traded as BOLD
               "X,N02,CNEW,01-Jan-2024\nX,UNSEEN,N02,01-Jan-2025\n")    # N02 is now a company with no price here
    got = loader.load(write_archive(tmp_path / "a", series=series, changes=changes),
                      universe_file(tmp_path, NAMES[:55]), WINDOW)
    for members in got.members["frozen_list"].values():
        assert "INEBOLD" in members and not {"INEN00", "INEN02"} & members
    assert got.frozen_not_traded == ["N02"]


# ---------- 6: every file in the manifest is verified, in both phases ----------

def listed_file(root, path, data):
    (root / path).parent.mkdir(exist_ok=True)
    (root / path).write_bytes(data)
    manifest = json.loads((root / "MANIFEST.json").read_text())
    manifest["files"].append({"path": path, "sha256": hashlib.sha256(data).hexdigest()})
    (root / "MANIFEST.json").write_text(json.dumps(manifest))


@pytest.mark.parametrize("path", ["circulars/CMTR1.pdf", "bhavcopy/cm01JAN2024bhav.csv.zip"],
                         ids=["circular", "bhavcopy outside the window"])
def test_a_changed_file_that_nothing_parses_stops_both_phases(tmp_path, repo, path):
    root = write_archive(tmp_path / "a")
    listed_file(root, path, b"as downloaded")
    universe, record = universe_file(tmp_path, NAMES), tmp_path / "check.json"
    assert runner.check(root, universe, record, repo=repo, window=WINDOW)["status"] == "pass"
    declare(repo, record)
    (root / path).write_bytes(b"changed since")
    with pytest.raises(runner.Refused, match="inputs no longer load"):  # the reason goes to phase 1's CASES
        runner.run(root, universe, record, tmp_path / "out", repo=repo, window=WINDOW)
    got = runner.check(root, universe, tmp_path / "again.json", repo=repo, window=WINDOW)
    assert got["status"] == "fail" and [p["reason"] for p in got["problems"]] == ["CHECKSUM"]
    assert not (tmp_path / "out").exists()


# ---------- 7: the phase 1 record binds the Config and the Window ----------

def checked_archive(tmp_path, repo, **kw):
    root, universe = write_archive(tmp_path / "a", **kw), universe_file(tmp_path, NAMES[:55] + ["NEWCO"])
    record = tmp_path / "check.json"
    assert runner.check(root, universe, record, repo=repo, window=WINDOW)["status"] == "pass"
    declare(repo, record)
    return root, universe, record


def run_two(repo, tmp_path, root, universe, record, out=None, window=WINDOW, **kw):
    return runner.run(root, universe, record, out or tmp_path / "out", repo=repo, window=window,
                      yahoo=yahoo(tmp_path), expected_yahoo_rows=None, **kw)


@pytest.mark.parametrize("kw", [
    dict(config=Config(top_divisor=4)), dict(config=Config(budget=2e7)), dict(config=Config(spread_bps=0)),
    dict(window=replace(WINDOW, end=date(2014, 1, 31))),  # the same files, so the same input hash
], ids=["basket", "budget", "spread", "window"])
def test_phase_two_needs_the_config_and_window_that_were_checked(tmp_path, repo, kw):
    checked = checked_archive(tmp_path, repo)
    with pytest.raises(runner.Refused, match="config or window"):
        run_two(repo, tmp_path, *checked, **kw)
    assert not (tmp_path / "out").exists()


# ---------- 8: phase 2 rebuilds the phase 1 record and requires it to be the same ----------

@pytest.mark.parametrize("key,value", [("problems", [{"reason": "SCHEMA"}]), ("out_of_scope", []),
                                       ("membership_overlap", []), ("sessions", 1), ("extra", True)])
def test_phase_two_refuses_a_record_it_cannot_rebuild(tmp_path, repo, key, value):
    root, universe, record = checked_archive(tmp_path, repo)
    record.write_text(json.dumps({**json.loads(record.read_text()), key: value}))
    declare(repo, record)  # even a declared record must be one phase 2 can rebuild
    with pytest.raises(runner.Refused, match=f"rebuilt record differs.*{key}"):
        run_two(repo, tmp_path, root, universe, record)
    assert not (tmp_path / "out").exists()


def test_the_record_does_not_depend_on_the_hash_seed(tmp_path):
    """Phase 2 is another process: any set order that leaked into the record would refuse the real run."""
    series = closes()
    series["N00"] = {d: p for d, p in series["N00"].items() if d < date(2013, 9, 16)}
    lists = {m: NAMES + FILLER[m[1]:] + [f"Q{i}" for i in range(m[1])] for m in MONTHS}
    root = write_archive(tmp_path / "a", series=series, lists=lists,
                         export_rows=[("N01", "Bonus 1:1", DAY), ("N02", "Unreadable", DAY), ("GONE", "Bonus 1:1", DAY)],
                         terms={"cessations": [{"security": "N00", "kind": "suspension", "source": "c",
                                                "suspended": "2013-09-16"}]})
    universe = universe_file(tmp_path, NAMES[:55] + ["NEWCO", "OTHERCO", "THIRDCO"])
    script = ("import json, sys; from pathlib import Path\n"
              "from experiments.pit import loader, runner\n"
              "from experiments.pit.inputs import Config\n"
              "from tests.pit.archive_helpers import WINDOW\n"
              "got = loader.load(Path(sys.argv[1]), Path(sys.argv[2]), WINDOW)\n"
              "print(json.dumps(runner.build_record(runner.Prepared(got, Config()), Config()), default=str))")
    backend = Path(__file__).resolve().parents[2]
    records = {subprocess.run([sys.executable, "-c", script, str(root), str(universe)], cwd=backend, check=True,
                              capture_output=True, text=True, env={**os.environ, "PYTHONHASHSEED": str(seed)}).stdout
               for seed in (0, 1, 2, 3)}
    assert len(records) == 1 and len(next(iter(records))) > 10_000


# ---------- 5: one reservation, taken before any performance, and never overwritten results ----------

def test_the_reservation_exists_before_performance_and_a_second_run_is_refused(tmp_path, repo, monkeypatch):
    checked = checked_archive(tmp_path, repo)
    real, seen = report.run_arm, []

    def run_arm(*args, **kw):
        if not seen:
            seen.append((tmp_path / "out" / "RESERVED").exists())
            with pytest.raises(runner.Refused, match="RESERVED"):  # a second run, started meanwhile
                run_two(repo, tmp_path, *checked)
        return real(*args, **kw)

    monkeypatch.setattr(report, "run_arm", run_arm)
    run_two(repo, tmp_path, *checked)
    assert seen == [True]


def test_a_crash_leaves_the_reservation_and_the_next_run_says_so(tmp_path, repo, monkeypatch):
    checked = checked_archive(tmp_path, repo)

    class Crash(BaseException):  # like a kill: no handler of ours may catch it
        pass

    def crash(*args, **kw):
        raise Crash

    monkeypatch.setattr(report, "run_arm", crash)
    out = repo / "out"  # inside the repository, as the real one is: not reported as "tree is not clean"
    with pytest.raises(Crash):
        run_two(repo, tmp_path, *checked, out=out)
    with pytest.raises(runner.Refused, match="RESERVED exists.*interruption"):
        run_two(repo, tmp_path, *checked, out=out)


@pytest.mark.parametrize("name", ["result.json", "RESULT.md", "ABORT.md"])
def test_no_result_file_is_ever_overwritten(tmp_path, repo, monkeypatch, name):
    checked = checked_archive(tmp_path, repo)
    real = report.run_arm

    def run_arm(*args, **kw):
        (tmp_path / "out" / name).write_text("someone else's")
        if name == "ABORT.md":
            raise PitAbort([Problem(Reason.SCHEMA, "forced")])
        return real(*args, **kw)

    monkeypatch.setattr(report, "run_arm", run_arm)
    with pytest.raises(FileExistsError):
        run_two(repo, tmp_path, *checked)
    assert (tmp_path / "out" / name).read_text() == "someone else's"


# ---------- found by the fresh reviewer ----------

def scheme_market(dark=()):
    """A is 100 before session X and 50 from it (a scheme row, f = 0.5); X is a rank date."""
    x = S_.index(month_ends(S_)[13])

    def a(i):
        return None if i in dark else 100.0 + (i % 2) if i < x else 50.0 + (i % 2) / 2

    return x, market({"A": a, **{n: (lambda i: 100.0 + (i % 2)) for n in "BCDE"}}, [12, 13, 14, 15],
                     actions={"A": [Action("A", Kind.DEMERGER, S_[x], "row", if_trading=True)]})


def test_a_factor_not_confirmed_by_a_dark_execution_aborts():
    x, _ = scheme_market()
    with pytest.raises(PitAbort) as e:  # A8 as widened: dark at the execution, so nothing decides the factor yet
        simulator.simulate(scheme_market(dark=(x + 1,))[1], Config(min_eligible=2, top_divisor=1))
    assert {(p.reason.value, p.symbol) for p in e.value.problems} == {(EOE, "A")}


@pytest.mark.parametrize("records", [(), (cash_record("2013-06-05"),)], ids=["no record", "later record"])
def test_a_later_record_does_not_decide_the_ex_date_factor(tmp_path, records):
    got = loaded(tmp_path, ["Scheme Of Amalgamation"], cessations=list(records))
    market_ = Market(got.sessions, got.rows, got.actions, got.members["point_in_time"], got.terminal, got.cessations)
    security = next(s for s, v in got.actions.items() if v)
    assert simulator.action_records(market_, DAY).get(security, []) == []
    assert [a.kind for a in simulator.action_records(market_)[security]] == [DIK]


def test_the_close_that_values_an_undelivered_claim_after_the_mark_is_in_scope():
    x = S_.index(month_ends(S_)[13]) - 5

    def a(i):
        return 100.0 if i <= x else None if i < 395 else 20.0

    record = Cessation("AAA", "reduction", "order", effective=S_[x], ratio=0.5, cash_per_share=1, cash_date=S_[410],
                       share_date=S_[410])
    m = market({"AAA": a, **{n: (lambda i: 100.0) for n in ("BBB", "CCC", "DDD", "EEE")}}, [12, 13, 14, 15],
               cessations={"AAA": [record]})
    walk = simulator.walk(simulator.Data(m), Config(min_eligible=4, top_divisor=1))
    assert not walk.problems and m.terminal < S_[395]
    assert max(end for name, _, end in walk.claims if name == "AAA") == S_[395]


def test_a_reduction_first_traded_after_a_dark_execution_aborts():
    x = E1 - 1
    record = replace(cash_reduction(), effective=S_[x], share_date=S_[E2 - 3])
    m = build(absent(x, E1 + 1), cessations=[note(x), record])
    assert {(p.reason.value, p.symbol) for p in simulator.walk(simulator.Data(m), FREE).problems} == {(EOE, "AAA")}
    with pytest.raises(PitAbort):  # A8 as widened: at E1 nothing says whether it keeps trading
        simulator.simulate(m, FREE)


def test_the_simulator_withholds_a_scheme_factor_until_a_trade_shows_it():
    x, m = scheme_market()
    data = simulator.Data(m)
    assert data.events_at("A", S_[x]) == [] and [e.f for e in data.events_at("A", S_[x + 1])] == [pytest.approx(0.5, rel=0.02)]
    assert "A" not in data.eligible(S_[x])[0]  # unadjusted at its ex-date rank: the 40% filter drops it


# ---------- 1: the same invariance with factors around rank dates, of both kinds ----------

RANKS = [S.index(d) for d in month_ends(S) if S.index(d) >= 260 and S.index(d) < len(S) - 15]


def with_scheme_row(market, name, x, gap, f):
    """A scheme row on session x: the price falls by f there; `name` is dark after x until x + gap."""
    rows, price = {}, None
    for i, day in enumerate(S):
        row = market.rows[name].get(day)
        if row is None or x < i < x + gap:
            continue
        if i >= x:
            row = replace(row, open=round(row.open * f, 2), close=round(row.close * f, 2))
        rows[day] = replace(row, prevclose=price or row.prevclose)
        price = row.close
    action = Action(name, Kind.DEMERGER, S[x], "row", if_trading=True)
    return replace(market, rows={**market.rows, name: rows}, actions={**market.actions, name: [action]})


def forced_market(seed):
    """Random market with factors known only by trading, on either side of rank and execution dates."""
    rng = random.Random(10_000 + seed)
    market, tags = random_market.make(seed)
    for name in plain_names(market, tags)[:8]:
        x = rng.choice(RANKS[1:]) + rng.choice([-4, -2, -1, 0, 1, 2, 3])
        gap = rng.choice([1, 2, 3, 4, 5, 6, 8, 30])
        if rng.random() < 0.5:
            market = with_cash_reduction(market, name, x, gap, rng.uniform(0.7, 0.99))
        else:
            market = with_scheme_row(market, name, x, gap, rng.uniform(0.65, 0.95))
    return market


@pytest.mark.parametrize("seed", range(80))
def test_factors_around_rank_dates_are_read_only_as_known(seed):
    market = forced_market(seed)
    config = BASKET if seed % 2 else Config(min_eligible=5, top_divisor=1)
    full = walk_to(market, config, market.sessions[-1])
    for k, day in enumerate(EXEC):
        if day >= len(S):
            continue
        last = S[day]
        want = [t for t in full if t[0] <= last]
        got = walk_to(after_cut(market, last, seed * 100 + k), config, last)
        assert got == want, last


@pytest.mark.parametrize("seed", range(80))
def test_eligibility_at_a_rank_date_reads_nothing_after_it(seed):
    market = forced_market(seed)
    full = simulator.Data(market)
    for rank, _ in simulator.schedule(full):
        cut = simulator.Data(after_cut(market, rank, seed))
        assert cut.eligible(rank) == full.eligible(rank), rank
        assert cut.failed_rules(rank) == full.failed_rules(rank), rank
