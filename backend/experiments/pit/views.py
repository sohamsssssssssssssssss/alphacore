"""Price views for one security (PIT Amendment 2 §4). rows: {session: Row}, one chosen row per day.

Adjusted series are anchored at the start (raw / product of factors already effective), so appending
a later event cannot change an earlier value. Ratios equal those of backward adjustment."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import prod

from .bhavcopy import SERIES, valid_observation
from .identity import canonical

ADV_SESSIONS, WINDOW_SESSIONS, ADV_MIN_INR = 63, 253, 10_000_000


@dataclass(frozen=True)
class Event:
    effective: date   # ex-date, or the delayed-open date
    f: float          # price factor (all kinds)
    g: float          # share-basis factor; 1.0 for holding-only events


def total_return(rows, events, as_of):
    """(closes, opens), total-return adjusted, for sessions up to as_of."""
    closes, opens = {}, {}
    for day, row in rows.items():
        if day <= as_of and valid_observation(row):
            done = prod(e.f for e in events if e.effective <= day)
            closes[day] = row.close / done
            if row.open > 0:
                opens[day] = row.open / done
    return closes, opens


def prior_close(rows, events, sessions, ex_date):
    """(P, age in sessions): last valid close before ex_date, adjusted by events in between. None if none."""
    for age, day in enumerate(reversed([s for s in sessions if s < ex_date]), start=1):
        row = rows.get(day)
        if row and valid_observation(row):
            return row.close * prod(e.f for e in events if day < e.effective < ex_date), age
    return None


def holding_after(shares, events, after, through):
    return shares / prod(e.f for e in events if after < e.effective <= through)


def inr_adv(rows, sessions, day):
    """Mean as-traded close x quantity over the 63 sessions ending on day; None unless all are valid."""
    window = _window(rows, sessions, day, ADV_SESSIONS)
    return None if window is None else sum(r.close * r.qty for _, r in window) / ADV_SESSIONS


def impact_adv(rows, sessions, events, rank_day, exec_day, held=False):
    """
    (mean volume in exec_day share units, window end). Only share-basis factors convert, once.
    A held name without a complete window uses its most recent earlier complete one (protocol §4).
    """
    ends = [s for s in sessions if s <= rank_day]
    for end in reversed(ends if held else ends[-1:]):
        window = _window(rows, sessions, end, ADV_SESSIONS)
        if window is not None:
            total = sum(r.qty / prod(e.g for e in events if day < e.effective <= exec_day) for day, r in window)
            return total / ADV_SESSIONS, end
    return None


def passes_raw_checks(rows, sessions, day):
    """Scope test on unadjusted data: 253 closes and INR ADV of at least 10,000,000."""
    adv = inr_adv(rows, sessions, day)
    return _window(rows, sessions, day, WINDOW_SESSIONS) is not None and adv is not None and adv >= ADV_MIN_INR


def _window(rows, sessions, end, length):
    i = sessions.index(end)
    if i + 1 < length:
        return None
    window = [(d, rows.get(d)) for d in sessions[i + 1 - length:i + 1]]
    return window if all(r and valid_observation(r) for _, r in window) else None




def raw_series(rows_by_day, symbol_changes):
    """{latest symbol: {day: Row}} with no ISIN chain or factor: input to passes_raw_checks only."""
    out = {}
    for day, rows in rows_by_day.items():
        for row in sorted(rows, key=lambda r: SERIES.index(r.series)):
            if valid_observation(row):
                out.setdefault(canonical(row.symbol, day, symbol_changes), {}).setdefault(day, row)
    return out
