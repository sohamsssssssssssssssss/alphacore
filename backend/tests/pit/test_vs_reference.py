"""The simulator against an independently written one, on seeded random markets."""
from collections import Counter

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort
from experiments.pit.inputs import Config

from . import reference_simulator as reference
from .random_market import S, make

SEEDS = range(200)
FEATURES = ("split", "bonus", "dividend", "two_dividends", "dividend_bonus", "rights", "demerger",
            "delayed_demerger", "gap", "gap_quiet", "reduction_zero", "reduction_ratio", "cancelled", "cash", "swap", "list_removal", "missing_open")
BASKET, BENCHMARK = Config(min_eligible=5, top_divisor=3), Config(min_eligible=5, top_divisor=1)
RUNS = [("basket", BASKET, False), ("benchmark", BENCHMARK, False),
        ("sensitivity basket", BASKET, True), ("sensitivity benchmark", BENCHMARK, True)]
ABORTS = (PitAbort, reference.ReferenceAbort, reference.ReferenceUnsure)


def differences(a, b):
    """Every field that disagrees by more than 1e-9 relative to the portfolio."""
    out = []
    if [(r.rank_date, r.day) for r in a.rebalances] != [(r.rank_date, r.day) for r in b.rebalances]:
        return ["rebalance dates"]
    for x, y in zip(a.rebalances, b.rebalances):
        scale = x.equity
        for field in ("cash", "costs", "equity", "claims"):
            if abs(getattr(x, field) - getattr(y, field)) > 1e-9 * scale:
                out.append((x.day, field, getattr(x, field), getattr(y, field)))
        for s in set(x.trades) | set(y.trades):
            if abs(x.trades.get(s, 0) - y.trades.get(s, 0)) > 1e-9 * scale:
                out.append((x.day, "trade", s, x.trades.get(s), y.trades.get(s)))
        for s in set(x.holdings) | set(y.holdings):
            p, q = x.holdings.get(s, 0), y.holdings.get(s, 0)
            if abs(p - q) > 1e-9 * max(abs(p), abs(q)):
                out.append((x.day, "holding", s, p, q))
    if abs(a.terminal_equity - b.terminal_equity) > 1e-9 * a.terminal_equity:
        out.append(("terminal", a.terminal_equity, b.terminal_equity))
    out += [("return", i, p, q) for i, (p, q) in enumerate(zip(a.returns, b.returns)) if abs(p - q) > 1e-9]
    return out


def exercised(result, tags):
    """Features that happened to a security while the portfolio held it."""
    hits = set()
    for feature, security, i in tags:
        before = [r for r in result.rebalances if r.day < S[i]]
        if feature == "list_removal":
            if before and security in before[-1].holdings:
                hits.add(feature)
        elif before and security in before[-1].holdings:
            hits.add(feature)
    return hits


def attempt(run):
    try:
        return run()
    except ABORTS as exc:  # anything else is a bug and fails the test
        return exc


def compare(seed):
    """
    (differences, features exercised, stopped modes). The reference steps basket and benchmark together, so a
    mode (primary or sensitivity) stops on its side if either portfolio stops: compare modes as a pair.
    """
    market, tags = make(seed)
    data = simulator.Data(market)
    # the generator builds only markets the data layer accepts; a problem here would be hidden from the comparison
    assert not [p for s in market.rows for p in simulator.security_events(market, s).problems], seed
    out, hits, stopped = [], set(), []
    for mode in (RUNS[:2], RUNS[2:]):
        mine = [attempt(lambda: simulator.simulate(market, config, close, data=data)) for _, config, close in mode]
        theirs = [attempt(lambda: reference.simulate(market, config, close)) if config.top_divisor != 1 else
                  attempt(lambda: reference.simulate_benchmark(market, BASKET, close))
                  for _, config, close in mode]
        a, b = (any(isinstance(x, ABORTS) for x in side) for side in (mine, theirs))
        if a or b:
            if a != b:
                out.append((mode[0][0], "abort on one side only", repr(mine)[:300], repr(theirs)[:300]))
            stopped.append(mode[0][0])
            continue
        for (name, _, _), m, r in zip(mode, mine, theirs):
            hits |= exercised(m, tags)
            out += [(name, *d) if isinstance(d, tuple) else (name, d) for d in differences(m, r)]
    return out, hits, stopped


def test_two_hundred_random_markets_agree():
    failures, counts, stops = {}, Counter(), Counter()
    for seed in SEEDS:
        found, hits, stopped = compare(seed)
        counts.update(hits)
        stops.update(stopped)
        if found:
            failures[seed] = found[:4]
    print(f"\nmarkets {len(SEEDS)}; stopped on both sides {dict(stops)}; held-name feature counts {dict(counts)}")
    assert not failures, f"{len(failures)} markets differ: {dict(list(failures.items())[:5])}"
    assert stops["basket"] <= 5 and stops["sensitivity basket"] <= 20, stops
    assert all(counts[f] for f in FEATURES), {f: counts[f] for f in FEATURES}
