"""Builders for small synthetic markets. No market data."""
from datetime import date, timedelta

from experiments.pit.bhavcopy import Row
from experiments.pit.inputs import Market

from .helpers import weekdays

S = weekdays(date(2014, 1, 1), 420)


def month_ends(sessions):
    return [a for a, b in zip(sessions, sessions[1:]) if a.month != b.month]


def bars(symbol, price, qty=1_000_000, days=S):
    """price: day index -> close (open = close). PREVCLOSE is the previous observed raw close."""
    out, last = {}, None
    for i, day in enumerate(days):
        p = price(i)
        if p is None:
            continue
        out[day] = Row(symbol, "EQ", p, p, p if last is None else last, qty, f"ISIN-{symbol}")
        last = p
    return out


def market(prices, ranks, n=420, **kw):
    """prices: {symbol: fn}; ranks: month-ends to rebalance on (indexes into month_ends)."""
    days = S[:n]
    rows = {name: bars(name, fn, days=days) for name, fn in prices.items()}
    ends = month_ends(days)
    rank_dates = [ends[i] for i in ranks]
    after = days[days.index(ends[ranks[-1] + 1]) + 1]
    kw.setdefault("actions", {})
    return Market(days, rows, kw.pop("actions"), {d: frozenset(rows) for d in rank_dates}, after, **kw)
