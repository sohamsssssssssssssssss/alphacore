"""
Independent, slow, plain reference simulator for registry #17 (PIT protocol + Amendments 1-3).

`simulate` runs the basket AND the benchmark in lockstep (a gate in either aborts the run) and returns
the basket. `simulate_benchmark` returns the benchmark of the same run.

Not implemented (they are input/file checks, not simulation): file schemas, list row counts, series
selection, ISIN chains, action-export coverage, low-coverage sessions.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from functools import lru_cache
from math import prod, sqrt

from experiments.pit.actions import Action, Kind
from experiments.pit.inputs import Config, Market, Rebalance, Result

CASE_CUTOFF = date(2023, 3, 31)     # A2 §1 terminal mark
CASH_TARGET, DUST = 0.005, 1e-9
TOL = 0.005 + 1e-12
SHARE_BASIS = (Kind.SPLIT, Kind.BONUS, Kind.REDUCTION)


class ReferenceAbort(Exception):
    pass


class ReferenceUnsure(Exception):
    pass


class _Problem(Exception):
    """One security's input problem; aborts only if in scope."""


def share_reduction(r):
    """A ledger reduction with new shares and no cash: an ordinary share-basis event (A2 §1, §3)."""
    return r.kind == "reduction" and r.ratio > 0 and r.cash_per_share == 0 and r.effective is not None


def observed(row):
    return row is not None and row.close > 0 and row.qty > 0


def executable(row):
    return observed(row) and row.open > 0


# ---------------------------------------------------------------- corporate actions

def cash_of(a):
    """Rupees per share of a dividend."""
    if a.amount is not None:
        if not a.currency_stated and not a.announcement:
            raise _Problem("dividend amount without currency or announcement")
        return a.amount
    if a.percent is None or a.face_value is None or not a.face_value_source:
        raise _Problem("dividend terms missing")
    return a.percent / 100 * a.face_value


def rights_price(a):
    if a.issue_price is not None:
        return a.issue_price
    if a.premium is None or a.face_value is None or not a.face_value_source:
        raise _Problem("rights price missing")
    return a.face_value + a.premium


def check_terms(a):
    if not a.source:
        raise _Problem("action without source")
    for v in (a.old_shares, a.new_shares, a.a, a.b, a.issue_price, a.face_value, a.amount, a.percent):
        if v is not None and v <= 0:
            raise _Problem("non-positive term")
    if a.premium is not None and a.premium < 0:
        raise _Problem("negative premium")


def one_factor(a, p):
    """(price factor f, share-basis factor g) of one non-demerger event; p is the adjusted prior close."""
    check_terms(a)
    if a.kind in (Kind.SPLIT, Kind.REDUCTION):
        if a.old_shares is None or a.new_shares is None:
            raise _Problem("share counts missing")
        f = a.old_shares / a.new_shares
    elif a.kind is Kind.BONUS:
        if a.a is None or a.b is None:
            raise _Problem("bonus ratio missing")
        f = a.b / (a.a + a.b)
    elif a.kind is Kind.RIGHTS:
        if a.partly_paid:
            raise _Problem("partly paid rights")
        if a.a is None or a.b is None:
            raise _Problem("rights ratio missing")
        s = rights_price(a)
        f = 1.0 if s >= p else ((a.b * p + a.a * s) / (a.a + a.b)) / p
    elif a.kind is Kind.DIVIDEND:
        d = cash_of(a)
        if d >= p:
            raise _Problem("dividend >= price")
        f = 1 - d / p
    elif a.kind is Kind.NO_EFFECT:
        f = 1.0
    else:
        raise _Problem(f"unsupported event {a.kind.value}")
    return f, (f if a.kind in SHARE_BASIS else 1.0)


def companion_g(a, p):
    """g of an event whose price effect a demerger's OPEN/P already covers (A3 §4)."""
    check_terms(a)
    if a.kind in SHARE_BASIS:
        return one_factor(a, p)[1]
    if a.kind in (Kind.DISTRIBUTION_IN_KIND, Kind.UNCLASSIFIED) or a.partly_paid:
        raise _Problem("unsupported companion event")
    return 1.0


def same_day(group, p):
    """(f, g) of all events of one ex-date, no demerger among them."""
    if len(group) == 1:
        return one_factor(group[0], p)
    dividends = [a for a in group if a.kind is Kind.DIVIDEND]
    others = [a for a in group if a.kind is not Kind.DIVIDEND]
    if len(dividends) > 1 and not all(a.component for a in dividends):
        raise _Problem("several dividends, one without a type")
    for a in group:
        check_terms(a)
    if not others:
        total = sum(cash_of(a) for a in dividends)
        if total >= p:
            raise _Problem("dividends >= price")
        return 1 - total / p, 1.0
    share_events = [a for a in group if a.kind in (Kind.SPLIT, Kind.BONUS)]
    undocumented = not any(a.basis in ("pre", "post") or a.order is not None for a in group)
    if undocumented and len(group) == 2 and sorted(a.kind.value for a in group) == ["bonus", "split"]:  # A5 §16
        (f1, g1), (f2, g2) = (one_factor(a, p) for a in group)
        return f1 * f2, g1 * g2
    if (undocumented and dividends and len(others) == 1 and others[0].kind is Kind.RIGHTS
            and not others[0].partly_paid):  # A5 §17: both orders, by rupee value of one old share
        cash = sum(cash_of(a) for a in dividends)
        if cash >= p:
            raise _Problem("dividend >= price")
        first = (p - cash) / p * one_factor(others[0], p - cash)[0]
        second = (p * one_factor(others[0], p)[0] - cash) / p
        if min(first, second) <= 0 or max(first, second) > min(first, second) * 1.02:
            raise _Problem("dividend and rights order changes the factor by over 2%")
        return first, 1.0
    if dividends and len(share_events) == 1 == len(others) and undocumented:  # A5 §11
        cash = sum(cash_of(a) for a in dividends)
        ratio = one_factor(share_events[0], p)[1]
        low, high = sorted((ratio - cash * ratio / p, ratio - cash / p))
        if cash >= p or low <= 0 or high > low * 1.02:
            raise _Problem("share basis changes the factor by over 2%")
        return ratio - cash * ratio / p, ratio
    if share_events:
        for d in dividends:
            if d.basis not in ("pre", "post") or not d.announcement:
                raise _Problem("dividend share basis not announced")
            for s in share_events:
                if d.order is not None and s.order is not None:
                    if (d.basis == "pre" and d.order > s.order) or (d.basis == "post" and d.order < s.order):
                        raise _Problem("dividend basis contradicts order")
    if len(group) == 2 and len(dividends) == 1 and len(share_events) == 1:
        d = cash_of(dividends[0])
        f_share, g = one_factor(share_events[0], p)
        base = p if dividends[0].basis == "pre" else g * p
        if d >= base:
            raise _Problem("dividend >= price")
        return (1 - d / base) * f_share, g
    orders = [a.order for a in group]
    if None in orders or len(set(orders)) != len(orders):
        raise _Problem("same-day events without a documented order")
    f_total = g_total = 1.0
    for a in sorted(group, key=lambda a: a.order):
        f, g = one_factor(a, p * f_total)
        f_total *= f
        g_total *= g
    return f_total, g_total


def terms(a):
    """What a record says happens (A3 §11 'same terms')."""
    ratio = price = cash = None
    if a.kind in (Kind.SPLIT, Kind.REDUCTION) and a.old_shares and a.new_shares:
        ratio = round(a.old_shares / a.new_shares, 9)
    if a.kind in (Kind.BONUS, Kind.RIGHTS) and a.a and a.b:
        ratio = round(a.a / a.b, 9)
    if a.kind is Kind.RIGHTS:
        price = a.issue_price
        if price is None and a.premium is not None and a.face_value is not None:
            price = a.premium + a.face_value
    if a.kind is Kind.DIVIDEND:
        if a.amount is not None:
            cash = round(a.amount, 9)
        elif a.percent is not None and a.face_value is not None:
            cash = round(a.percent / 100 * a.face_value, 9)
    return ratio, price, cash, a.partly_paid


def officially_dated(a):
    return a.announced is not None and a.announced < a.ex_date and a.established_by in ("circular", "bc")


class Merged:
    """Duplicate records of one event, with the evidence fields of all of them."""

    def __init__(self, best, group):
        for name in best.__dataclass_fields__:
            setattr(self, name, getattr(best, name))
        for name in ("basis", "order", "announcement", "separate_evidence", "revises"):
            stated = [getattr(r, name) for r in group if getattr(r, name) is not None]
            if name in ("basis", "order", "revises") and len(set(stated)) > 1:
                raise _Problem(f"duplicate records disagree on {name}")
            setattr(self, name, stated[0] if stated else None)
        self.currency_stated = any(r.currency_stated for r in group)


def clean_records(records, problems):
    """Duplicates once, revisions applied, moved ex-dates checked. Appends (date, why) to problems."""
    groups = {}
    for r in records:
        if r.ex_date is None:
            problems.append((None, "action without ex-date"))
            continue
        groups.setdefault((r.ex_date, r.kind, r.component), []).append(r)
    kept = []
    for (ex_date, _, _), group in groups.items():
        try:
            if len({terms(r) for r in group}) > 1:
                dated = [r for r in group if officially_dated(r)]
                if not dated:
                    raise _Problem("conflicting records")
                newest = max(r.announced for r in dated)
                group = [r for r in dated if r.announced == newest]
                if len({terms(r) for r in group}) > 1:
                    raise _Problem("conflicting records")
            best = next((r for r in group if officially_dated(r)), group[0])
            kept.append(Merged(best, group))
        except _Problem as why:
            problems.append((ex_date, str(why)))

    def same_type(x, y):
        return x.kind is y.kind and (x.component == y.component or not x.component or not y.component)

    replaced = []
    for new in kept:
        for old in kept:
            if new is old or not same_type(new, old) or new.revises != old.ex_date:
                continue
            if not (officially_dated(new) and new.announced < old.ex_date):
                problems.extend([(old.ex_date, "undated revision"), (new.ex_date, "undated revision")])
            elif old.separate_evidence or new.separate_evidence:
                problems.extend([(old.ex_date, "revision and separate"), (new.ex_date, "revision and separate")])
            else:
                replaced.append(old)
    kept = [r for r in kept if r not in replaced]
    for n, x in enumerate(kept):
        for y in kept[n + 1:]:
            if (same_type(x, y) and 0 < abs((x.ex_date - y.ex_date).days) <= 60 and (x.kind is Kind.REDUCTION or terms(x) == terms(y))
                    and not (x.separate_evidence or y.separate_evidence)):
                problems.extend([(x.ex_date, "moved ex-date"), (y.ex_date, "moved ex-date")])
    return kept


class Security:
    """One security's events [(effective, f, g)], dated problems and >40% gap days."""

    def __init__(self, market, sec):
        self.sec = sec
        self.rows = market.rows.get(sec, {})
        self.weekend = market.weekend.get(sec, {})
        self.sessions = market.sessions
        self.events, self.problems, self.gaps = [], [], set()
        records = list(market.actions.get(sec, []))
        records += [Action(sec, Kind.REDUCTION, r.effective, r.source, old_shares=1, new_shares=r.ratio)
                    for r in market.cessations.get(sec, []) if share_reduction(r)]
        self.walk(clean_records(records, self.problems))

    def f_between(self, after, through):
        return prod(f for day, f, _ in self.events if after < day <= through)

    def g_between(self, after, through):
        return prod(g for day, _, g in self.events if after < day <= through)

    def adjusted_close(self, day):
        return self.rows[day].close / prod(f for d, f, _ in self.events if d <= day)

    def last_observed(self, before):
        """Latest session strictly before `before` with a valid observation."""
        for day in reversed(self.sessions):
            if day < before and observed(self.rows.get(day)):
                return day
        return None

    def delayed_open(self, day):
        start = self.sessions.index(day)
        for d in self.sessions[start:start + 6]:
            row = self.rows.get(d)
            if executable(row):
                return d, row.open
            if observed(row):
                raise _Problem("close without open before the delayed open")
        raise _Problem("no valid open on the ex-date or within 5 sessions")

    def walk(self, records):
        sessions = self.sessions
        groups = {}
        for r in records:
            if sessions[0] < r.ex_date <= sessions[-1]:
                day = next(s for s in sessions if s >= r.ex_date)     # A3 §7
                groups.setdefault(day, []).append(r)
        covered, share_on = set(), {}
        last = None                                                   # (day, raw close)
        for day in sessions:
            row = self.rows.get(day)
            if last is not None:
                p = last[1] * prod(f for d, f, _ in self.events if last[0] < d < day)
                try:
                    share_f = share_on.get(day)
                    if day in groups and day not in covered:
                        group = groups[day]
                        demergers = [a for a in group if a.kind is Kind.DEMERGER]
                        effective = day
                        if demergers:
                            if len(demergers) > 1:
                                raise ReferenceUnsure("two demerger records on one ex-date")
                            check_terms(demergers[0])
                            effective, opening = self.delayed_open(day)
                            f = opening / p
                            g = prod(companion_g(a, p) for a in group if a is not demergers[0])
                            total = g
                            extra = []
                            for d in sorted(d for d in groups if day < d <= effective):
                                if any(a.kind is Kind.DEMERGER for a in groups[d]):
                                    raise ReferenceUnsure("second demerger before a delayed open")
                                gd = prod(companion_g(a, p) for a in groups[d])
                                extra.append((d, 1.0, gd))
                                total *= gd
                                covered.add(d)
                            self.events.append((effective, f, g))
                            self.events.extend(extra)
                        else:
                            f, g = same_day(group, p)
                            self.events.append((day, f, g))
                            total = g
                        share_f = total if total != 1.0 else None
                        if effective != day:
                            share_on[effective], share_f = share_f, None
                        if row is not None:
                            self.prevclose_check(row, p, f, share_f, last, day)
                    elif row is not None:
                        today = prod(f for d, f, _ in self.events if d == day)
                        self.prevclose_check(row, p, today if today != 1.0 else None, share_f, last, day)
                except _Problem as why:
                    self.problems.append((day, str(why)))
                if executable(row):
                    today = prod(f for d, f, _ in self.events if d == day)
                    if abs(row.open / (today * p) - 1) > 0.40:
                        self.gaps.add(day)
            if observed(row):
                last = (day, row.close)

    def prevclose_check(self, row, p, f, share_f, last, day):
        def near(reference, with_factor):
            ratio = row.prevclose / reference
            return abs(ratio - 1) <= TOL or (with_factor and f is not None and abs(ratio / f - 1) <= TOL)

        ok = near(p, True) or (p != last[1] and near(last[1], False))
        since = [d for d in self.weekend if last[0] < d < day and observed(self.weekend[d])]
        if since:
            wday = max(since)
            w = self.weekend[wday].close
            after = prod(x for d, x, _ in self.events if wday < d < day)
            ok = ok or near(w, True) or near(w * after, False)
        if not ok:
            raise _Problem(f"PREVCLOSE mismatch: {row.prevclose} against P {p}")
        if share_f is not None and (share_f <= 0.8 or share_f >= 1.25):
            if (row.open / p - 1) * (share_f - 1) <= 0:
                raise _Problem("direction check")


# ---------------------------------------------------------------- eligibility and sizing

def passes_raw(sessions, rows, i):
    """253 closes to session i and INR ADV >= 10,000,000 (unadjusted)."""
    if i < 252 or not all(observed(rows.get(sessions[j])) for j in range(i - 252, i + 1)):
        return False
    return sum(rows[sessions[j]].close * rows[sessions[j]].qty for j in range(i - 62, i + 1)) / 63 >= 10_000_000


def rank_signal(sec, i):
    """The 12-1 signal, or None if a daily move in the 253-session window exceeds 40%."""
    closes = [sec.adjusted_close(sec.sessions[j]) for j in range(i - 252, i + 1)]
    for a, b in zip(closes, closes[1:]):
        if abs(b / a - 1) > 0.40:
            return None
    return closes[252 - 21] / closes[0] - 1


def impact_adv(sec, i, exec_day):
    """Mean volume, in exec_day share units, of the latest complete 63-session window ending <= session i."""
    s = sec.sessions
    for end in range(i, 61, -1):
        days = s[end - 62:end + 1]
        if all(observed(sec.rows.get(d)) for d in days):
            return sum(sec.rows[d].qty / sec.g_between(d, exec_day) for d in days) / 63
    raise ReferenceAbort(f"no complete ADV window for {sec.sec} at {exec_day}")


def trade_cost(delta, price, adv, config):
    """Cost of buying (+) or selling (-) `delta` rupees at `price`."""
    notional = abs(delta)
    quantity = notional / price
    cost = notional * config.spread_bps / 2 / 10_000
    cost += config.k_impact * sqrt(quantity / adv) * price * quantity
    if delta < 0:
        cost += config.stt_rate * notional
    return cost


def size(cash, equity_pre, lines, config):
    """
    lines: {sec: (current value, price, adv(), is_target)}; non-targets go to zero. Every target gets the
    same value v, such that post-fill cash = 0.5% of equity_pre, the equity before trading.
    Returns (trades, total cost).
    """
    def trades_at(v):
        out, total = {}, 0.0
        for sec, (value, price, adv, target) in lines.items():
            delta = (v if target else 0.0) - value
            if abs(delta) < DUST * equity_pre:
                delta = 0.0
            out[sec] = delta
            if delta:
                total += trade_cost(delta, price, adv(), config)
        return out, total

    def spare(v):
        trades, costs = trades_at(v)
        return cash - sum(trades.values()) - costs - CASH_TARGET * equity_pre

    low, high = 0.0, equity_pre
    locked = equity_pre - cash - sum(line[0] for line in lines.values())
    if locked > (1 - CASH_TARGET) * equity_pre:
        raise ReferenceAbort("frozen value plus claims above 99.5% of equity")          # A4 §2
    if any(line[3] for line in lines.values()):
        for _ in range(100):
            mid = (low + high) / 2
            if spare(mid) > 0:
                low = mid
            else:
                high = mid
    return trades_at(low)


# ---------------------------------------------------------------- one portfolio

class Position:
    def __init__(self, shares, day):
        self.shares = shares
        self.asof = day         # share count includes all events up to here
        self.entry = day
        self.bought = True      # False: received in a swap, entry is then its effective date
        self.carried = False    # carried at the last scheduled execution


class Portfolio:
    def __init__(self, run, budget):
        self.run = run
        self.cash = budget
        self.positions = {}
        self.claims = []        # dicts: usable, value; swaps also acquirer, shares, effective
        self.rebalances = []
        self.previous = None    # previous execution day

    def advance(self, name, day):
        position = self.positions[name]
        if day > position.asof:
            position.shares /= self.run.security(name).f_between(position.asof, day)
            position.asof = day

    def starts(self, name):
        return [s for r in self.run.market.cessations.get(name, []) if r.source
                for s in [r.suspended or r.effective] if s is not None]

    def in_effect(self, name, day):
        """A4 §4: a record starting by `day` with no valid observation from its start through `day`."""
        rows = self.run.security(name).rows
        return any(s <= day and not any(s <= d <= day and observed(r) for d, r in rows.items())
                   for s in self.starts(name))

    def documented(self, name, day):
        if not self.in_effect(name, day):
            raise ReferenceAbort(f"carry without documented suspension or cessation: {name} at {day}")

    def month_checks(self, day, scheduled=True):
        """Checks on every name held since the previous execution."""
        if self.previous is None:
            return
        for name in sorted(self.positions):
            sec = self.run.security(name)
            self.run.require_clean(name, self.previous, day)
            for d in sec.sessions:
                if self.previous < d <= day and d in sec.gaps:
                    review = self.run.market.reviews.get((name, d))
                    if review != "no_missing_action":
                        raise ReferenceAbort(f"{name} {d}: >40% gap, review = {review}")
            if self.run.last_close_exit or any(self.previous <= d < day and observed(sec.rows.get(d))
                                               for d in sec.sessions):
                continue                                    # A4 §3, §7
            if self.in_effect(name, self.previous):
                continue
            if (scheduled and not executable(sec.rows.get(day)) and self.in_effect(name, day)
                    and not self.replaced(name, day)):
                continue                                    # A4 §4: a second carried execution
            if any(self.previous < s <= day and not any(s <= d < day and observed(sec.rows.get(d))
                                                        for d in sec.sessions) for s in self.starts(name)):
                raise ReferenceUnsure(f"{name}: the only source starts inside the name-month")
            raise ReferenceAbort(f"name-month without a source: {name} to {day}")

    def consideration(self, name, position, day):
        """The ledger record that governs `name` by `day`, or None."""
        records = [r for r in self.run.market.cessations.get(name, [])
                   if r.kind != "suspension" and not share_reduction(r)]
        if any(r.effective is None or not r.source for r in records):
            raise ReferenceAbort(f"insufficient ledger evidence for {name}")
        if position.bought and any(r.effective == position.entry for r in records):
            raise ReferenceUnsure(f"{name} was bought on the effective date of its consideration")
        records = [r for r in records if r.effective > position.entry]
        due = [r for r in records if r.effective <= day]
        if not due:
            return None
        kinds = {"nothing" if r.kind == "reduction" and r.ratio == 0 and r.cash_per_share == 0 else r.kind for r in records}
        for paid in ("swap", "cash"):                       # A12, answer 4; A13 point 2: any order, any day
            if paid in kinds and kinds & {"cancelled", "nothing"}:
                raise ReferenceAbort(f"{name}: a {paid} and a cancellation")
        cancelled = [r for r in records if r.kind == "cancelled"]
        if cancelled:
            first = min(cancelled, key=lambda r: r.effective)
            if first.effective > day:
                raise ReferenceUnsure(f"{name}: consideration due before a later documented cancellation")
            return first
        distinct = {(r.kind, r.effective, r.cash_per_share, r.cash_date, r.ratio, r.acquirer, r.share_date)
                    for r in due}
        if len(distinct) > 1:
            raise ReferenceAbort(f"conflicting ledger records for {name}")
        return due[0]

    def valuation_close(self, name, effective):
        """A4 §8b: the close on the effective date, else the first within the next 5 sessions."""
        sec = self.run.security(name)
        days = [d for d in sec.sessions if d == effective] + [d for d in sec.sessions if d > effective][:5]
        for d in days:
            if observed(sec.rows.get(d)):
                return d, sec.rows[d].close
        raise ReferenceAbort(f"{name}: no valid close on {effective} or the 5 sessions after")

    def as_swap(self, name, record):
        """A4 §9: a capital reduction with cash delivers the company's own new shares."""
        if record.kind == "reduction" and record.cash_per_share and record.ratio:
            others = [a.ex_date for a in self.run.market.actions.get(name, []) if a.kind is Kind.REDUCTION]
            others += [r.effective for r in self.run.market.cessations.get(name, []) if r.kind == "reduction"
                       and (r.effective != record.effective if r.cash_per_share else r.ratio > 0)]
            if any(abs((d - record.effective).days) <= 60 for d in others):
                raise ReferenceAbort(f"{name}: a second reduction record near a reduction with cash")
            if record.share_date is None or record.cash_date is None:
                raise ReferenceAbort(f"insufficient reduction terms for {name}")
            return replace(record, kind="swap", acquirer=name)
        return record

    def closes_from(self, name, day):
        return any(d >= day and observed(r) for d, r in self.run.security(name).rows.items())

    def only_after_mark(self, name, effective):
        """A6 answer 8: None if the booked value stands, else (day, close) after the mark, or (None, 0)."""
        mark, sec = self.run.market.terminal, self.run.security(name)
        valued = self.valuation_close(name, effective)[0]
        later = sorted(d for d, r in sec.rows.items() if d > valued and observed(r))
        if valued >= mark or any(d <= mark for d in later):
            return None
        return (later[0], sec.rows[later[0]].close) if later else (None, 0.0)

    def replaced(self, name, day):
        try:
            record = self.consideration(name, self.positions[name], day)
            if record is None:
                return False
            record = self.as_swap(name, record)
            return record.kind != "swap" or self.valuation_close(record.acquirer, record.effective)[0] < day
        except (ReferenceAbort, ReferenceUnsure):
            return False

    def terms_of(self, name, record, shares):
        """(cash, acquirer shares on the effective basis, their value) for `shares` of `name`."""
        kind = record.kind
        if kind == "cancelled" or (kind == "reduction" and record.ratio == 0 and record.cash_per_share == 0):
            return 0.0, 0.0, 0.0
        if kind == "cash":
            if record.cash_per_share <= 0 or record.cash_date is None:
                raise ReferenceAbort(f"insufficient cash terms for {name}")
            return shares * record.cash_per_share, 0.0, 0.0
        if kind == "swap":
            if record.ratio <= 0 or not record.acquirer or record.share_date is None:
                raise ReferenceAbort(f"insufficient swap terms for {name}")
            if record.cash_per_share and record.cash_date is None:
                raise ReferenceAbort(f"swap cash without date for {name}")
            day, close = self.valuation_close(record.acquirer, record.effective)
            basis = self.run.security(record.acquirer).g_between(record.effective, day)
            return shares * record.cash_per_share, shares * record.ratio, shares * record.ratio / basis * close
        raise ReferenceUnsure(f"valuation of a '{kind}' record with new shares or cash for {name}")

    def apply_considerations(self, day, mark=False):
        """Positions whose documented consideration is effective leave holdings."""
        for name in sorted(self.positions):
            position = self.positions[name]
            record = self.consideration(name, position, day)
            if record is None:
                continue
            sec = self.run.security(name)
            own = record.kind == "reduction" and record.cash_per_share and record.ratio
            record = self.as_swap(name, record)
            if not own and record.kind in ("cash", "swap"):     # A9 §7: the ratio's side of the event is not said
                whose = {name, record.acquirer} if record.kind == "swap" else {name}
                if any(a.ex_date == record.effective and a.kind not in (Kind.DIVIDEND, Kind.NO_EFFECT)
                       for s in whose for a in self.run.market.actions.get(s, [])):
                    raise ReferenceAbort(f"{name}: a share event on the effective date of its {record.kind}")
            if own and mark and not self.closes_from(name, record.effective):
                continue                                    # A6 answer 8: frozen_terminal counts the cash
            after = self.valuation_close(name, record.effective)[0] if own else None
            if any((after < d if own else record.effective <= d) and d <= day and observed(sec.rows.get(d))
                   for d in sec.sessions):
                raise ReferenceUnsure(f"{name} still trades on or after its {record.kind} effective date")
            if record.kind == "swap" and not mark and self.valuation_close(record.acquirer, record.effective)[0] >= day:
                if record.effective < day:
                    raise ReferenceUnsure(f"{name}: the acquirer's close is not yet known at {day}")
                continue                                    # A4 §8a
            self.advance(name, record.effective)
            cash, new_shares, value = self.terms_of(name, record, position.shares)
            del self.positions[name]
            if cash:
                self.claims.append({"usable": record.cash_date, "value": cash})
            if new_shares:
                basis = self.run.security(record.acquirer).g_between(record.effective, record.share_date)
                self.claims.append({"usable": record.share_date, "value": value, "acquirer": record.acquirer,
                                    "shares": new_shares / basis, "effective": record.effective,
                                    "delivered": record.share_date, "own": bool(own)})

    def release_claims(self, day):
        waiting = []
        for claim in self.claims:
            if claim["usable"] > day:
                waiting.append(claim)
            elif "acquirer" not in claim:
                self.cash += claim["value"]
            else:
                name = claim["acquirer"]
                if any(r.kind != "suspension" and not share_reduction(r) and r.effective
                       and claim["effective"] < r.effective <= day
                       for r in self.run.market.cessations.get(name, [])):
                    raise ReferenceUnsure(f"acquirer {name} ceases before its swap shares are released")
                shares = claim["shares"] / self.run.security(name).f_between(claim["delivered"], day)
                if name in self.positions:
                    self.advance(name, day)
                    self.positions[name].shares += shares
                else:
                    position = Position(shares, claim["effective"])
                    position.asof = day
                    position.bought = False
                    self.positions[name] = position
        self.claims = waiting

    def carried_price(self, name, day):
        """Last valid close before `day`, in `day` share units."""
        sec = self.run.security(name)
        last = sec.last_observed(day)
        return sec.rows[last].close * sec.f_between(last, day)

    def undecided(self, day):
        """A8: a held name's scheme row or cash reduction that trading has not yet decided at this open."""
        market, sessions = self.run.market, self.run.sessions
        for name in sorted(self.positions):
            rows = self.run.security(name).rows
            dates = [r.effective for r in market.cessations.get(name, [])
                     if r.kind == "reduction" and r.cash_per_share and r.effective]
            dates += list(market.scheme_dates.get(name, ()))
            dates += [a.ex_date for a in market.actions.get(name, []) if a.if_trading]
            for dated in dates:
                after = [d for d in sessions if d >= dated]
                since = [d for d in after[1:] if d <= day]
                if after and after[0] <= day and len(since) < 5 and not any(observed(rows.get(d)) for d in since):
                    # the builder lists it and goes on, so it comes before a later book gate
                    self.run.listed = self.run.listed or f"{name}: factor undecided at an execution"

    def rebalance(self, i, day, targets):
        run = self.run
        self.month_checks(day)
        sensitivity = run.last_close_exit
        self.undecided(day)
        if not sensitivity:                     # the sensitivity exits at first freeze, so none ever applies
            self.apply_considerations(day)
        for name in self.positions:
            self.advance(name, day)
        self.release_claims(day)
        self.undecided(day)  # shares delivered at this open

        claims = sum(c["value"] for c in self.claims)
        lines = {}
        equity_pre = self.cash + claims

        def adv_of(name):
            return lru_cache(None)(lambda: impact_adv(run.security(name), i, day))

        for name in sorted(self.positions):
            position = self.positions[name]
            row = run.security(name).rows.get(day)
            if executable(row):
                price = row.open
                lines[name] = (position.shares * price, price, adv_of(name), name in targets)
                position.carried = False
            elif sensitivity and not observed(row):
                price = self.carried_price(name, day)
                lines[name] = (position.shares * price, price, adv_of(name), False)
            else:
                price = self.carried_price(name, day)
                sec = run.security(name)
                if position.carried and not sensitivity and not any(
                        self.previous <= d < day and observed(sec.rows.get(d)) for d in sec.sessions):
                    self.documented(name, day)              # A4 §5
                position.carried = True
            equity_pre += position.shares * price
        for name in sorted(targets):
            row = run.security(name).rows.get(day)
            if name not in self.positions and executable(row):
                lines[name] = (0.0, row.open, adv_of(name), True)

        trades, costs = size(self.cash, equity_pre, lines, run.config)
        for name, delta in trades.items():
            if not delta:
                continue
            _, price, _, target = lines[name]
            self.cash -= delta
            if not target:
                del self.positions[name]
            elif name in self.positions:
                self.positions[name].shares += delta / price
            else:
                self.positions[name] = Position(delta / price, day)
        self.cash -= costs

        holdings_value = 0.0
        for name, position in self.positions.items():
            row = run.security(name).rows.get(day)
            price = row.open if executable(row) else self.carried_price(name, day)
            holdings_value += position.shares * price
        equity = self.cash + holdings_value + claims
        invested = (holdings_value + claims) / equity if equity > 0 else 0.0
        if not 0.99 - 1e-12 <= invested <= 1.0 + 1e-12:
            raise ReferenceAbort(f"invested fraction {invested} at {day}")
        self.rebalances.append(Rebalance(
            run.sessions[i], day, {n: d for n, d in trades.items() if d},
            {n: p.shares for n, p in self.positions.items()}, claims, self.cash, costs, equity))
        self.previous = day

    def terminal_value(self, day):
        run = self.run
        self.month_checks(day, scheduled=False)             # A4 §6
        if not run.last_close_exit:
            self.apply_considerations(day, mark=True)
        for name in self.positions:
            self.advance(name, day)
        self.release_claims(day)
        total = self.cash
        for claim in self.claims:
            late = self.only_after_mark(claim["acquirer"], claim["effective"]) if claim.get("own") else None
            if late is None:
                total += claim["value"]
            elif late[0] is not None:
                sec = self.run.security(claim["acquirer"])
                total += claim["shares"] / sec.f_between(claim["delivered"], late[0]) * late[1]
        for name in sorted(self.positions):
            position = self.positions[name]
            row = run.security(name).rows.get(day)
            if executable(row):
                total += position.shares * row.open
                continue
            if observed(row):
                raise ReferenceUnsure(f"{name}: close but no open on the terminal day {day}")
            if run.last_close_exit:                         # A4 §1
                total += position.shares * self.carried_price(name, day)
                continue
            total += self.frozen_terminal(name, position, day)
        return total

    def frozen_terminal(self, name, position, day):
        """A2 §1 'Terminal mark' for a name still frozen."""
        sec = self.run.security(name)
        record = self.consideration(name, position, CASE_CUTOFF)
        if record is not None:
            own = record.kind == "reduction" and record.cash_per_share and record.ratio
            record = self.as_swap(name, record)
            self.advance(name, record.effective)
            if own and not self.closes_from(name, record.effective):
                return position.shares * record.cash_per_share
            cash, new_shares, value = self.terms_of(name, record, position.shares)
            late = self.only_after_mark(name, record.effective) if own else None
            if late is not None:
                basis = sec.g_between(record.effective, late[0]) if late[0] else 1.0
                value = new_shares / basis * late[1]
            return cash + value
        for d in sec.sessions:
            if day < d <= CASE_CUTOFF and observed(sec.rows.get(d)):
                self.run.require_clean(name, day, d)
                self.advance(name, d)
                return position.shares * sec.rows[d].close
        return 0.0


# ---------------------------------------------------------------- run

class Run:
    def __init__(self, market, config, last_close_exit):
        self.market, self.config, self.last_close_exit = market, config, last_close_exit
        self.sessions = list(market.sessions)
        self.cache = {}
        self.listed = None

    def security(self, name):
        if name not in self.cache:
            self.cache[name] = Security(self.market, name)
        return self.cache[name]

    def require_clean(self, name, first, last):
        for day, why in self.security(name).problems:
            if day is None or first <= day <= last:
                raise ReferenceAbort(f"{name} {day}: {why}")

    def check_scope(self):
        """Per-security problems of list members that pass the raw checks (A2 'Scope')."""
        for rank_date, names in sorted(self.market.members.items()):
            i = self.sessions.index(rank_date)
            for name in sorted(names):
                if passes_raw(self.sessions, self.market.rows.get(name, {}), i):
                    self.require_clean(name, self.sessions[i - 252],
                                       self.sessions[min(i + 1, len(self.sessions) - 1)])

    def eligible(self, rank_date, i):
        """{id: signal}"""
        out = {}
        for name in self.market.members[rank_date]:
            if passes_raw(self.sessions, self.market.rows.get(name, {}), i):
                signal = rank_signal(self.security(name), i)
                if signal is not None:
                    out[name] = signal
        return out

    def run(self):
        try:
            results = self._run()
        except ReferenceAbort as why:  # too few eligible names stops the listing walk itself
            if self.listed and "eligible at" not in str(why):
                raise ReferenceAbort(self.listed) from why
            raise
        if self.listed:
            raise ReferenceAbort(self.listed)
        return results

    def _run(self):
        self.check_scope()
        basket = Portfolio(self, self.config.budget)
        benchmark = Portfolio(self, self.config.budget)
        started = False
        terminal = self.market.terminal
        for rank_date in sorted(self.market.members):
            i = self.sessions.index(rank_date)
            if i + 1 >= len(self.sessions) or self.sessions[i + 1] >= terminal:
                continue
            day = self.sessions[i + 1]
            signals = self.eligible(rank_date, i)
            if len(signals) < self.config.min_eligible:
                if started:
                    raise ReferenceAbort(f"{len(signals)} eligible at {rank_date}")
                continue
            started = True

            def order(name):
                return -signals[name], self.market.rows[name][rank_date].symbol

            top = sorted(signals, key=order)[:len(signals) // self.config.top_divisor]
            basket.rebalance(i, day, set(top))
            benchmark.rebalance(i, day, set(signals))
        results = []
        for portfolio in (basket, benchmark):
            if not started:
                results.append(Result([], self.config.budget, []))
                continue
            end = portfolio.terminal_value(terminal)
            equity = [r.equity for r in portfolio.rebalances] + [end]
            results.append(Result(portfolio.rebalances, end, [b / a - 1 for a, b in zip(equity, equity[1:])]))
        return results


def simulate(market: Market, config: Config = Config(), last_close_exit: bool = False) -> Result:
    return Run(market, config, last_close_exit).run()[0]


def simulate_benchmark(market: Market, config: Config = Config(), last_close_exit: bool = False) -> Result:
    return Run(market, config, last_close_exit).run()[1]
