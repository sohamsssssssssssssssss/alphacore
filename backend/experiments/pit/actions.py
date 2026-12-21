"""Corporate-action factors and their checks (PIT Amendment 2 §3). f: price factor; g: share-basis factor."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import Enum
from math import prod

from .aborts import PitAbort, PitError, Problem, Reason
from .bhavcopy import SERIES, valid_execution, valid_observation
from .sessions import weekend_file_between
from .views import Event

SHARE_BASIS = ("split", "bonus", "capital_reduction")
EXPORT_HEADER = ["SYMBOL", "COMPANY NAME", "SERIES", "PURPOSE", "FACE VALUE", "EX-DATE", "RECORD DATE",
                 "BOOK CLOSURE START DATE", "BOOK CLOSURE END DATE"]
COVERAGE_YEARS = range(2012, 2024)
TOL = 0.005 + 1e-12


def _error(reason, detail, action=None):
    return PitError(Problem(reason, detail, action.symbol if action else None, action.ex_date if action else None))


class Kind(str, Enum):
    SPLIT = "split"                    # also consolidation (paid-up capital unchanged)
    BONUS = "bonus"
    RIGHTS = "rights"
    DIVIDEND = "dividend"
    DEMERGER = "demerger"              # or a scheme distributing value
    REDUCTION = "capital_reduction"
    NO_EFFECT = "no_effect_scheme"
    DISTRIBUTION_IN_KIND = "distribution_in_kind"
    UNCLASSIFIED = "unclassified"


@dataclass(frozen=True)
class Action:
    """Typed, sourced terms. Nothing here is guessed from free-text PURPOSE."""
    symbol: str
    kind: Kind
    ex_date: date | None
    source: str
    old_shares: float | None = None
    new_shares: float | None = None
    a: float | None = None
    b: float | None = None
    issue_price: float | None = None
    premium: float | None = None
    face_value: float | None = None
    face_value_source: str | None = None
    partly_paid: bool = False
    amount: float | None = None
    percent: float | None = None
    currency_stated: bool = True
    announcement: str | None = None
    basis: str | None = None           # "pre" or "post": share basis of a same-day dividend
    order: int | None = None           # documented order of same-day events
    component: str = ""                # separates e.g. interim from special
    announced: date | None = None
    established_by: str | None = None  # "circular" or "bc"
    spos_circular: bool | None = None  # demerger report only


def factor(action, p, open_price=None):
    """(f, g) for one event; p is the adjusted prior close, open_price the (possibly delayed) ex open."""
    x = action

    def need(*values):
        if any(v is None for v in values):
            raise _error(Reason.MISSING_TERMS, f"{x.kind.value}: terms missing", x)

    positive = (x.old_shares, x.new_shares, x.a, x.b, x.issue_price, x.face_value, x.amount, x.percent)
    if any(v is not None and v <= 0 for v in positive) or (x.premium is not None and x.premium < 0):
        raise _error(Reason.MISSING_TERMS, f"{x.kind.value}: non-positive term", x)
    if not x.source or x.ex_date is None:
        raise _error(Reason.UNDOCUMENTED_EVENT, f"{x.kind.value}: no source or ex-date", x)
    if x.kind is Kind.SPLIT:
        need(x.old_shares, x.new_shares)
        f = x.old_shares / x.new_shares
    elif x.kind is Kind.REDUCTION:
        if x.old_shares is None or x.new_shares is None:
            raise _error(Reason.UNCLEAR_SHARE_COUNT, "effect on share count not documented", x)
        f = x.old_shares / x.new_shares
    elif x.kind is Kind.BONUS:
        need(x.a, x.b)
        f = x.b / (x.a + x.b)
    elif x.kind is Kind.RIGHTS:
        if x.partly_paid:
            raise _error(Reason.UNSUPPORTED_EVENT, "partly paid rights", x)
        need(x.a, x.b)
        price = x.issue_price
        if price is None:
            need(x.premium, x.face_value, x.face_value_source)
            price = x.face_value + x.premium
        f = 1.0 if price >= p else (x.b * p + x.a * price) / (x.a + x.b) / p
    elif x.kind is Kind.DIVIDEND:
        amount = x.amount
        if amount is None:
            need(x.percent, x.face_value, x.face_value_source)
            amount = x.percent / 100 * x.face_value
        elif not x.currency_stated:
            need(x.announcement)
        if amount >= p:
            raise _error(Reason.DIVIDEND_GE_PRICE, f"dividend {amount} >= prior close {p}", x)
        f = 1 - amount / p
    elif x.kind is Kind.DEMERGER:
        if open_price is None:
            raise _error(Reason.NO_OPEN_WITHIN_5, "no ex-date or delayed open supplied", x)
        f = open_price / p
    elif x.kind is Kind.NO_EFFECT:
        f = 1.0
    else:
        raise _error(Reason.UNSUPPORTED_EVENT, x.kind.value, x)
    return f, (f if x.kind.value in SHARE_BASIS else 1.0)


def combine(actions, p, open_price=None):
    """All events of one security on one ex-date -> (f, g)."""
    if len(actions) == 1:
        return factor(actions[0], p, open_price)
    dividends = [x for x in actions if x.kind is Kind.DIVIDEND]
    if len(dividends) > 1:
        raise _error(Reason.AMBIGUOUS_RULE, "two cash dividends on one ex-date", actions[0])
    if any(x.kind is Kind.DEMERGER for x in actions):
        raise _error(Reason.AMBIGUOUS_RULE, "demerger with another event on one ex-date", actions[0])
    if dividends and len(actions) == 2:
        dividend, = dividends
        other, = [x for x in actions if x is not dividend]
        if other.kind in (Kind.SPLIT, Kind.BONUS):
            if dividend.basis not in ("pre", "post") or not dividend.announcement:
                raise _error(Reason.SAME_DAY_BASIS, "dividend share basis not announced", dividend)
            f_share, g = factor(other, p)
            # "post": D is per new share, so it is measured against g x P
            f_dividend, _ = factor(dividend, p if dividend.basis == "pre" else g * p)
            return f_dividend * f_share, g
    orders = [x.order for x in actions]
    if None in orders or len(set(orders)) != len(orders):
        raise _error(Reason.SAME_DAY_ORDER, "same-day events without a documented order", actions[0])
    if dividends and any(x.kind in (Kind.SPLIT, Kind.BONUS) for x in actions):
        raise _error(Reason.AMBIGUOUS_RULE, "dividend among three or more events with a share change", actions[0])
    f_total = g_total = 1.0
    for x in sorted(actions, key=lambda x: x.order):
        f, g = factor(x, p * f_total, open_price)
        f_total, g_total = f_total * f, g_total * g
    return f_total, g_total


def resolve_records(records):
    """Duplicate or revised records: the latest dated circular/Bc record before the ex-date."""
    groups = {}
    for r in records:
        groups.setdefault((r.symbol, r.ex_date, r.kind, r.component), []).append(r)

    def terms(r):
        return replace(r, source="", announced=None, established_by=None)

    out = []
    for group in groups.values():
        if len({terms(r) for r in group}) == 1:
            out.append(group[0])
            continue
        dated = [r for r in group if r.announced and r.ex_date and r.announced < r.ex_date
                 and r.established_by in ("circular", "bc")]
        latest = [r for r in dated if r.announced == max(d.announced for d in dated)]
        if not latest or len({terms(r) for r in latest}) > 1:
            raise _error(Reason.UNRESOLVED_RECORDS, "conflicting records with no latest dated one", group[0])
        out.append(latest[0])
    return out


def cross_check(prevclose, p, f, open_price, share_f=None, weekend_between=False):
    """f: the documented factor for this date or None; share_f: the factor of a share-basis event."""
    ratio = prevclose / p
    if not (abs(ratio - 1) <= TOL or (f is not None and abs(ratio / f - 1) <= TOL)):
        if weekend_between:
            raise _error(Reason.AMBIGUOUS_RULE, "PREVCLOSE mismatch with a weekend session file in between")
        raise _error(Reason.UNMATCHED_FACTOR if f is None else Reason.PREVCLOSE_MISMATCH,
                     f"PREVCLOSE/P = {ratio:.6f}")
    if share_f is not None and (share_f <= 0.8 or share_f >= 1.25) and (open_price / p - 1) * (share_f - 1) <= 0:
        raise _error(Reason.DIRECTION, f"OPEN/P = {open_price / p:.6f} against factor {share_f:.6f}")


def missing_action_check(open_price, f, p, held, review):
    """True if the case is flagged and documented review found no missing action (it is then listed)."""
    if not held or abs(open_price / (f * p) - 1) <= 0.40:
        return False
    if review == "no_missing_action":
        return True
    if review == "action_missing":
        raise _error(Reason.MISSING_ACTION, "Bc file or circular shows an action missing from the export")
    raise _error(Reason.MISSING_ACTION_UNCHECKED, "adjusted open moved over 40%; Bc file and circulars not checked")


def demerger_open(ex_date, sessions, rows):
    """(date, open, delay in sessions) of the first valid open from the ex-date to 5 sessions after."""
    if ex_date not in sessions:
        raise _error(Reason.AMBIGUOUS_RULE, f"ex-date {ex_date} is not a session")
    start = sessions.index(ex_date)
    for delay, day in enumerate(sessions[start:start + 6]):
        row = rows.get(day)
        if row and valid_execution(row):
            return day, row.open, delay
        if row and valid_observation(row):
            raise _error(Reason.AMBIGUOUS_RULE, f"close without a valid open on {day}")
    raise _error(Reason.NO_OPEN_WITHIN_5, f"no valid open within 5 sessions of {ex_date}")


def read_action_export(text):
    """Equity-series rows of an NSE export. PURPOSE is kept as text; terms are supplied separately."""
    table = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    try:
        if not table or table[0] != EXPORT_HEADER or any(len(r) != len(EXPORT_HEADER) for r in table):
            raise ValueError("header or row width")
        out = []
        for cells in table[1:]:
            f = dict(zip(EXPORT_HEADER, cells))
            if f["SERIES"] not in SERIES or f["EX-DATE"] == "-":
                continue
            out.append({"symbol": f["SYMBOL"], "series": f["SERIES"], "purpose": f["PURPOSE"].strip(),
                        "ex_date": datetime.strptime(f["EX-DATE"], "%d-%b-%Y").date()})
    except ValueError as exc:
        raise PitAbort([Problem(Reason.SCHEMA, f"corporate-action export: {exc}")]) from exc
    return out


def map_action_rows(rows, security_of):
    mapped, problems = [], []
    for r in rows:
        security = security_of(r["symbol"], r["ex_date"])
        if security is None:
            problems.append(Problem(Reason.UNMATCHED_ACTION_ROW, r["purpose"], r["symbol"], r["ex_date"]))
        else:
            mapped.append({**r, "security": security})
    return mapped, problems


def check_action_coverage(years):
    missing = sorted(set(COVERAGE_YEARS) - set(years))
    if missing:
        raise PitAbort([Problem(Reason.ACTION_COVERAGE, f"no action export for {missing}")])




@dataclass(frozen=True)
class SecurityEvents:
    events: list      # views.Event, dated by ex-date or delayed open
    problems: list    # each carries symbol and date, for gate()
    demergers: list   # A2 §3 demerger report rows
    flagged: list     # days with a >40% gap that documented review cleared
    priors: list      # P and its age in sessions on every ex-date (A2 §3)


def security_events(symbol, rows, sessions, actions, file_days=(), reviews=None, held=lambda day: False):
    """
    Walk one security's sessions in order: resolve records, take P (adjusted by earlier events), find the
    delayed open, compose same-day events and cross-check every day against PREVCLOSE.
    rows: {session: Row}; actions: typed terms for this security only.
    """
    reviews, events, problems, demergers, flagged, priors = reviews or {}, [], [], [], [], []

    skip = set()

    def record(exc, day):
        problems.append(replace(exc.problem, symbol=symbol, on=day))

    def check(row, p, f, share_f, weekend, intervened):
        try:
            cross_check(row.prevclose, p, f, row.open, share_f, weekend)
        except PitError as exc:
            if not intervened or exc.problem.reason not in (Reason.UNMATCHED_FACTOR, Reason.PREVCLOSE_MISMATCH):
                raise
            # A2 §3 calls P both "the raw prior close" and adjusted by intervening factors
            raise _error(Reason.AMBIGUOUS_RULE, "PREVCLOSE mismatch with an event since the last close") from exc

    by_ex_date = {}
    for a in actions:
        by_ex_date.setdefault(a.ex_date, []).append(a)
    for ex_date, group in list(by_ex_date.items()):
        try:
            by_ex_date[ex_date] = resolve_records(group)
        except PitError as exc:
            record(exc, ex_date)
            del by_ex_date[ex_date]
    for ex_date, group in by_ex_date.items():
        if ex_date is None:  # undocumented: no date to place it on
            problems.append(Problem(Reason.UNDOCUMENTED_EVENT, "action without an ex-date", symbol))
        elif sessions[0] < ex_date < sessions[-1] and ex_date not in sessions:
            problems.append(Problem(Reason.AMBIGUOUS_RULE, "ex-date is not a session", symbol, ex_date))

    last = None  # (day, close, session index) of the latest valid observation
    for index, day in enumerate(sessions):
        row = rows.get(day)
        observed = bool(row) and valid_observation(row)
        if last:
            p = last[1]
            for e in events:
                if last[0] < e.effective < day:
                    p *= e.f
            weekend = weekend_file_between(file_days, last[0], day)
            intervened = p != last[1]
            today = prod(e.f for e in events if e.effective == day)  # a delayed demerger landing today
            try:
                if day in by_ex_date and day not in skip:
                    group, opening, effective = by_ex_date[day], None, day
                    priors.append({"symbol": symbol, "ex_date": day, "p": p, "age_sessions": index - last[2]})
                    demerger = any(a.kind is Kind.DEMERGER for a in group)
                    if demerger:
                        effective, opening, delay = demerger_open(day, sessions, rows)
                        # OPEN/P would already contain any later action, so it must not be applied again
                        for other in [d for d in by_ex_date if d and day < d <= effective]:
                            problems.append(Problem(Reason.AMBIGUOUS_RULE,
                                                    "another action before the delayed demerger open", symbol, other))
                            skip.add(other)
                    f, g = combine(group, p, opening)
                    events.append(Event(effective, f, g))
                    if demerger:
                        circular = next(a.spos_circular for a in group if a.kind is Kind.DEMERGER)
                        demergers.append({"symbol": symbol, "ex_date": day, "p": p, "open": opening, "f": f,
                                          "open_date": effective, "delay_sessions": delay,
                                          "spos_circular": circular})
                    if row:
                        check(row, p, f, g if g != 1.0 else None, weekend, intervened)
                elif row:
                    check(row, p, today if today != 1.0 else None, None, weekend, intervened)
                if observed and row.open > 0:
                    today = prod(e.f for e in events if e.effective == day)
                    if missing_action_check(row.open, today, p, held(day), reviews.get(day)):
                        flagged.append(day)
            except PitError as exc:
                record(exc, day)
        if observed:
            last = (day, row.close, index)
    return SecurityEvents(events, problems, demergers, flagged, priors)
