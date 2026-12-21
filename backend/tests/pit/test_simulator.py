"""Hand-computed market: every expected number is derived in the test from the registered formulas."""
import math
from dataclasses import replace

import numpy as np
import pytest

from experiments.pit import report, simulator
from experiments.pit.inputs import Config

from .market_helpers import S, market, month_ends

ENDS = month_ends(S)
SPREAD, K, STT, TARGET = 30 / 10_000 / 2, 0.0015, 0.001, 0.005


def cost(notional, price, adv_shares, sell):
    """Protocol §5: half of 30 bps + 0.0015 x sqrt(shares / ADV shares), plus 0.1% STT on sells."""
    return notional * (SPREAD + K * math.sqrt(notional / price / adv_shares) + (STT if sell else 0.0))


def solve(equity, plan):
    """Cost-aware sizing: every target gets (99.5% of equity - costs) / n; plan(each) returns the costs."""
    costs = 0.0
    for _ in range(100):
        each = (equity * (1 - TARGET) - costs) / plan.n
        costs = plan(each)
    return each, costs


# Five names. A..E trade flat at 100 except: each gets one step before the first rank date so the 12-1 signal
# ranks A > B > C > D > E, and A then rises 100->120 (+9.09%) between the first and second execution.
R0, R1, R2 = 13, 14, 15                       # month-ends used as rank dates
E0, E1, E2 = (S.index(ENDS[i]) + 1 for i in (R0, R1, R2))
T = S.index(ENDS[R2 + 1]) + 1                 # terminal mark
STEP = S.index(ENDS[R0]) - 100                # inside t-252 .. t-21 of the first rank date
BASE = {"AAA": 110, "BBB": 108, "CCC": 106, "DDD": 104, "EEE": 102}


def prices(name):
    def at(i):
        if i < STEP:
            return 100
        p = BASE[name]
        if name == "AAA" and i > E0:
            p = 120                            # after the first execution's open
        if name == "BBB" and i > E1:
            p = 130                            # +20%, after t-21 of the third rank date: not in its signal yet
        return p
    return at


HAND = market({n: prices(n) for n in BASE}, [R0, R1, R2], n=S.index(ENDS[R2 + 1]) + 5)
CFG = Config(min_eligible=5)


def test_hand_computed_market():
    got = simulator.simulate(HAND, CFG)
    bench = simulator.simulate(HAND, replace(CFG, top_divisor=1))
    b0, b1, b2 = got.rebalances
    assert [r.day for r in got.rebalances] == [S[E0], S[E1], S[E2]]

    # --- rebalance 1: n = 5 eligible, basket = 5 // 5 = 1 = AAA (signal 110/100-1 = 10%, the highest).
    # ADV = 1,000,000 shares. All money is new: one buy.
    def first(each):
        return cost(each, 110, 1e6, False)
    first.n = 1
    each, c0 = solve(10_000_000, first)
    assert b0.trades == {"AAA": pytest.approx(each, rel=1e-12)}
    assert b0.holdings == {"AAA": pytest.approx(each / 110, rel=1e-12)}
    assert b0.costs == pytest.approx(c0, rel=1e-12) and b0.cash == pytest.approx(0.005 * 10_000_000, rel=1e-9)
    assert b0.equity == pytest.approx(10_000_000 - c0, rel=1e-12)

    # --- rebalance 2: AAA now opens at 120. Signal dates have not reached the step to 120, so AAA still leads.
    shares = b0.holdings["AAA"]
    equity = b0.cash + shares * 120

    def second(e):
        diff = e - shares * 120
        return cost(abs(diff), 120, 1e6, diff < 0)
    second.n = 1
    each, c1 = solve(equity, second)
    assert b1.trades["AAA"] == pytest.approx(each - shares * 120, rel=1e-9)
    assert b1.equity == pytest.approx(equity - c1, rel=1e-12) and b1.costs == pytest.approx(c1, rel=1e-9)
    assert got.returns[0] == pytest.approx(b1.equity / b0.equity - 1, rel=1e-12)

    # --- rebalance 3: BBB's 130 is still after t-21, so AAA is held; only the 0.5% cash target is restored.
    assert set(b2.holdings) == {"AAA"} and b2.equity == pytest.approx(b1.equity - b2.costs, rel=1e-9)
    # terminal mark: cash + shares at the open, no cost
    assert got.terminal_equity == pytest.approx(b2.cash + b2.holdings["AAA"] * 120, rel=1e-12)
    assert got.returns[2] == pytest.approx(got.terminal_equity / b2.equity - 1, rel=1e-12)

    # --- benchmark: five buys of (99.5% of 1e7 - costs) / 5 each
    px = {"AAA": 110, "BBB": 108, "CCC": 106, "DDD": 104, "EEE": 102}

    def all_five(e):
        return sum(cost(e, p, 1e6, False) for p in px.values())
    all_five.n = 5
    each, c = solve(10_000_000, all_five)
    m0 = bench.rebalances[0]
    assert m0.trades == {n: pytest.approx(each, rel=1e-12) for n in px}
    assert m0.equity == pytest.approx(10_000_000 - c, rel=1e-12)

    # --- IR = mean(active) / population std x sqrt(12)
    active = [a - b for a, b in zip(got.returns, bench.returns)]
    mean = sum(active) / 3
    std = math.sqrt(sum((x - mean) ** 2 for x in active) / 3)
    assert report.statistics(got.returns, bench.returns)["ir"] == pytest.approx(mean / std * math.sqrt(12), rel=1e-12)
    assert len(active) == 3 and np.std(active) > 0


def test_zero_cost_all_names_selected_has_no_active_return():
    free = Config(min_eligible=5, top_divisor=1, spread_bps=0, k_impact=0, stt_rate=0)
    basket = simulator.simulate(HAND, free)
    bench = simulator.simulate(HAND, replace(free, top_divisor=1))
    assert basket.returns == bench.returns and basket.rebalances == bench.rebalances
    assert report.statistics(basket.returns, bench.returns)["ir"] == 0.0
