"""Corporate-action factors and their checks (PIT Amendment 2 §3, Amendment 3). f: price; g: share basis."""
from __future__ import annotations

import csv
import io
import re
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from itertools import combinations
from math import prod

from .aborts import PitAbort, PitError, Problem, Reason
from .bhavcopy import SERIES, valid_execution, valid_observation
from .identity import canonical, untagged
from .monthly_lists import name_key
from .reader import Kind, read_all, read_purpose
from .views import Event

SHARE_BASIS = ("split", "bonus", "capital_reduction")
EXPORT_HEADER = ["SYMBOL", "COMPANY NAME", "SERIES", "PURPOSE", "FACE VALUE", "EX-DATE", "RECORD DATE",
                 "BOOK CLOSURE START DATE", "BOOK CLOSURE END DATE"]
COVERAGE = (date(2012, 4, 1), date(2023, 3, 31))
MOVED_DAYS = 60
TOL = 0.005 + 1e-12
DISTRIBUTION_LIMITS = (0.5, 2.0)  # A5 §1
MAX_DIVIDEND, MAX_RATIO = 0.2, 20  # A5 §6
MAX_BASIS_GAP = 0.02  # A5 §11


def _error(reason, detail, action=None):
    return PitError(Problem(reason, detail, action.symbol if action else None, action.ex_date if action else None))


def purpose_kinds(purpose):
    """The event types an export PURPOSE names, or None if any part of it cannot be read (A4, A5)."""
    readings = read_purpose(purpose)
    return None if readings is None else [r.kind for r in readings]


@dataclass(frozen=True)
class Action:
    """Sourced terms: a typed record, or an export row's own PURPOSE text (A5 §4)."""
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
    revises: date | None = None        # ex-date that a dated official revision replaces
    separate_evidence: str | None = None  # official source showing a similar record is a separate event
    row: str | None = None             # the export PURPOSE this record reads or replaces
    part: str = ""                     # the part of a compound `row` it covers, in the row's words (A12, 8)
    from_text: bool = False
    with_cash: bool = False            # a capital reduction with cash on a name that keeps trading
    parts: tuple = ()                  # the payments a summed dividend holds, for A3 §11
    listed_twice: tuple = ()           # amounts two rows list and that count once (A5 §19)
    if_trading: bool = False           # a scheme row on a name that keeps trading: known only once it has


def _validate(x):
    positive = (x.old_shares, x.new_shares, x.a, x.b, x.issue_price, x.face_value, x.amount, x.percent)
    if any(v is not None and v <= 0 for v in positive) or (x.premium is not None and x.premium < 0):
        raise _error(Reason.MISSING_TERMS, f"{x.kind.value}: non-positive term", x)
    if not x.source or x.ex_date is None:
        raise _error(Reason.UNDOCUMENTED_EVENT, f"{x.kind.value}: no source or ex-date", x)


def _need(x, *values):
    if any(v is None for v in values):
        raise _error(Reason.MISSING_TERMS, f"{x.kind.value}: terms missing", x)


def _cash(x):
    """Rupees per share, or None if the terms do not give it."""
    if x.amount is not None:
        return x.amount
    if x.percent is not None and x.face_value is not None:
        return x.percent / 100 * x.face_value
    return None


def _dividend(x):
    _validate(x)
    if x.amount is None:
        _need(x, x.percent, x.face_value, x.face_value_source)
    elif not x.currency_stated:
        _need(x, x.announcement)
    return _cash(x)


def covers(spans, first, last):
    """Do the (from, to) spans cover every day first..last?"""
    need = first
    for a, b in sorted(spans):
        if a <= need:
            need = max(need, b + timedelta(days=1))
    return need > last


class RowHistory:
    """Every export row of a security, matched through symbol changes or by the exact company name (A5 §9)."""

    def __init__(self, rows, symbol_changes, key=None):
        # without bars to tell holders apart, every holder of a symbol shares one history
        self.key = key or (lambda symbol, on: untagged(canonical(symbol, on, symbol_changes)))
        self.by_symbol, self.by_name = {}, {}
        self.owner, self.by_owner = {}, {}  # a row's source -> its company; company -> its entries (Amendment 12, 4)
        for r in rows:
            entry = (r["ex_date"], r["purpose"], r.get("source"))
            self.by_symbol.setdefault(self.key(r["symbol"], r["ex_date"]), set()).add(entry)
            self.by_name.setdefault(name_key(r["company"]), set()).add(entry)

    def own(self, security, on, purpose, source=None):
        if source:
            self.owner[source] = security
        self.by_owner.setdefault(security, set()).add((on, purpose, source))

    def of(self, row):
        symbol, mine = self.key(row["symbol"], row["ex_date"]), row.get("security")
        found = self.by_symbol.get(symbol, set()) | self.by_name.get(name_key(row["company"]), set())
        found = {x for x in found if self.owner.get(x[2], mine) == mine} | self.by_owner.get(mine, set())
        return sorted({x[:2] for x in found})


_FACE_WORDS = r"spli?t|sub-?division|consolidat"


def face_value_on(day, column, history, retrieved):
    """(face value on `day`, None), or (None, why a document is needed). A5 §9."""
    if retrieved is None:
        return None, "export retrieval date not recorded"
    try:
        current = float(column)
    except ValueError:
        return None, "no FACE VALUE in the export"
    splits = {}  # date -> {(from, to)}
    for on, purpose in history:
        if not day <= on <= retrieved:
            continue
        readings = read_purpose(purpose)
        if readings is None:
            return None, f"unreadable row on {on}: {purpose}"
        found = {(x.new_shares, x.old_shares) for x in readings if x.kind is Kind.SPLIT and x.old_shares}
        if any(x.kind is Kind.REDUCTION for x in readings):
            return None, f"capital reduction on {on}"
        if not found and re.search(_FACE_WORDS, purpose, re.I):
            return None, f"split without both values on {on}: {purpose}"
        if found:
            splits.setdefault(on, set()).update(found)
    if day in splits:
        return None, "split on the day itself"
    if any(len(v) > 1 for v in splits.values()):
        return None, "two different splits on one date"
    chain = [next(iter(splits[on])) for on in sorted(splits)]
    ends = [new for _, new in chain]
    if chain and (ends[-1] != current or any(a != old for a, (old, _) in zip(ends, chain[1:]))):
        return None, f"split chain {chain} does not end at the column value {current:g}"
    return (chain[0][0] if chain else current), None


def text_action(x, row, history, spans):
    """(Action, face-value log or None): the export row as its own source (A5 §4, §9)."""
    face, log = None, None
    par_or_premium = x.kind is Kind.RIGHTS and (x.premium is not None or x.at_par)
    if par_or_premium or (x.kind is Kind.DIVIDEND and x.percent is not None):
        retrieved = row.get("retrieved")
        if retrieved and not covers(spans, row["ex_date"], retrieved):
            face, why = None, "exports do not cover the day through the retrieval date"
        else:
            face, why = face_value_on(row["ex_date"], row["face_value"], history.of(row), retrieved)
        if face is not None and x.par_value is not None and x.par_value != face:
            face, why = None, f"stated par {x.par_value:g} differs from the face value {face:g}"
        log = {"symbol": row["symbol"], "ex_date": row["ex_date"].isoformat(), "row": row["purpose"],
               "face_value": face, "why": why}
    premium = 0.0 if x.at_par and x.premium is None else x.premium
    return Action(row["symbol"], x.kind, row["ex_date"], row["source"], component=x.component, amount=x.amount,
                  percent=x.percent, old_shares=x.old_shares, new_shares=x.new_shares, a=x.a, b=x.b,
                  issue_price=x.issue_price, premium=premium, face_value=face,
                  face_value_source=None if face is None else f"{row['source']}: FACE VALUE and split chain",
                  row=row["purpose"], from_text=True), log


_MARK = r"(?:/|&|\+|,|\band\b|\bplus\b)"  # the separators of the reader


def _without(text, part):
    """`text` without `part`, which must stand once between its ends or separators; else None."""
    found = [(text[:m.start()], text[m.end():]) for m in re.finditer(re.escape(part), text)
             if re.search(rf"(?:^|{_MARK})\s*$", text[:m.start()], re.I) and re.match(rf"\s*(?:$|{_MARK})", text[m.end():], re.I)]
    if len(found) != 1:
        return None
    before, after = found[0]
    return "/".join(x for x in (re.sub(rf"\s*{_MARK}?\s*$", "", before, flags=re.I),
                                re.sub(rf"^\s*{_MARK}?\s*", "", after, flags=re.I)) if x)


def unnamed(purpose, records):
    """
    Amendment 12, 8: what is left of a row once the parts its typed records name are taken out. None if a record
    must name its part and does not, or if a part or what is left cannot be read.
    """
    read = read_all(purpose)
    several = read is None or len(read[0]) > 1  # an unreadable text may name several events
    for t in records:  # beside a meeting, "no effect" may be about either
        if not t.part and (several or (t.kind is Kind.NO_EFFECT and read[0] and read[1])):
            return None
    if any(not t.part for t in records):
        return ""
    for part in dict.fromkeys(t.part for t in records):
        one = read_all(part)
        purpose = _without(purpose, part)
        if purpose is None or (len(one[0]) > 1 if one else read is not None):  # a part is one event, or a text nobody can read
            return None
    return None if purpose and read_purpose(purpose) is None else purpose


def tells_face_value(purpose):
    """Does a PURPOSE show `face_value_on` a change of the face value, or leave it unknown?"""
    readings = read_purpose(purpose)
    return (readings is None or any(x.kind in (Kind.SPLIT, Kind.REDUCTION) for x in readings)
            or bool(re.search(_FACE_WORDS, purpose, re.I)))


def harmless(purpose):
    """Does a PURPOSE read as nothing that can change a holding or a price?"""
    return {x.kind for x in read_purpose(purpose) or ()} == {Kind.NO_EFFECT}


def linked_reduction(pairs):
    """
    A5 §18 over one row's [(Reading, Action)]: a face-value cut and a consolidation that share a value are
    ordered by it, and the cut leaves the share count unchanged.
    """
    cuts = [i for i, (x, _) in enumerate(pairs) if x.kind is Kind.REDUCTION]
    joins = [i for i, (x, _) in enumerate(pairs) if x.kind is Kind.SPLIT and x.old_shares]
    if len(cuts) != 1 or len(joins) != 1:
        return pairs
    cut, join = pairs[cuts[0]][0], pairs[joins[0]][0]
    old, new = join.new_shares, join.old_shares  # face values: a consolidation raises them
    if cut.face_to is None or cut.face_to >= cut.face_from or new <= old or not (
            cut.face_to == old or new == cut.face_from):
        return pairs
    first = cut.face_to == old  # the order changes no factor: the cut's f is 1
    out = list(pairs)
    out[cuts[0]] = (cut, replace(out[cuts[0]][1], old_shares=1, new_shares=1, order=1 if first else 2))
    out[joins[0]] = (join, replace(out[joins[0]][1], order=2 if first else 1))
    return out


def occurrences(rows):
    """{(security, ex-date, PURPOSE): rows in whichever export file holds the most}. rows carry "file"."""
    out = {}
    for (_, *key), n in Counter((r["file"], r["security"], r["ex_date"], r["purpose"]) for r in rows).items():
        out[tuple(key)] = max(n, out.get(tuple(key), 0))
    return out


def day_dividends(payments):
    """
    A5 §10 over one security's text-read dividends on one date. payments: [(row, Action)], one per payment.
    -> (actions, rows ignored for having no amount, why a document is needed or None).
    """
    def stated(a):
        return a.amount is not None or a.percent is not None

    ignored, kept = [], []
    for purpose, a in payments:
        if not stated(a) and any(q != purpose and stated(b) and b.component == a.component for q, b in payments):
            ignored.append(purpose)
        else:
            kept.append((purpose, a))
    amounts = {}  # rupees -> {row: its payments of that amount}
    for row, a in kept:
        if _cash(a) is not None:
            amounts.setdefault(round(_cash(a), 9), {}).setdefault(row, []).append(a)
    twice, clash = [], None
    for amount, rows in amounts.items():
        found = [a for payments_of in rows.values() for a in payments_of]
        if len(rows) < 2 or all(a.component for a in found):
            continue
        if len(rows) > 2 or any(sum(r == row for r, _ in kept) > 1 for row in rows):
            clash = "one amount in more than two rows or payments, one without a stated type"
            continue
        one = next((x for x in found if x.component), found[0])
        row = next(r for r, payments_of in rows.items() if one in payments_of)
        kept = [(r, a) for r, a in kept if not any(a is x for x in found)] + [(row, one)]
        twice.append(amount)

    def marked(actions):
        return [replace(actions[0], listed_twice=tuple(twice)), *actions[1:]] if twice else actions

    untyped = [(p, a) for p, a in kept if not a.component]
    typed = {}
    for p, a in kept:
        if a.component:
            typed.setdefault((a.component, a.amount, a.percent), a)
    actions = [a for _, a in untyped] + list(typed.values())
    if not untyped or len(actions) < 2:
        return marked(actions), ignored, clash
    if clash or any(_cash(a) is None for a in actions) or len({k[0] for k in typed}) != len(typed):
        return marked(actions), ignored, clash  # a missing term, or two amounts of one type: aborts further on
    return marked([replace(actions[0], amount=round(sum(map(_cash, actions)), 9), percent=None, component="",
                    face_value=None, face_value_source=None, parts=tuple(actions))]), ignored, None


def same_day_bases(actions, p):
    """
    The two price factors of an undocumented day, else None. A dividend with a split, consolidation or bonus
    (A5 §11): (per pre-event share, per post-event share). A dividend with rights (§17): (dividend first,
    rights first).
    """
    dividends = [x for x in actions if x.kind is Kind.DIVIDEND]
    others = [x for x in actions if x.kind is not Kind.DIVIDEND]
    if not (dividends and len(others) == 1 and others[0].kind in (Kind.SPLIT, Kind.BONUS, Kind.RIGHTS)
            and all(x.basis is None and x.order is None for x in actions)):
        return None
    total = sum(_dividend(x) for x in dividends)
    other, share = others[0], total / p
    if other.kind is not Kind.RIGHTS:
        g = factor(other, p)[1]
        return (1 - share) * g, g - share
    # at or below a price of zero the right lapses, so a dividend that big stays zero or less
    return (1 - share) * factor(other, p - total)[0], factor(other, p)[0] - share


def distributes(x):
    """Is its whole price effect OPEN/P (the A2 demerger row, extended by A5 §1)?"""
    return (x.kind in (Kind.DEMERGER, Kind.DISTRIBUTION_IN_KIND) or (x.kind is Kind.RIGHTS and x.partly_paid)
            or (x.kind is Kind.REDUCTION and x.with_cash))


def _documented_g(x):
    return x.old_shares / x.new_shares if x.old_shares and x.new_shares else None


def keeps_trading(rows, sessions, on):
    """A valid observation on one of the 5 sessions after the ex-date session (A5 §1)."""
    start = bisect_left(sessions, on)
    return any(day in rows and valid_observation(rows[day]) for day in sessions[start + 1:start + 6])


def review_flags(group, p):
    """(flag, detail) for text-read terms that need a sourced confirmation (A5 §6)."""
    out = []
    dividends = sum(_cash(x) or 0 for x in group if x.from_text and x.kind is Kind.DIVIDEND)
    if dividends > MAX_DIVIDEND * p:
        out.append(("dividend_over_20pct", f"dividend {dividends} against prior close {p}"))
    for x in group:
        if not x.from_text:
            continue
        ratio = 0
        if x.kind is Kind.BONUS and x.a and x.b:
            ratio = x.a / x.b
        elif x.kind is Kind.SPLIT and x.old_shares and x.new_shares:
            ratio = max(x.old_shares / x.new_shares, x.new_shares / x.old_shares)
        if ratio > MAX_RATIO:
            out.append(("ratio_over_20", f"{x.kind.value} ratio {ratio:g}"))
    return out


def factor(action, p, open_price=None):
    """(f, g) for one event; p is the adjusted prior close, open_price the (possibly delayed) ex open."""
    x = action

    def need(*values):
        _need(x, *values)

    _validate(x)
    if distributes(x):
        if open_price is None:
            raise _error(Reason.NO_OPEN_WITHIN_5, "no ex-date or delayed open supplied", x)
        f, g = open_price / p, _documented_g(x)
        low, high = DISTRIBUTION_LIMITS
        if x.kind is not Kind.DEMERGER and g is None and not low <= f <= high:
            raise _error(Reason.UNCLEAR_SHARE_COUNT, f"OPEN/P = {f:.6f} with an undocumented share count", x)
        return f, g or 1.0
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
        need(x.a, x.b)
        price = x.issue_price
        if price is None:
            need(x.premium, x.face_value, x.face_value_source)
            price = x.face_value + x.premium
        f = 1.0 if price >= p else (x.b * p + x.a * price) / (x.a + x.b) / p
    elif x.kind is Kind.DIVIDEND:
        amount = _dividend(x)
        if amount >= p:
            raise _error(Reason.DIVIDEND_GE_PRICE, f"dividend {amount} >= prior close {p}", x)
        f = 1 - amount / p
    elif x.kind is Kind.NO_EFFECT:
        f = 1.0
    else:
        raise _error(Reason.UNSUPPORTED_EVENT, x.kind.value, x)
    return f, (f if x.kind.value in SHARE_BASIS else 1.0)


def _covered(x, p):
    """g of an event whose price effect a demerger's OPEN/P already holds (A3 §4)."""
    if distributes(x):
        _validate(x)
        return _documented_g(x) or 1.0
    if x.kind.value in SHARE_BASIS or x.kind is Kind.UNCLASSIFIED:
        return factor(x, p)[1]  # unsupported kinds and missing share terms still abort
    _validate(x)
    return 1.0


def _head(actions):
    """The record whose OPEN/P prices the day: a demerger if there is one, else another distribution."""
    found = [x for x in actions if distributes(x)]
    return next((x for x in found if x.kind is Kind.DEMERGER), found[0] if found else None)


def combine(actions, p, open_price=None):
    """All events of one security on one session -> (f, g)."""
    if len(actions) == 1:
        return factor(actions[0], p, open_price)
    head = _head(actions)
    if head:
        f, g = factor(head, p, open_price)
        return f, g * prod(_covered(x, p) for x in actions if x is not head)
    dividends = [x for x in actions if x.kind is Kind.DIVIDEND]
    if len(dividends) > 1:
        if not all(x.component for x in dividends):
            raise _error(Reason.MISSING_TERMS, "several dividends and one has no stated type", dividends[0])
        for kind in {x.component for x in dividends}:
            same = [x for x in dividends if x.component == kind]
            if len({_cash(x) for x in same}) > 1 and not any(x.separate_evidence for x in same):
                raise _error(Reason.UNRESOLVED_RECORDS, f"two {kind} dividends of different amounts", same[0])
        if len(dividends) == len(actions):
            total = sum(_dividend(x) for x in dividends)
            return factor(replace(dividends[0], amount=total, percent=None, currency_stated=True), p)
    bases = same_day_bases(actions, p)
    if bases:
        pre, post = bases
        if min(pre, post) <= 0 or abs(pre - post) / min(pre, post) > MAX_BASIS_GAP:
            raise _error(Reason.SAME_DAY_BASIS,
                         f"factor {pre:.6f} (pre: dividend first), {post:.6f} (post: the other order): document needed",
                         dividends[0])
        return pre, factor(next(x for x in actions if x.kind is not Kind.DIVIDEND), p)[1]
    # 16: two ratios of one share count, so no order is needed
    if len(actions) == 2 and {x.kind for x in actions} == {Kind.BONUS, Kind.SPLIT}:
        (f1, g1), (f2, g2) = (factor(x, p) for x in actions)
        return f1 * f2, g1 * g2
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
    shares = [x.order for x in actions if x.kind in (Kind.SPLIT, Kind.BONUS)]
    for d in dividends if shares else []:
        if d.basis not in ("pre", "post") or not d.announcement:
            raise _error(Reason.SAME_DAY_BASIS, "dividend share basis not announced", d)
        if (d.order > min(shares)) if d.basis == "pre" else (d.order < max(shares)):
            raise _error(Reason.SAME_DAY_ORDER, f"{d.basis}-event dividend ordered on the wrong side", d)
    # applied one by one at the running price, adjacent dividends give 1 - (D1 + D2)/P
    f_total = g_total = 1.0
    for x in sorted(actions, key=lambda x: x.order):
        f, g = factor(x, p * f_total, open_price)
        f_total, g_total = f_total * f, g_total * g
    return f_total, g_total


def _terms(r):
    """What a record says happens, without where or when it was said."""
    out = replace(r, symbol="", source="", ex_date=None, announcement=None, announced=None, established_by=None,
                  basis=None, order=None, revises=None, separate_evidence=None, spos_circular=None, row=None, part="",
                  from_text=False, parts=(), listed_twice=(), if_trading=False)
    if r.kind in (Kind.SPLIT, Kind.REDUCTION) and r.old_shares and r.new_shares:
        return replace(out, old_shares=round(r.old_shares / r.new_shares, 9), new_shares=1)
    if r.kind in (Kind.BONUS, Kind.RIGHTS) and r.a and r.b:
        out = replace(out, a=round(r.a / r.b, 9), b=1)
        price = r.issue_price
        if price is None and r.premium is not None and r.face_value is not None:
            price = r.premium + r.face_value
        if r.kind is Kind.RIGHTS and price is not None:
            out = replace(out, issue_price=round(price, 9), premium=None, face_value=None, face_value_source=None)
        return out
    cash = _cash(r) if r.kind is Kind.DIVIDEND else None
    if cash is None:
        return out
    return replace(out, amount=round(cash, 9), percent=None, face_value=None, face_value_source=None,
                   currency_stated=True)


def _dated(r):
    return bool(r.announced and r.ex_date and r.announced < r.ex_date and r.established_by in ("circular", "bc"))


def resolve_records(records):
    """One security's records for one ex-date: duplicates once, else the latest dated circular/Bc record."""
    groups = {}
    for r in records:
        groups.setdefault((r.ex_date, r.kind, r.component), []).append(r)

    out = []
    for group in groups.values():
        named = {(r.row, r.part) for r in group if r.part and r.kind is not Kind.NO_EFFECT}
        if len(named) > len({row for row, _ in named}):  # two events, neither the other's duplicate nor its revision
            raise _error(Reason.UNRESOLVED_RECORDS, "two parts of one row have the same type: one record must cover "
                         "both", group[0])
        if len({_terms(r) for r in group}) == 1:
            merged = {}
            for name in ("basis", "order", "announcement", "separate_evidence", "revises"):
                stated = {getattr(r, name) for r in group} - {None}
                if len(stated) > 1 and name in ("basis", "order", "revises"):
                    raise _error(Reason.UNRESOLVED_RECORDS, f"duplicate records disagree on {name}", group[0])
                merged[name] = next((getattr(r, name) for r in group if getattr(r, name) is not None), None)
            best = next((r for r in group if _dated(r)), group[0])
            out.append(replace(best, currency_stated=any(r.currency_stated for r in group), **merged))
            continue
        dated = [r for r in group if _dated(r)]
        latest = [r for r in dated if r.announced == max(d.announced for d in dated)]
        if not latest or len({_terms(r) for r in latest}) > 1:
            raise _error(Reason.UNRESOLVED_RECORDS, "conflicting records with no latest dated one", group[0])
        out.append(latest[0])
    return out


def _same_type(a, b):  # an unstated dividend type cannot be told apart from any other
    return a.kind is b.kind and (a.component == b.component or not a.component or not b.component)


def _near(a, b):
    """Same type, different ex-dates within 60 days, and the same terms (two reductions whatever theirs)."""
    return (_same_type(a, b) and 0 < (b.ex_date - a.ex_date).days <= MOVED_DAYS
            # A4: two capital reductions this close need evidence even when their ratios differ
            and (a.kind is Kind.REDUCTION or replace(_terms(a), component="") == replace(_terms(b), component="")))


def _by_date(records):
    return sorted((p for r in records for p in r.parts or (r,) if p.ex_date), key=lambda r: r.ex_date)


def export_repeats(records):
    """[(kind, first ex-date, second)]: two export rows that A5 §15 counts as two events."""
    return list(dict.fromkeys((a.kind.value, a.ex_date, b.ex_date) for a, b in combinations(_by_date(records), 2)
                              if a.from_text and b.from_text and a.kind is not Kind.NO_EFFECT and _near(a, b)))


def moved_ex_dates(records):
    """(kept, problems) for one security's records of one type on different ex-dates (A3 §11)."""
    whole, records = records, [p for r in records for p in r.parts or (r,)]
    dropped, clashes = set(), []
    for new in records:
        for old in records:
            if old is new or not _same_type(old, new) or new.revises != old.ex_date:
                continue
            if not (_dated(new) and new.announced < old.ex_date):
                clashes.append((old, new, "revision not announced before both ex-dates"))
            elif old.separate_evidence or new.separate_evidence:
                clashes.append((old, new, "evidence both of a revision and of separate events"))
            else:
                dropped.add(id(old))
    kept = [r for r in records if id(r) not in dropped]
    for a, b in combinations(sorted(kept, key=lambda r: r.ex_date), 2):
        if (_near(a, b) and a.kind is not Kind.NO_EFFECT  # A11, 18
                and not (a.from_text and b.from_text)  # A5 §15: two export rows are two events
                and not (a.separate_evidence or b.separate_evidence)):
            clashes.append((a, b, "no revision and no evidence of two events"))
    kept = []
    for r in whole:
        gone = [p for p in r.parts or (r,) if id(p) in dropped]
        if len(gone) < len(r.parts or (r,)):
            kept.append(r)
            clashes += [(p, p, "one payment of a summed dividend is revised") for p in gone]
    problems = [Problem(Reason.MOVED_EX_DATE, f"{x.kind.value} on {a.ex_date} and {b.ex_date}: {why}",
                        x.symbol, x.ex_date) for a, b, why in clashes for x in (a, b)]
    return kept, list(dict.fromkeys(problems))


def cross_check(prevclose, p, f, open_price, share_f=None, raw=None, weekend=None, weekend_after=1.0):
    """
    f: the documented factor for this date or None; share_f: the factor of a share-basis event.
    raw: last raw close, if events since then make it differ from p. weekend: latest weekend-session close
    after it; weekend_after: factors of events since that weekend. Returns the references PREVCLOSE matched.
    """
    def near(reference, by_factor=False):
        ratio = prevclose / reference
        return abs(ratio - 1) <= TOL or (by_factor and f is not None and abs(ratio / f - 1) <= TOL)

    matched = ["adjusted"] if near(p, True) else []
    if raw is not None and near(raw):
        matched.append("raw")
    if weekend is not None:
        if near(weekend, True):
            matched.append("weekend")
        if weekend_after != 1.0 and near(weekend * weekend_after):
            matched.append("weekend adjusted")
    if not matched:
        raise _error(Reason.UNMATCHED_FACTOR if f is None else Reason.PREVCLOSE_MISMATCH,
                     f"PREVCLOSE/P = {prevclose / p:.6f}")
    if share_f is not None and (share_f <= 0.8 or share_f >= 1.25) and (open_price / p - 1) * (share_f - 1) <= 0:
        raise _error(Reason.DIRECTION, f"OPEN/P = {open_price / p:.6f} against factor {share_f:.6f}")
    return matched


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
    start = bisect_left(sessions, ex_date)  # a non-session ex-date moves to the next session
    for delay, day in enumerate(sessions[start:start + 6]):
        row = rows.get(day)
        if row and valid_execution(row):
            return day, row.open, delay
        if row and valid_observation(row):
            raise _error(Reason.NO_VALID_OPEN, f"close without a valid open on {day}")
    raise _error(Reason.NO_OPEN_WITHIN_5, f"no valid open within 5 sessions of {ex_date}")


def read_action_export(text, also=frozenset()):
    """
    Equity-series rows of an NSE export, and those of the series in `also`. PURPOSE is kept as text; terms are
    supplied separately. An ex-date "-" is None (A12, 6).
    """
    table = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    try:
        if not table or table[0] != EXPORT_HEADER or any(len(r) != len(EXPORT_HEADER) for r in table):
            raise ValueError("header or row width")
        out = []
        for number, cells in enumerate(table[1:], start=2):
            f = dict(zip(EXPORT_HEADER, cells))
            if f["SERIES"] not in SERIES and f["SERIES"] not in also :
                continue
            out.append({"symbol": f["SYMBOL"], "company": f["COMPANY NAME"], "series": f["SERIES"],
                        "purpose": f["PURPOSE"].strip(), "row": number, "face_value": f["FACE VALUE"].strip(),
                        "ex_date": None if f["EX-DATE"] == "-" else datetime.strptime(f["EX-DATE"], "%d-%b-%Y").date()})
    except ValueError as exc:
        raise PitAbort([Problem(Reason.SCHEMA, f"corporate-action export: {exc}")]) from exc
    return out


def list_names(lists, security_of):
    """security -> the names the monthly lists give it."""
    company = {}
    for m in lists:
        for symbol, name in m.named:
            company.setdefault(security_of(symbol, m.as_of), set()).add(name_key(name))
    return company


def whose(row, among, company, security_of):
    """
    The one of the companies in `among` a row means, or None (Amendment 12, 4). The export uses later symbols for
    earlier events, so everyone who ever has the symbol may be meant and the exact company name decides; if it fits
    several, the one whose ISIN traded under the symbol that session.
    """
    if len(among) < 2:
        return next(iter(among), None)
    on, symbol = row["ex_date"], row["symbol"]

    def trading(names):
        return getattr(security_of, "trading", lambda names, on: set())(names, on) if on else set()

    fits = {s for s in among if name_key(row["company"]) in company.get(s, ())}
    if len(fits) > 1:
        fits &= trading([symbol])
    elif (fits and any(s not in company for s in trading(getattr(security_of, "names", lambda x: [x])(symbol)) - fits)
          and security_of.last[next(iter(fits))] < on):
        return None  # it had stopped for good, and the one trading that day has no name on any list to rule it out
    return next(iter(fits)) if len(fits) == 1 else None


def map_action_rows(rows, security_of, lists, symbol_changes, stated=None):
    """
    (mapped, problems, logged). lists: every monthly list and the frozen list, as MonthlyList. An unmatched
    row aborts only if its symbol or company name is on one of them; the rest are logged (A3 §10).
    stated: {(symbol, ex-date, PURPOSE): the company whose ISIN a typed record that quotes the row states}.
    """
    symbols = {name for m in lists for s in m.symbols for name in (s, canonical(s, m.as_of, symbol_changes))}
    names = {name_key(n) for m in lists for n in m.names}
    unsplit = [name_key(n) for m in lists for n in m.unsplit_names]
    mapped, problems, logged = [], [], []
    holders = getattr(security_of, "holders", lambda symbol: set())
    company = list_names(lists, security_of)
    for r in rows:
        security = security_of(r["symbol"], r["ex_date"])
        among = holders(r["symbol"]) | ({security} - {None})
        key = name_key(r["company"])
        if among and COVERAGE[0] <= r["ex_date"] <= COVERAGE[1]:
            means = whose(r, among, company, security_of)
            said = (stated or {}).get((r["symbol"], r["ex_date"], r["purpose"]))
            said = said if said in among else None  # the record itself aborts then
            if said and (means or said) == said or means and not said:
                mapped.append({**r, "security": said or means})
            elif harmless(r["purpose"]):
                logged.append(r)
            else:  # scoped, unlike an unmatched row (Amendment 6, answer 11)
                problems += [Problem(Reason.UNMATCHED_SYMBOL, "the symbol has had several holders and the company name "
                                     f"and the records do not agree on one: {r['purpose']}", r["symbol"], r["ex_date"],
                                     security=s) for s in sorted(among)]
        elif security is not None:
            mapped.append({**r, "security": security})
        elif not COVERAGE[0] <= r["ex_date"] <= COVERAGE[1]:
            logged.append(r)  # no price in the window can take its factor
        elif ({r["symbol"], canonical(r["symbol"], r["ex_date"], symbol_changes)} & symbols
              or key and (key in names or any(u.startswith(key + " ") for u in unsplit))):
            problems.append(Problem(Reason.UNMATCHED_ACTION_ROW, r["purpose"], r["symbol"], r["ex_date"]))
        else:
            logged.append(r)
    return mapped, problems, logged


def check_action_coverage(spans):
    """spans: (first, last) date each action export was requested for."""
    need, end = COVERAGE
    for first, last in sorted(spans):
        if first <= need:
            need = max(need, last + timedelta(days=1))
    if need <= end:
        raise PitAbort([Problem(Reason.ACTION_COVERAGE, f"no action export covering {need}")])


@dataclass(frozen=True)
class SecurityEvents:
    events: list      # views.Event, dated by ex-date or delayed open
    problems: list    # each carries symbol and date, for gate()
    demergers: list   # A2 §3 demerger report rows
    flagged: list     # days with a >40% gap that documented review cleared
    priors: list      # P and its age in sessions on every ex-date (A2 §3)
    prevclose_matches: list  # which close PREVCLOSE matched, where there was more than one (A3 §§1-2)
    idle: list = field(default_factory=list)  # ex-dates of no-effect records dropped (A4: each is logged)
    bases: list = field(default_factory=list)  # A5 §11 and §17 cases, with both factors
    twice: list = field(default_factory=list)  # A5 §19 cases


def security_events(symbol, rows, sessions, actions, weekend=None, reviews=None, held=lambda day: False,
                    confirmed=frozenset()):
    """
    Walk one security's sessions in order: resolve records, take P (adjusted by earlier events), find the
    delayed open, compose same-day events and cross-check every day against PREVCLOSE.
    rows: {session: Row}; actions: typed terms for this security only; weekend: {date: Row} of weekend
    special sessions, used for the PREVCLOSE check and nothing else; confirmed: {(ex_date, review flag)}.
    """
    weekend, reviews = weekend or {}, reviews or {}
    events, problems, demergers, flagged, priors, matches = [], [], [], [], [], []
    skip, share_at, bases, twice = set(), {}, [], []

    def record(exc, day):
        problems.append(replace(exc.problem, symbol=symbol, on=day))

    def review(group, p, day):
        for amount in (v for x in group for v in x.listed_twice):
            over = amount > MAX_BASIS_GAP * p
            twice.append({"symbol": symbol, "ex_date": day, "amount": amount, "over_2pct": over})
            if over:
                problems.append(Problem(Reason.UNRESOLVED_RECORDS, "document needed: an amount two rows list "
                                        "is over 2% of the prior close", symbol, day))
        for flag, detail in review_flags(group, p):
            if not any((x.ex_date, flag) in confirmed for x in group):
                problems.append(Problem(Reason.REVIEW_UNCONFIRMED, f"{flag}: {detail}", symbol, day))

    def check(row, p, f, share_f, day):
        since = [d for d in weekend if last[0] < d < day and valid_observation(weekend[d])]
        close = weekend[max(since)].close if since else None
        after = prod(e.f for e in events if max(since) < e.effective < day) if since else 1.0
        raw = last[1] if p != last[1] else None
        matched = cross_check(row.prevclose, p, f, row.open, share_f, raw, close, after)
        if raw is not None or since:
            matches.append({"symbol": symbol, "day": day, "matched": matched})

    # same-date records first, then moved ex-dates on the official dates, then non-sessions roll forward
    dated = {}
    for a in actions:
        dated.setdefault(a.ex_date, []).append(a)
    if dated.pop(None, None):  # undocumented: no date to place it on
        problems.append(Problem(Reason.UNDOCUMENTED_EVENT, "action without an ex-date", symbol))
    resolved = []
    for ex_date, group in dated.items():
        try:
            resolved += resolve_records(group)
        except PitError as exc:
            record(exc, ex_date)
    resolved, moved = moved_ex_dates(resolved)
    problems += [replace(p, symbol=symbol) for p in moved]
    by_ex_date = {}
    for a in resolved:
        day = a.ex_date
        if sessions[0] < day <= sessions[-1]:
            day = sessions[bisect_left(sessions, day)]
        by_ex_date.setdefault(day, []).append(a)

    last = None  # (day, close, session index) of the latest valid observation
    for index, day in enumerate(sessions):
        row = rows.get(day)
        observed = bool(row) and valid_observation(row)
        if last:
            p = last[1]
            for e in events:
                if last[0] < e.effective < day:
                    p *= e.f
            today = prod(e.f for e in events if e.effective == day)  # a delayed demerger landing today
            try:
                if day in by_ex_date and day not in skip:
                    group, opening, effective = by_ex_date[day], None, day
                    priors.append({"symbol": symbol, "ex_date": day, "p": p, "age_sessions": index - last[2]})
                    first = _head(group)
                    demerger = first is not None
                    later = []
                    if demerger:
                        effective, opening, delay = demerger_open(day, sessions, rows)
                        later = sorted(d for d in by_ex_date if day < d <= effective)
                    for d in [day, *later]:
                        review(by_ex_date[d], p, d)
                    both = None if first else same_day_bases(group, p)
                    if both:
                        event = next(a.kind.value for a in group if a.kind is not Kind.DIVIDEND)
                        bases.append({"symbol": symbol, "ex_date": day, "event": event,
                                      "pre": both[0], "post": both[1]})
                    f, g = combine(group, p, opening)
                    # OPEN/P already holds later actions' price effect; only their share basis is kept
                    shares = [(d, prod(_covered(a, p) for a in by_ex_date[d])) for d in later]
                    skip.update(later)
                    events.append(Event(effective, f, g))
                    events += [Event(d, 1.0, share) for d, share in shares if share != 1.0]
                    total = g * prod(share for _, share in shares)
                    share_f = total if total != 1.0 else None
                    if demerger:
                        covered = [(a.kind.value, d) for d in [day, *later] for a in by_ex_date[d] if a is not first]
                        demergers.append({"symbol": symbol, "ex_date": day, "p": p, "open": opening, "f": f,
                                          "open_date": effective, "delay_sessions": delay,
                                          "spos_circular": first.spos_circular, "covered": covered})
                    if effective != day:
                        share_at[effective], share_f = share_f, None
                    if row:
                        check(row, p, f, share_f, day)
                elif row:
                    check(row, p, today if today != 1.0 else None, share_at.get(day), day)
                if observed and row.open > 0:
                    today = prod(e.f for e in events if e.effective == day)
                    if missing_action_check(row.open, today, p, held(day), reviews.get(day)):
                        flagged.append(day)
            except PitError as exc:
                record(exc, day)
        elif day in by_ex_date:  # no close it could adjust, but the share count of a claim changes (A12, 12)
            try:
                shares = prod(_covered(a, 1.0) for a in by_ex_date[day]
                              if a.kind not in (Kind.DIVIDEND, Kind.RIGHTS, Kind.NO_EFFECT))
                if shares != 1.0:
                    events.append(Event(day, shares, shares))
            except PitError as exc:
                record(exc, day)
        if observed:
            last = (day, row.close, index)
    return SecurityEvents(events, problems, demergers, flagged, priors, matches, bases=bases, twice=twice)
