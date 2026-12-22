"""Erratum 2: simulate() receives ADV as currency turnover; market_impact needs shares."""
import math

import pandas as pd
import pytest

from basket_backtest import simulate

K, SPREAD_BPS, BROKERAGE, STT = 0.0015, 10.0, 20.0, 0.001  # CostModel defaults
TURNOVER = 5e7  # currency per day, the unit every simulate() caller supplies


def _case():
    dates = pd.bdate_range("2024-01-01", periods=60)
    rb1, rb2 = dates[30], dates[50]
    # A leads the 21-session ranking at rb1, B at rb2: rb2 has one SELL (A) and one BUY (B).
    closes = pd.DataFrame({"A": [400.0 if d < rb1 else 500.0 for d in dates],
                           "B": [100.0 if d < rb2 else 150.0 for d in dates]}, index=dates)
    return closes, closes * 1.02, [rb1.date(), rb2.date()]  # fills at open, not close


def _cost(price, qty, side):
    notional = price * qty
    impact = K * math.sqrt(notional / TURNOVER) * notional
    return impact + SPREAD_BPS / 20000.0 * notional + BROKERAGE + (STT * notional if side == "SELL" else 0.0)


@pytest.mark.parametrize("point_in_time", [False, True], ids=["adv", "adv_by_date"])
def test_impact_uses_adv_in_shares_at_the_trade_price(point_in_time):
    closes, opens, sched = _case()
    adv = {"A": TURNOVER, "B": TURNOVER}
    kw = {"adv_by_date": {d: adv for d in sched}} if point_in_time else {}
    trace = []
    res = simulate(closes, {} if point_in_time else adv, opens, sched, k=1, budget=1e6,
                   spread_bps=SPREAD_BPS, trace=trace, **kw)
    assert [b for _, b, _ in res["baskets"]] == [["A"], ["B"]]

    qa, qb = 1e6 // 510.0, 1e6 // 153.0  # A bought at 500*1.02, B at 150*1.02
    cash1 = 1e6 - 510.0 * qa - _cost(510.0, qa, "BUY")
    cash2 = cash1 + 510.0 * qa - _cost(510.0, qa, "SELL") - 153.0 * qb - _cost(153.0, qb, "BUY")
    assert [t["cash"] for t in trace] == pytest.approx([cash1, cash2], rel=1e-12)


def test_missing_legacy_adv_still_falls_back_to_quantity():
    closes, opens, sched = _case()
    trace = []
    simulate(closes, {}, opens, sched[:1], k=1, budget=1e6, spread_bps=SPREAD_BPS, trace=trace)
    notional = 510.0 * (1e6 // 510.0)
    cost = K * notional + SPREAD_BPS / 20000.0 * notional + BROKERAGE  # qty/qty = 1
    assert trace[0]["cash"] == pytest.approx(1e6 - notional - cost, rel=1e-12)
