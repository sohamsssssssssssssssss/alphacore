"""
Registry #17 simulator (protocol §§1-6, Amendments 2 and 3). Selection, sizing and the cost model are
#14's own functions; this file supplies their inputs from point-in-time data and applies the holding rules.

"""
from __future__ import annotations

import sys
from bisect import bisect_left, bisect_right
import math
from dataclasses import asdict, dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (_BACKEND / "sandbox", _BACKEND / "experiments"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))

from basket_backtest import CASH_TARGET_FRACTION, MIN_TRADE_FRACTION, _rebalance_step  # noqa: E402
from engines.cost_model import CostModel  # noqa: E402
from momentum_12_1 import LOOKBACK_SESSIONS, eligibility, signal  # noqa: E402

from . import actions as ac  # noqa: E402
from .aborts import PitAbort, Problem, Reason  # noqa: E402
from .bhavcopy import valid_execution, valid_observation  # noqa: E402
from .inputs import Config, Rebalance, Result  # noqa: E402
from .views import ADV_SESSIONS, holding_after, impact_adv, passes_raw_checks  # noqa: E402

GATE_INVESTED = (0.99, 1.00)
CONSIDERATION = ("cancelled", "cash", "swap", "reduction")


def stop(reason, detail, security=None, on=None):
    return PitAbort([Problem(reason, detail, security, on)])


def cash_reductions(market, security):
    return [c for c in market.cessations.get(security, [])
            if c.kind == "reduction" and c.cash_per_share and c.effective]


def agrees(action, record):
    """Does a typed reduction say what the ledger's cash reduction says (Amendment 6, answer 9)?"""
    return bool(action.with_cash and action.old_shares and action.new_shares
                and math.isclose(action.new_shares / action.old_shares, record.ratio))


def trading_cash_reduction(market, security, record, through=None):
    """A cash reduction on a name that keeps trading, reading no session after `through`."""
    sessions = market.sessions if through is None else market.sessions[:bisect_right(market.sessions, through)]
    return bool(record.kind == "reduction" and record.cash_per_share and record.effective
                and ac.keeps_trading(market.rows.get(security, {}), sessions, record.effective))


def action_records(market, through=None):
    """
    security -> its actions plus one per ledger capital reduction without cash, or with cash on a name that
    keeps trading (A5 §1). Records of one reduction are merged, replaced or refused by the ordinary rules
    (A3 §11), never by closeness alone. A record that exists only for a name that keeps trading is judged on the
    sessions up to `through` (A2 §12, A6 answer 1); None reads them all, for checks and reports.
    """
    out = {s: [a for a in v if not a.if_trading or _keeps(market, s, a.ex_date, through)]
           for s, v in market.actions.items()}
    for security, records in market.cessations.items():
        ledger = {c.effective for c in cash_reductions(market, security)}
        out[security] = [a for a in out.get(security, []) if not (a.kind is ac.Kind.REDUCTION and a.ex_date in ledger)]
        out.setdefault(security, []).extend(
            ac.Action(security, ac.Kind.REDUCTION, c.effective, c.source, old_shares=1 if c.ratio > 0 else None,
                      new_shares=c.ratio if c.ratio > 0 else None, with_cash=bool(c.cash_per_share))
            for c in records if c.kind == "reduction" and c.effective
            and (trading_cash_reduction(market, security, c, through) if c.cash_per_share else c.ratio > 0))
    return out


def _keeps(market, security, on, through):
    sessions = market.sessions if through is None else market.sessions[:bisect_right(market.sessions, through)]
    return ac.keeps_trading(market.rows.get(security, {}), sessions, on)


def undecided(market, security):
    """Dates whose factor exists only if the name kept trading, which only later sessions show."""
    return ([c.effective for c in cash_reductions(market, security)] + list(market.scheme_dates.get(security, ()))
            + [a.ex_date for a in market.actions.get(security, []) if a.if_trading])


def _without_idle_records(actions):
    """(records, ex-dates dropped): a no-effect record changes nothing, so it must not need a same-day order."""
    out, idle = [], []
    for a in actions:
        (idle if a.kind is ac.Kind.NO_EFFECT else out).append(a)
    busy, dropped = {a.ex_date for a in out}, []
    for a in idle:
        if a.ex_date in busy:
            dropped.append(a.ex_date)
        else:
            busy.add(a.ex_date)
            out.append(a)
    return out, sorted(dropped, key=lambda d: d or date.min)


def security_events(market, security, held=lambda day: False, through=None):
    actions, dropped = _without_idle_records(action_records(market, through).get(security, []))
    got = ac.security_events(security, market.rows[security], market.sessions, actions,
                             weekend=market.weekend.get(security), held=held,
                             confirmed=market.confirmed.get(security, frozenset()),
                             reviews={d: v for (s, d), v in market.reviews.items() if s == security})
    return replace(got, idle=[{"symbol": security, "ex_date": d} for d in dropped],
                   problems=got.problems + _record_conflicts(market, security))


def _record_conflicts(market, security):
    """Amendment 6, answers 2 and 9; Amendment 7 (swaps)."""
    out, rows = [], market.rows[security]
    for c in market.cessations.get(security, []):
        ends = c.kind in ("cash", "cancelled", "swap") or (c.kind == "reduction" and not c.ratio and not c.cash_per_share)
        last = c.effective
        if c.kind == "swap" and last:  # nothing may trade on a swap session (A10 §1); an effective session may (A11, 2)
            last = last - timedelta(days=1) if c.legal else _session(market.sessions, last)
        if ends and last and any(last < d <= market.terminal and valid_observation(r) for d, r in rows.items()):
            # undated: a held name's later darkness would consult the record, whenever it was bought
            out.append(Problem(Reason.CONFLICTING_EVIDENCE, f"trades after its {c.kind} record took effect on "
                               f"{c.effective}", security))
    for c in cash_reductions(market, security):
        for a in market.actions.get(security, []):
            if a.kind is ac.Kind.REDUCTION and a.ex_date == c.effective and not agrees(a, c):
                out.append(Problem(Reason.CONFLICTING_EVIDENCE, "typed record disagrees with the ledger reduction",
                                   security, c.effective))
    return out


def _session(sessions, day):
    """The session on which something dated `day` takes effect."""
    i = bisect_left(sessions, day)
    return sessions[i] if i < len(sessions) else day


def _observed(market, s, first, last):
    """Sessions in (first, last] on which s has a valid observation."""
    rows, sessions = market.rows.get(s, {}), market.sessions
    return [d for d in sessions[bisect_right(sessions, first):bisect_right(sessions, last)]
            if d in rows and valid_observation(rows[d])]


def waits(market, record):
    """Is this a swap into a company that had not listed when the old shares stopped (Amendment 10 §2)?"""
    if record.kind != "swap" or not record.listing_date or not record.effective:
        return False
    effective = _session(market.sessions, record.effective)
    return (_session(market.sessions, record.listing_date) > effective
            and not _observed(market, record.acquirer, date.min, effective))


def placed(market):
    """
    The market with the swap records dated as the rules read them. A swap whose old shares trade past the legal
    date takes effect on its swap session (Amendment 10 §1); without a single one it stays as it is, and the record
    checks abort. Shares and cash are not usable before that session, nor new shares before the one after F (§2).
    """
    sessions, out = market.sessions, {}
    for s, records in market.cessations.items():
        out[s] = []
        for c in records:
            if c.kind == "swap" and c.effective and not c.legal:
                legal = _session(sessions, c.effective)
                if _observed(market, s, legal, market.terminal):
                    stops = {_session(sessions, on) for x in records if x.kind == "suspension"
                             and (on := x.effective or x.suspended)}
                    stops = {d for d in stops if d > legal}
                    if len(stops) == 1:
                        on = stops.pop()
                        c = replace(c, legal=c.effective, effective=on, share_date=c.share_date and max(c.share_date, on),
                                    cash_date=c.cash_date and max(c.cash_date, on))
            if c.share_date and waits(market, c):
                first = next(iter(_observed(market, c.acquirer, c.effective, sessions[-1])), c.listing_date)
                i = bisect_right(sessions, first)
                c = replace(c, share_date=max(c.share_date, sessions[i] if i < len(sessions)
                                              else max(first, sessions[-1]) + timedelta(days=1)))
            out[s].append(c)
    return replace(market, cessations=out)


def open_cases(market, held, ranks):
    """
    Amendment 10 §6 and Amendment 11, 17: a Problem per open case of a security held or ranked on or after `from`.
    held: security -> last day it counts as held; ranks: security -> last rank date it counts as ranked at.
    """
    out = []
    for s, cases in sorted(market.open_cases.items()):
        for c in cases:
            since = _session(market.sessions, c.since) if c.since else market.sessions[0]
            if max(held.get(s, date.min), ranks.get(s, date.min)) >= since:
                out.append(Problem(Reason.OPEN_CASE, f"{c.event}: {c.missing}", s, since, case=(c.event, c.missing)))
    return out


class Data:
    """A market with its per-security events, and the point-in-time lookups the rules ask for."""

    def __init__(self, market, events=None):
        self.m = market
        self.events = events if events is not None else {s: security_events(market, s).events for s in market.rows}
        self.index = {d: i for i, d in enumerate(market.sessions)}
        self._elig, self._events, self._delayed = {}, {}, {}
        self.listed, bad = {}, set()  # acquirer of a swap that waits for it -> its first close F
        for c in (c for records in market.cessations.values() for c in records if waits(market, c)):
            if closes := _observed(market, c.acquirer, c.effective, market.sessions[-1]):
                self.listed[c.acquirer] = closes[0]
                i = bisect_left(market.sessions, c.listing_date)
                if closes[0] not in market.sessions[i:i + 6]:  # no valid F, whoever's record says so (A10 §2)
                    bad.add(c.acquirer)
        for s in bad:
            del self.listed[s]

    def events_at(self, s, asof):
        """s's events as they could be known on `asof`."""
        days = undecided(self.m, s)
        kept = tuple(_keeps(self.m, s, d, asof) for d in days)
        if kept == tuple(_keeps(self.m, s, d, None) for d in days):
            return self.events.get(s, [])
        if (s, kept) not in self._events:
            self._events[s, kept] = security_events(self.m, s, through=asof).events
        return self._events[s, kept]

    def holder_asof(self, s, day):
        """
        The as-of date for adjusting a holding of s at day's open. Only the terminal mark reads later sessions
        (A6 answer 1, reading).
        """
        return self.m.sessions[-1] if day == self.m.terminal else day

    def effective_on_execution(self, s, day):
        """
        Amendment 8: the Problem if s, held into the execution at `day`, has a factor there that only later
        trades decide: a date on or before `day`, no trade after it yet, and its 5 sessions not all passed.
        """
        for c in self.m.cessations.get(s, []):  # A11, 1: only a later trade shows that the shares were not yet swapped
            if (c.legal and self.session(c.legal) < day < c.effective
                    and not _observed(self.m, s, self.session(c.legal), day)):
                return Problem(Reason.EFFECTIVE_ON_EXECUTION, "held into an execution with no trade since the legal "
                               "date of its swap, then traded again", s, day)
        i = self.index[day]
        if not any(0 <= i - bisect_left(self.m.sessions, d) < 5 and not _keeps(self.m, s, d, day)
                   for d in undecided(self.m, s)):
            return None
        return Problem(Reason.EFFECTIVE_ON_EXECUTION, "held into an execution before trading decides whether a "
                       "factor on or before it applies", s, day)

    def observed(self, s, day):
        row = self.m.rows.get(s, {}).get(day)
        return bool(row) and valid_observation(row)

    def tradeable(self, s, day):
        row = self.m.rows[s].get(day)
        return bool(row) and valid_execution(row)

    def open(self, s, day):
        return self.m.rows[s][day].open

    def shares_after(self, s, shares, after, through, asof):
        return holding_after(shares, self.events_at(s, asof), after, through)

    def carry(self, s, day):
        """(value per current share at day's open, source date): last close x every factor since it."""
        for i in range(self.index[day] - 1, -1, -1):
            source = self.m.sessions[i]
            if self.observed(s, source):
                # a price moves by f where a holding moves by 1/f
                asof = self.holder_asof(s, day)
                return self.m.rows[s][source].close / self.shares_after(s, 1.0, source, day, asof), source
        raise stop(Reason.CARRY_UNDOCUMENTED, "no earlier close at all", s, day)

    def closed_from(self, s, day):
        return any(d >= day and valid_observation(r) for d, r in self.m.rows.get(s, {}).items())

    def adv(self, s, rank, day, held, used=None, short=None):
        start = self.history_start(s, day)
        rows = {d: r for d, r in self.m.rows[s].items() if d >= start}
        asof = self.holder_asof(s, day) if held else day
        got = impact_adv(rows, self.m.sessions, self.events_at(s, asof), rank, day, held=held)
        sessions = self.m.sessions
        # since a listing, only while fewer than 63 sessions exist, traded or not (A11, 7)
        young = start != self.listed.get(s) or bisect_right(sessions, rank) - bisect_left(sessions, start) < ADV_SESSIONS
        if got is None and held and start > date.min and young and s not in self.eligible(rank)[0]:  # a sale (answer 6)
            since = [d for d in sessions[bisect_left(sessions, start):bisect_right(sessions, rank)]
                     if self.observed(s, d)]
            if 1 <= len(since) < ADV_SESSIONS:
                if short is not None:
                    short.append((s, len(since)))
                return sum(rows[d].qty * self.share_basis(s, d, day, asof) for d in since) / len(since)
        if got is None:
            raise stop(Reason.NO_ADV, "no complete 63-session ADV window to cost a trade", s, day)
        if used is not None and got[1] != self.m.sessions[bisect_right(self.m.sessions, rank) - 1]:
            used.append((s, got[1]))
        return got[0]

    def history_start(self, s, day):
        """
        The effective date of the last cash reduction s has resumed from by `day`; nothing earlier is used
        (A6). For a company that listed while a swap waited for it, its first close (A11, 7). Eligibility
        needs no cut: the 5 sessions without trading already break any window across it.
        """
        start = self.listed.get(s, date.min)
        for c in self.m.cessations.get(s, []):
            if (c.kind == "reduction" and c.cash_per_share and c.effective and c.effective > start
                    and not trading_cash_reduction(self.m, s, c, day)
                    and any(self.observed(s, d) for d in self.m.sessions[
                        bisect_left(self.m.sessions, c.effective) + 6:bisect_right(self.m.sessions, day)])):
                start = c.effective
        return start

    def eligible(self, rank):
        """(eligible ids, ids ordered best signal first, ties by the symbol of the rank date)."""
        if rank not in self._elig:
            self._elig[rank] = self._eligibility(rank)
        return self._elig[rank]

    def _eligibility(self, rank):
        i = self.index[rank]
        if i < LOOKBACK_SESSIONS:
            return frozenset(), []
        window = self.m.sessions[i - LOOKBACK_SESSIONS:i + 1]
        closes, volumes, ids = {}, {}, {}
        for s in self.m.members[rank]:
            rows = self.m.rows.get(s, {})
            if rank not in rows:
                continue
            events = self.events_at(s, rank)
            # total-return close anchored at the start; as-traded value is kept for the ADV rule
            adjusted = {d: rows[d].close / _factors(events, d) for d in window if self.observed(s, d)}
            symbol = rows[rank].symbol
            ids[symbol] = s
            closes[symbol] = adjusted
            volumes[symbol] = {d: rows[d].close * rows[d].qty / v for d, v in adjusted.items()}
        if not ids:
            return frozenset(), []
        index = pd.DatetimeIndex(window)
        closes = pd.DataFrame({k: pd.Series(v, dtype=float) for k, v in _stamped(closes).items()}).reindex(index)
        volumes = pd.DataFrame({k: pd.Series(v, dtype=float) for k, v in _stamped(volumes).items()}).reindex(index)
        names, _ = eligibility(closes, volumes, rank)
        if not names:
            return frozenset(), []
        score = signal(closes, rank)
        order = sorted(names, key=lambda n: (-float(score[n]), n))
        return frozenset(ids[n] for n in names), [ids[n] for n in order]

    def failed_rules(self, rank):
        """{symbol: the eligibility rules it failed, or "unavailable"} for listed names (protocol §2)."""
        names, i, out = self.eligible(rank)[0], self.index[rank], {}
        window = self.m.sessions[max(0, i - LOOKBACK_SESSIONS):i + 1]
        index = pd.DatetimeIndex(window)
        for s in sorted(self.m.members[rank] - names):
            rows = self.m.rows.get(s, {})
            if rank not in rows:
                out[s] = ["unavailable"]
                continue
            events = self.events_at(s, rank)
            closes = {d: rows[d].close / _factors(events, d) for d in window if self.observed(s, d)}
            volumes = {d: rows[d].close * rows[d].qty / v for d, v in closes.items()}
            frames = [pd.DataFrame(_stamped({s: x}), dtype=float).reindex(index) for x in (closes, volumes)]
            failed = eligibility(*frames, rank)[1]["failed"]
            out[rows[rank].symbol] = [rule for rule, n in failed.items() if n]
        return out

    def resumed(self, s, previous, day):
        """
        Did a capital reduction with cash on s, not keeping trading, take effect since the execution at
        `previous` and s trade again by `day`? Then A4 §9 applies from the effective date (A5, last case).
        """
        for c in self.m.cessations.get(s, []):
            if not (c.kind == "reduction" and c.cash_per_share and c.effective and previous <= self.session(c.effective) < day
                    and not trading_cash_reduction(self.m, s, c, day)):
                continue
            record = replace(c, kind="swap", acquirer=s)
            if not self.traded_since(record, s, day):
                continue
            if self.session(c.effective) == previous:
                raise stop(Reason.CONFLICTING_EVIDENCE, "capital reduction effective on an execution day: "
                           "entitlement at that open is not stated", s, previous)
            self.usable(record, s)
            return True
        return False

    def usable(self, record, s):
        """Aborts if s trades again, after its own cash reduction, before the share date of the new shares (A5, last case)."""
        valued = self.acquirer_close(record, s)[0]
        first = next(d for d in self.m.sessions[bisect_right(self.m.sessions, valued):] if self.observed(s, d))
        if record.share_date and record.share_date > first:
            raise stop(Reason.CONFLICTING_EVIDENCE, "trades again before the share date of the new shares", s, first)

    def first_close_is_ex(self, record, s):
        """
        Of s dark at the mark: does its own cash reduction come after the mark and not after its first close there? Then
        the cash counts as well as that close (A12, answer 5). A close before the reduction still holds the cash.
        """
        mark, on = self.m.terminal, self.session(record.effective)
        return on > mark and not any(d < on for d in _observed(self.m, s, mark, on))

    def consideration(self, s, day, spent=(), resumed=False, exits=False):
        """
        The record that has replaced s's shares by `day`, or None. Only asked when s has no observation.
        A capital reduction with cash is returned as a swap into s itself (A4 §9); `spent` holds those applied.
        `exits`: the sensitivity, which sells shares that resumed at their last close, before a cancellation (A2 §1).
        """
        records = [c for c in self.m.cessations.get(s, []) if c.kind in CONSIDERATION]
        for c in records:  # A12, 10: which new shares it means is not documented
            if c.kind == "swap" and c.acquirer == s:
                if any(x.kind == "reduction" and x.effective and c.effective
                       and self.session(x.effective) == self.session(c.effective) for x in records):
                    raise stop(Reason.SAME_DAY_ORDER, "capital reduction on the session of a swap that names the company "
                               "itself", s, c.effective)
                raise stop(Reason.NO_ACQUIRER_CLOSE, "the swap names the company itself as acquirer", s, c.effective or day)
        if any(not c.effective for c in records):  # ignored, it would let the position fall to 0
            raise stop(Reason.MISSING_TERMS, "consideration record without a legal effective date", s, day)
        # whatever their order, and also if the swap is booked before the cancellation (A12, answer 4)
        if any(c.kind == "swap" for c in records) and (ends := self.cancellations(s, date.max)):
            raise stop(Reason.CONFLICTING_EVIDENCE, "a swap record and a cancellation", s, ends[0].effective)
        if found := self.paid_and_cancelled(s):
            raise PitAbort([found])
        cancelled = self.cancellations(s, day)
        if exits and resumed:
            records, cancelled = [c for c in records if c not in cancelled], []
        due = [c for c in records if c.effective <= day]
        if cancelled:  # documented cancellation overrides any delisting label; a swap or cash record stopped above
            ends = min(self.session(c.effective) for c in cancelled)
            before = [c for c in cash_reductions(self.m, s) if c.effective <= day and self.session(c.effective) <= ends
                      and not trading_cash_reduction(self.m, s, c, day)]
            paid = [c for c in before if (s, c.effective) not in spent]
            if any(self.session(c.effective) == ends for c in paid):
                raise stop(Reason.SAME_DAY_ORDER, "capital reduction and cancellation on one session", s, ends)
            dark = [c for c in before if not self.traded_since(replace(c, kind="swap", acquirer=s), s, day)]
            if any(self.between(s, c.effective, ends, day) for c in dark):
                raise stop(Reason.CONFLICTING_EVIDENCE, "a further record after its capital reduction", s, ends)
            # not to who bought after it; a holder at the mark had the shares before any later one
            paid = [c for c in paid if resumed or c in dark or c.effective > self.m.terminal]
            if not paid:
                return replace(cancelled[0], kind="cancelled")
            records, due = paid, paid  # its cash is kept (A12, 11); the checks of a reduction follow
        # competing records of one consideration, judged on all of them so a later one changes no earlier value
        if len({(c.kind, c.effective, c.cash_per_share, c.cash_date, c.ratio, c.acquirer, c.share_date, _extra(c))
                for c in records if c.kind in ("cash", "swap")}) > 1:
            raise stop(Reason.CONFLICTING_EVIDENCE, "two different considerations", s, day)
        due = [c for c in due if c.kind != "reduction"
               or (c.cash_per_share and not trading_cash_reduction(self.m, s, c, day))]
        if not due:
            return None  # a reduction without cash is the capital-reduction action; counted there, once
        # same terms, different documents (A9 §10): a confirmation settles it; else the one that aborts
        record = (next((c for c in due if c.basis_confirmed.strip()), None)
                  or next((c for c in due if self.off_basis(c, s)),
                          due[0]))
        terms = {(c.kind, c.cash_per_share, c.cash_date, c.ratio, c.acquirer, c.share_date) for c in due}
        if len(terms) > 1:
            raise stop(Reason.CONFLICTING_EVIDENCE, "two different considerations", s, day)
        own = record.kind == "reduction"
        if own:
            if (s, record.effective) in spent:
                return None
            if any(a.ex_date and self.session(a.ex_date) == self.session(record.effective) and a.kind is not ac.Kind.REDUCTION
                   for a in self.m.actions.get(s, [])):
                raise stop(Reason.CONFLICTING_EVIDENCE, "another action on the effective date of a capital reduction "
                           "with cash: entitlement is not stated", s, day)
            others = [a.ex_date for a in self.m.actions.get(s, []) if a.kind is ac.Kind.REDUCTION and a.ex_date
                      and not (a.ex_date == record.effective and agrees(a, record))]
            others += [c.effective for c in self.m.cessations.get(s, []) if c.kind == "reduction" and c.effective
                       and (c.effective != record.effective if c.cash_per_share else c.ratio > 0)]
            if any(abs((other - record.effective).days) <= ac.MOVED_DAYS for other in others):
                raise stop(Reason.CONFLICTING_EVIDENCE, "capital reduction with cash and another reduction record "
                           "within 60 days", s, day)
            record = replace(record, kind="swap", acquirer=s)
        missing = (not record.source
                   or (record.kind == "cash" and (record.cash_per_share <= 0 or record.cash_date is None))
                   or (record.kind == "swap" and (record.ratio <= 0 or not record.acquirer or record.share_date is None
                                                  or (record.cash_per_share and record.cash_date is None))))
        if missing:
            raise stop(Reason.MISSING_TERMS, f"{record.kind}: insufficient evidence", s, day)
        if cancelled:  # the cash alone: the new shares are worth 0 from the cancellation, and need no close
            return replace(record, kind="cash")
        if own and not resumed and self.traded_since(record, s, day):
            if not self.first_close_is_ex(record, s):
                return None  # it resumed, so this is no longer consideration for a frozen holding
            self.usable(record, s)
        # after the checks above, which compare the dates as documented (A12, 1)
        if record.kind == "swap" and self.session(record.share_date) < (on := self.session(record.effective)):
            record = replace(record, share_date=on)
        return record

    def cancellations(self, s, day):
        """The records that cancel s's shares without consideration by `day`."""
        return [c for c in self.m.cessations.get(s, []) if c.effective and c.effective <= day and (
            c.kind == "cancelled" or (c.kind == "reduction" and not c.ratio and not c.cash_per_share))]

    def paid_and_cancelled(self, s):
        """The Problem if s has both a cash record and a cancellation, whatever their order (A13, 2)."""
        paid = [c for c in self.m.cessations.get(s, []) if c.kind == "cash" and c.effective]
        ends = self.cancellations(s, date.max)
        if not (paid and ends):
            return None
        rows = self.m.rows.get(s, {})
        row = rows.get(max((d for d in rows if d <= paid[0].effective), default=None))
        cash = ", ".join(f"cash record effective {c.effective}, {c.cash_per_share} a share" for c in paid)
        gone = ", ".join(f"cancellation effective {c.effective}, source: {c.source}" for c in ends)
        return Problem(Reason.CONFLICTING_EVIDENCE, f"{row.symbol if row else s}, ISIN {row.isin if row else s}: {cash}; {gone}",
                       s, ends[0].effective)

    def acquirer_close(self, record, s):
        """
        (date, close) valuing a swap: the effective date, else the first of the next 5 sessions (A4 §8b). For an
        acquirer not yet listed they count from the listing date (A10 §2); listed after the data ends, it is worth 0.
        """
        sessions, on = self.m.sessions, record.effective
        given = {self.session(c.listing_date) for records in self.m.cessations.values() for c in records
                 if c.acquirer == record.acquirer and waits(self.m, c)}
        if any(on < x for x in given - {record.listing_date and self.session(record.listing_date)}):
            raise stop(Reason.CONFLICTING_EVIDENCE, "records do not agree on when the acquirer lists", s, on)
        if waits(self.m, record):
            on = self.session(record.listing_date)
            before = [d for d in _observed(self.m, record.acquirer, record.effective, on) if d < on]
            if before:
                raise stop(Reason.CONFLICTING_EVIDENCE, "acquirer trades before its documented listing date", s, before[0])
            if on > sessions[-1]:
                return on, 0.0
        first = bisect_left(sessions, on)
        for day in sessions[first:first + 6]:
            row = self.m.rows.get(record.acquirer, {}).get(day)
            if row and valid_observation(row):
                return day, row.close
        raise stop(Reason.NO_ACQUIRER_CLOSE, "acquirer has no valid close on the legal effective date or the 5 "
                   "sessions after", s, record.effective)

    def traded_since(self, record, s, day):
        """Has s a valid observation after the close that values its own capital reduction, up to `day`?"""
        if not self.closed_from(s, record.effective):
            return False
        valued = self.acquirer_close(record, s)[0]
        return any(self.observed(s, d)
                   for d in self.m.sessions[bisect_right(self.m.sessions, valued):bisect_right(self.m.sessions, day)])

    def session(self, day):
        return _session(self.m.sessions, day)

    def bought_on_date(self, record, s, executions, entered):
        """
        Amendment 9 §8 and §10: the Problem if s's own reduction, about to convert a holding, took effect at an
        execution, or some of the holding was bought or delivered (`entered`) on or after its effective date.
        """
        day = self.session(record.effective)
        if record.acquirer != s or (day not in executions and entered.get(s, date.min) < day):
            return None
        return Problem(Reason.EFFECTIVE_ON_EXECUTION, "shares bought or delivered on or after the effective date of "
                       "its capital reduction with cash, then converted", s, day)

    def unordered(self, record, s):
        """
        Amendment 9 §7: the Problem if a claim and a corporate action take effect on one session and are not ordered:
        a date is on a closed day, or the action changes a share count the ratio may or may not already include.
        """
        if problem := self.off_basis(record, s) or self.inside_delayed_open(record, s):
            return problem
        # a swap session known only from notices dated on a closed day (A10 §1) is ordered like a closed-day date
        notices = [on for c in self.m.cessations.get(s, []) if c.kind == "suspension"
                   and (on := c.effective or c.suspended) and self.session(on) == record.effective]
        loose = bool(record.legal) and not any(on in self.index for on in notices)
        own, pairs = record.acquirer == s, []  # (the record's date, whose action, closed-day rule, ordinary rule)
        if record.kind == "swap":
            pairs.append((record.share_date, record.acquirer, True, False))
            if not own:  # up to F, a confirmed basis settles the order (A10 §2)
                pairs.append((self.claim_after(record, s), record.acquirer, True, not waits(self.m, record)))
        if record.kind != "cancelled" and not own:  # the mark adjusts the old shares up to a later effective date
            pairs.append((record.effective, s, record.effective > self.m.terminal, True))
        for day, who, closed, ordinary in pairs:
            for d, counts, scheme in self._dated(who):
                if self.session(d) != self.session(day) or (own and d == record.effective):
                    continue
                if (closed and (loose and day == record.effective or not (d in self.index and day in self.index))) or (
                        ordinary and counts and not (scheme and who == s)):  # its own row is the record's (A5 §1)
                    return Problem(Reason.SAME_DAY_ORDER, f"claim from {s}: the action dated {d} and the record's "
                                   f"date {day} take effect on one session", who, d)  # CASES shows the action's date
        return None

    def inside_delayed_open(self, record, s):
        """
        Amendment 9 §10: the Problem if a claim takes effect, or its shares arrive, between the ex-date of a
        demerger or distribution and the later open that prices it.
        """
        if record.kind == "cancelled":
            return None
        checks = [(s, record.effective)]
        if record.kind == "swap":
            checks += [(record.acquirer, self.claim_after(record, s)), (record.acquirer, record.share_date)]
        for who, day in checks:
            if who not in self._delayed:
                self._delayed[who] = security_events(self.m, who).demergers if who in self.m.rows else []
            for x in self._delayed[who]:
                if who == s == record.acquirer and self.session(x["ex_date"]) == self.session(record.effective):
                    continue  # its own reduction is not a factor on its own claim (A8)
                if day and self.session(x["ex_date"]) <= self.session(day) < x["open_date"]:
                    return Problem(Reason.SAME_DAY_ORDER, f"claim from {s}: {day} falls between the ex-date "
                                   f"{x['ex_date']} of {who} and the open that prices it", who, x["ex_date"])
        return None

    def after_record(self, record, s, day):
        """Amendment 9 §10: the Problem if s's holding changes between its record and the booking at `day`."""
        if record.kind == "cancelled" or record.acquirer == s:
            return None
        for e in self.events.get(s, []):
            if self.session(record.effective) < e.effective <= day and (e.f, e.g) != (1.0, 1.0):
                return Problem(Reason.CONFLICTING_EVIDENCE, f"an event dated {e.effective} changes the holding after "
                               f"the record of {record.effective}", s, e.effective)
        return None

    def undecided_at_mark(self, s, spent):
        """Amendment 9 §10: the Problem if the mark cannot tell whether s's own cash reduction is a claim."""
        mark = self.m.terminal
        for c in cash_reductions(self.m, s):
            on = self.session(c.effective)
            if on > mark or (s, c.effective) in spent:
                continue
            keeps = trading_cash_reduction(self.m, s, c)
            if ((keeps and not trading_cash_reduction(self.m, s, c, mark))
                    or (not keeps and on == mark and self.observed(s, mark))):
                return Problem(Reason.EFFECTIVE_ON_EXECUTION, "capital reduction with cash that the terminal mark "
                               "cannot settle", s, on)
        return None

    def moved_while_owed(self, owed, converted, after, day):
        """
        Amendment 9 §10: a Problem for each company that others' claims owe shares of (`owed`) in the interval
        (after, day] in which its own record converts a holding (`converted`), or takes effect and would.
        """
        out = []
        through = None if day == self.m.terminal else day  # the mark may read later sessions (A6)
        for x in sorted(owed):
            due = [c.effective for c in self.m.cessations.get(x, []) if c.kind in CONSIDERATION and c.effective
                   and after is not None and after < self.session(c.effective) <= day
                   and not (c.kind == "reduction" and (c.ratio or c.cash_per_share)  # a corporate action instead
                            and (not c.cash_per_share or trading_cash_reduction(self.m, x, c, through)))]
            if x in converted or due:
                out.append(Problem(Reason.EFFECTIVE_ON_EXECUTION, "shares of a claim arrive in, or are due from, a "
                                   "company in the interval of its own record", x, min(due, default=day)))
        return out

    def off_basis(self, record, s):
        """
        Amendment 9 §9: the Problem if a share count changed between the document that states the terms and their
        effective date, or at any date if the document is undated, and nothing confirms the basis.
        """
        if record.kind == "cancelled":
            return None
        if problem := self.unknown_split(record, s):
            return problem
        if record.basis_confirmed.strip():
            return None
        since, effective = record.terms_dated, self.session(record.effective)
        swapped = record.kind == "swap" and record.acquirer != s
        own = record.kind == "reduction" or record.acquirer == s
        for who in [s] + [record.acquirer] * swapped:  # the acquirer's events touch the ratio only
            waited = who != s and waits(self.m, record)  # its events count up to and including F (A10 §2)
            if waited:
                effective = self.claim_after(record, s)
            for d, counts, scheme in self._dated(who):
                on = self.session(d)
                if since is None:  # written at any time; an own reduction on its effective session is the record
                    doubt = d >= self.m.sessions[0] and not (own and on == effective)
                else:
                    doubt = (since <= on < effective or effective < on <= since  # the latter: dated after both
                             or waited and on == effective)
                if not counts or not doubt:
                    continue
                if (scheme and who == s and abs((d - record.effective).days) <= ac.MOVED_DAYS
                        and not _keeps(self.m, s, d, None)):  # the record's own row, not read (A5 §1)
                    continue
                return Problem(Reason.MISSING_TERMS, f"claim from {s}: the share count of {who} changes on {d} "
                               "and no source confirms the basis of the terms", s, record.effective)
        return None

    def unknown_split(self, record, s):
        """
        Amendment 12, 12: the Problem if an ISIN change is the only sign of a share-count event between the terms and
        the close that values the claim or its delivery. A confirmed basis settles the changes up to the effective
        session, or F for an acquirer not yet listed.
        """
        swapped = record.kind == "swap" and record.acquirer != s
        for who in [s] + [record.acquirer] * swapped:
            dates = [(self.session(d), d) for d in sorted(self.m.link_dates.get(who, ()))]
            if not dates:
                continue
            settled = end = self.session(record.effective)
            if record.acquirer == s and record.share_date > self.m.terminal and self.closed_from(s, record.effective):
                end = max(end, self.valued_after_mark(record, s) or end)  # the close that values its undelivered shares
            if who != s:
                settled = self.session(self.claim_after(record, s))
                end = max(settled, self.acquirer_close(record, s)[0],
                          self.session(min(record.share_date or self.m.terminal, self.m.terminal)))
            for on, d in dates:
                if record.basis_confirmed.strip():
                    doubt = settled < on <= end
                else:
                    doubt = d >= self.m.sessions[0] if record.terms_dated is None else min(record.terms_dated, settled) <= on <= max(record.terms_dated, end)
                if doubt:
                    return Problem(Reason.MISSING_TERMS, f"claim from {s}: the ISIN of {who} changes on {d}, and no "
                                   "source says by what share ratio", s, record.effective)
        return None

    def _dated(self, s):
        """(date, changes a share count, is a scheme row) of everything that can act on s's shares."""
        for a in self.m.actions.get(s, []):
            if a.ex_date and a.kind is not ac.Kind.NO_EFFECT:
                yield a.ex_date, a.kind is not ac.Kind.DIVIDEND, False
        for c in self.m.cessations.get(s, []):
            if c.kind == "reduction" and c.effective:
                yield c.effective, True, False
        for d in self.m.scheme_dates.get(s, ()):
            yield d, True, True

    def claim_after(self, record, s):
        """
        The date after which acquirer factors act on the claim: a company's own reduction is not one of them, and
        for an acquirer not yet listed the ratio is that of F (A10 §2).
        """
        if waits(self.m, record):
            return self.listed.get(record.acquirer, self.session(record.listing_date))
        return self.session(record.effective) if record.acquirer == s else record.effective

    def unconfirmed(self, record, s, through, asof):
        """
        Amendment 8: the Problem if the acquirer has a factor on the claim, dated up to `through`, that trading
        up to `asof` does not confirm; else None.
        """
        acquirer, after = record.acquirer, self.claim_after(record, s)
        for d in sorted(undecided(self.m, acquirer)):
            if after < self.session(d) and d <= through and not _keeps(self.m, acquirer, d, asof):
                # dated by the factor: it is what CASES shows, and it falls inside the span the acquirer is in scope for
                return Problem(Reason.EFFECTIVE_ON_EXECUTION, f"claim from {s}: trading does not confirm the factor "
                               f"dated {d}, so the claim cannot be valued or counted", acquirer, d)
        return None

    def delivered(self, record, s, shares, asof):
        """New shares of a claim, in the share basis of its share date (A4 §8c)."""
        return shares * self.share_basis(record.acquirer, self.claim_after(record, s), record.share_date, asof)

    def share_basis(self, s, after, through, asof):
        """Multiplier that share-basis events in (after, through] put on a share count (A4 §8c)."""
        out = 1.0
        for e in self.events_at(s, asof):
            if after < e.effective <= through:
                out /= e.g
        return out

    def swap_value(self, record, s, asof):
        """
        Value of the new shares per old share: ratio x acquirer close, in the close's share basis, with the
        factors judged as of `asof`, the open that books the claim.
        """
        day, close = self.acquirer_close(record, s)
        if problem := self.unconfirmed(record, s, day, asof):
            raise PitAbort([problem])
        return record.ratio * self.share_basis(record.acquirer, self.claim_after(record, s), day, asof) * close

    def settle(self, record, s):
        """
        What the parts of a record on s pay per old share: [(part, [(session, what, amount)])], in the record's order
        (A10 §4, A11 12-15). Each aborts unless all of it is counted before the terminal mark.
        """
        start = self.session(record.effective)
        out = []
        # nothing counts before the close of F, but if the shares end at 0 documented cash still does (A11, 8)
        close = self.acquirer_close(record, s)[0] if waits(self.m, record) else date.min
        # documents of the same terms are judged together, whatever their order (A9 §10)
        since = {c.terms_dated for c in self.m.cessations.get(s, []) if c.kind == record.kind}

        def fail(reason, detail, on=None):
            raise stop(reason, f"{name}: {detail}", s, on or record.effective)

        for part in record.parts:
            name = "cash" if part.type == "cash" else f"security {part.isin} {part.series}"
            if part.type == "cash":
                counted = [(self.session(part.paid), "cash", part.amount)]
            else:
                pays = [(self.session(p.paid), p) for p in part.payments]
                if any(p.ex_date and (p.ex_date > p.paid or self.session(p.ex_date) < start) for _, p in pays):
                    fail(Reason.CONFLICTING_EVIDENCE, "a dividend whose ex-date is before the record or after its payment")
                closes = self.m.part_closes.get((part.isin, part.series), {})
                first = min((d for d in closes if d >= start), default=None)
                redeemed = [(on, p) for on, p in pays if p.type == "redemption"]
                back = min((on for on, _ in redeemed), default=None)
                if first and first == back:
                    fail(Reason.SAME_DAY_ORDER, "first close and redemption on one session", first)
                if first and (not back or first < back):
                    counted = [(first, "first close", part.units * closes[first])]
                    counts = [(on, p) for on, p in pays if p.type == "dividend" and p.ex_date <= first]
                elif len(redeemed) == 1:
                    counted, counts = [], [(on, p) for on, p in pays if on <= back]
                else:
                    fail(Reason.MISSING_TERMS, "no single settlement is documented")
                counted = sorted([*counted, *((on, p.type, part.units * p.amount) for on, p in counts)])
                settled = first if first and not (back and back < first) else back
                for d in sorted(self.m.part_events.get((part.isin, part.series), ())):  # A11, 15
                    on = self.session(d)
                    if record.basis_confirmed.strip():  # for the date the record takes effect, not for later events
                        doubt = start <= on <= settled
                    else:
                        doubt = any(d >= self.m.sessions[0] if x is None else min(x, start) <= on <= max(x, settled)
                                    for x in since)
                    if doubt:
                        fail(Reason.MISSING_TERMS, f"its share count may change on {d} and no source confirms the "
                             "basis of the units")
                for d, official in self.m.part_dividends.get((part.isin, part.series), {}).items():
                    paid = [p.amount for p in part.payments if p.ex_date == d]
                    for x in sorted(x for x in official if x is not None):  # each needs a payment of its own
                        if (match := next((y for y in paid if math.isclose(x, y)), None)) is not None:
                            paid.remove(match)
                        else:
                            paid = []
                            break
                    else:
                        if len(paid) >= official.count(None):
                            continue
                    if start <= self.session(d) <= settled:
                        fail(Reason.MISSING_TERMS, f"a dividend in the official file, ex {d}, is not among the "
                             "payments")  # A11, 13: every one counts
            if counted[0][0] < start:
                fail(Reason.CONFLICTING_EVIDENCE, "paid before the record takes effect")
            if max(counted[-1][0], close) >= self.m.terminal and not (
                    part.type == "cash" and close > self.m.sessions[-1] and counted[-1][0] < self.m.terminal):
                fail(Reason.MISSING_TERMS, "not settled by the terminal mark")
            out.append((name, counted))
        return out

    def paid_while_carried(self, record, s, day):
        """
        The Problem if a part is counted before `day`, an execution at which s is still carried at its old close,
        which holds the value of the part. Amendment 11, 8 decides this for an acquirer not yet listed only.
        """
        if waits(self.m, record) or not any(on < day for _, counted in self.settle(record, s) for on, _, _ in counted):
            return None
        return Problem(Reason.MISSING_TERMS, "a part is paid while the shares are still carried at an execution: the "
                       "rules do not say when it counts", s, record.effective)

    def new_shares_at_mark(self, record, s):
        """Value per old share of a claim not booked by the mark: effective after it, or with no close at all."""
        return self.swap_value(record, s, self.m.sessions[-1]) if self.closed_from(s, record.effective) else 0.0

    def valued_after_mark(self, record, s):
        """
        For new shares of s's own reduction not delivered by the mark: None if the booked value stands, else
        the first close after the mark, or False if there is none.
        """
        mark = self.m.terminal
        valued = self.acquirer_close(record, s)[0]
        later = [d for d in self.m.sessions if d > valued and self.observed(s, d)]
        if valued >= mark or any(d <= mark for d in later):
            return None
        return later[0] if later else False

    def valued_at_mark(self, record, s):
        """Is the close that values this swap on the mark or later? Then the claim is worth it (A12, 9)."""
        return self.acquirer_close(record, s)[0] >= self.m.terminal

    def ended(self, record, source, day):
        """
        Are these the new shares of a company's own reduction, cancelled by `day` (A12, 11)? Not if another record
        with proceeds came between: that aborts (A9 §10).
        """
        if record is None or record.acquirer != source or not (cancelled := self.cancellations(source, day)):
            return False
        return not self.between(source, record.effective, min(self.session(c.effective) for c in cancelled), day)

    def between(self, s, after, ends, day):
        """Does a record of s with proceeds take effect after `after`, up to the session `ends`?"""
        return any(c.effective and self.session(after) < self.session(c.effective) <= ends
                   and (c.kind in ("cash", "swap") or c.kind == "reduction" and c.cash_per_share
                        and not trading_cash_reduction(self.m, s, c, day))
                   for c in self.m.cessations.get(s, []))

    def cancelled_after_mark(self, s, spent):
        """
        Are the new shares of s's own reduction, dark at the mark, cancelled by the end of the data? Then they are worth
        0, delivered or not (A2 §1 terminal rule 1; A6, 8). Any other later record aborts: the two compete.
        """
        if self.observed(s, self.m.terminal):
            return False
        record = self.consideration(s, self.m.sessions[-1], spent)
        if record is not None and record.kind != "cancelled":
            raise stop(Reason.CONFLICTING_EVIDENCE, "a further record after its capital reduction", s, record.effective)
        return record is not None

    def undelivered_at_mark(self, claim, spent=()):
        """
        New shares of s's own reduction not delivered by the mark (answer 8): the booked value stands if s has a
        close after the valuing one by the mark, else they are worth its first close after the mark, or nothing.
        """
        record = claim["record"]
        s, end = record.acquirer, self.m.sessions[-1]
        if spent and self.cancelled_after_mark(s, spent):
            return 0.0
        later = self.valued_after_mark(record, s)
        if later is None:
            return claim["value"]
        if later is False:
            return 0.0
        if problem := self.unconfirmed(record, s, max(record.share_date, later), end):
            raise PitAbort([problem])
        shares = self.delivered(record, s, claim["shares"], end)
        shares = self.shares_after(s, shares, record.share_date, later, end)
        return shares / self.share_basis(s, later, record.share_date, end) * self.m.rows[s][later].close


def _extra(c):
    """The Amendment 10 terms of a record, without their sources."""
    return c.legal, c.listing_date, tuple(replace(p, source="", payments=tuple(replace(x, source="") for x in p.payments))
                                 for p in c.parts)


def _factors(events, day):
    out = 1.0
    for e in events:
        if e.effective <= day:
            out *= e.f
    return out


def _stamped(frame):
    return {k: {pd.Timestamp(d): v for d, v in series.items()} for k, series in frame.items()}


def schedule(data):
    """[(rank date, execution session)]: a month-end with no later session is skipped."""
    sessions = data.m.sessions
    return [(r, sessions[data.index[r] + 1]) for r in sorted(data.m.members) if data.index[r] + 1 < len(sessions)]


def started(data, config):
    """Schedule from the first month-end with enough eligible names; any later shortfall aborts."""
    out = []
    for rank, day in schedule(data):
        count = len(data.eligible(rank)[0])
        if count >= config.min_eligible:
            out.append((rank, day))
        elif out:
            raise stop(Reason.TOO_FEW_ELIGIBLE, f"{count} eligible names at {rank}", on=rank)
    if not out:
        raise stop(Reason.NEVER_STARTS, f"no month-end has {config.min_eligible} eligible names")
    return out


@dataclass
class Walk:
    held: dict       # security -> [(execution day, next execution or terminal)] the benchmark holds it
    cases: list      # case ledger: every held name that was ever without an observation at an execution
    problems: list
    uncredited: list = field(default_factory=list)  # acquirer events between a swap and delivery (A4 §8c)
    claims: list = field(default_factory=list)  # (acquirer, from, to) its price or share factor values a claim
    basis: list = field(default_factory=list)  # (security, from, to) its events put the terms of a record in doubt (A12, 2)


def walk(data, config, sensitivity=False):
    """
    Which securities the benchmark holds (a superset of the basket), from availability alone: no money and
    no return. Runs the carry, name-month, evidence and ADV checks on the way. The sensitivity run sells a
    name the first time it is dark at an execution, so it needs no consideration and no source (A4 §3).
    """
    plan = started(data, config)
    days = [day for _, day in plan] + [data.m.terminal]
    sessions, index = data.m.sessions, data.index
    held, shares_due, carried, gone, spent, pending = set(), [], {}, set(), set(), set()
    intervals, cases, problems, uncredited, claims, basis = {}, {}, [], [], [], []
    entered = {}  # security -> the last execution (or the mark) that added shares of it
    kept = {}  # security -> the last day it counts as held for an open case, beyond `intervals` (A11, 17)

    def attempt(fn, *args):
        try:
            return fn(*args)
        except PitAbort as exc:
            problems.extend(exc.problems)
            return None

    def settled(record, s):  # until a second security is settled, it is a claim on the shares of its company (A11, 17)
        parts = [p for p in record.parts if p.type == "security"]
        found = attempt(data.settle, record, s) or []
        for p, (_, counted) in zip(parts, [x for x in found if x[0] != "cash"]):
            if company := data.m.part_company.get((p.isin, p.series)):  # its own data can put the units in doubt
                claims.append((company, terms_from(record), counted[-1][0]))
            for company in data.m.part_issuers.get((p.isin, p.series), ()):
                kept[company] = max(kept.get(company, date.min), counted[-1][0])

    def starts(s):
        return [d for c in data.m.cessations.get(s, []) if (d := c.suspended or c.effective)]

    def seen(s, first, end):
        """A valid observation on a session in [first, end)."""
        return any(data.observed(s, d) for d in sessions[bisect_left(sessions, first):bisect_left(sessions, end)])

    def in_effect(s, day):  # A4 §4: started by `day` and not ended by trading since
        return any(d <= day and not seen(s, d, day) and not data.observed(s, day) for d in starts(s))

    def replaced(s, day):
        """Is s's holding replaced at this execution? Its problems are reported when the walk gets there."""
        try:
            record = data.consideration(s, day, spent)
            return record is not None and (record.kind != "swap" or data.acquirer_close(record, s)[0] < day)
        except PitAbort:
            return False

    def documents(record):  # an own reduction is asked for as a swap into the company, or as its cash
        kind = "reduction" if record.acquirer == record.security else record.kind
        return [c for c in data.m.cessations[record.security] if c.kind == kind]

    def terms_from(record):  # what the basis of the terms rests on, whatever the order of the documents (A9 §§9-10)
        return min(record.effective, *(c.terms_dated or sessions[0] for c in documents(record)))

    def rests_on(record, s, end):  # the scope of the terms (A12, 2): both companies, and a document dated later
        last = max(end, *(c.terms_dated or sessions[-1] for c in documents(record)))
        basis.extend((who, terms_from(record), last) for who in dict.fromkeys((s, record.acquirer or s)))

    def claimed(record):  # in scope from the effective date to delivery or the mark, the valuing close included
        mark, acquirer = data.m.terminal, record.acquirer
        end = min(record.share_date or mark, mark)
        if acquirer in data.m.rows:
            on = data.session(record.listing_date) if waits(data.m, record) else record.effective
            window = sessions[bisect_left(sessions, on):bisect_left(sessions, on) + 6]
            valued = next((d for d in window if data.observed(acquirer, d)), on)
            end = max(end, valued)
            if record.share_date and record.share_date > mark:  # undelivered: a later close may value it (A6, 8)
                later = sessions[bisect_right(sessions, valued):]
                end = max(end, next((d for d in later if data.observed(acquirer, d)), end))
        claims.append((record.acquirer, terms_from(record), end))
        rests_on(record, record.security, end)

    def confirmed(record, s, through, day):
        if problem := data.unconfirmed(record, s, through, data.holder_asof(record.acquirer, day)):
            problems.append(problem)

    def delivery(record, s, day):  # the execution (or the mark) that hands the shares over counts them
        if record.acquirer != s:  # its own new shares are no purchase of its holder (A12, answer 3)
            entered[record.acquirer] = day
        confirmed(record, s, record.share_date, day)

    executions = {day for _, day in plan}

    def bought(record, s):
        problem = data.bought_on_date(record, s, executions, entered)
        if problem and not any((p.reason, p.symbol, p.on) == (problem.reason, s, problem.on) for p in problems):
            problems.append(problem)

    def still_trades(record, s, day):  # a name that resumed is asked although it trades: not if the record ends it (A6, 2)
        if (record.kind != "swap" or record.acquirer != s) and data.observed(s, day):
            problems.append(Problem(Reason.CONFLICTING_EVIDENCE, "trades after its consideration took effect", s, day))

    def not_credited(s, record):  # A4 §8c: acquirer events between the effective date and delivery
        uncredited.extend(
            {"security": record.acquirer, "swapped_from": s, "date": e.effective.isoformat()}
            for e in data.events.get(record.acquirer, [])
            if record.effective < e.effective <= record.share_date and not math.isclose(e.f, e.g))

    def conflicts(day):
        for s in sorted(gone):
            if data.observed(s, day):
                problems.append(Problem(Reason.CONFLICTING_EVIDENCE, "trades after its consideration took effect",
                                        s, day))
        for s in sorted(pending & held):  # a reduction still pending at a dark execution has since kept trading
            if data.observed(s, day) and not any(trading_cash_reduction(data.m, s, c, day)
                                                 for c in cash_reductions(data.m, s)):
                problems.append(Problem(Reason.CONFLICTING_EVIDENCE, "trades after its consideration took effect",
                                        s, day))

    def cancel(day):  # new shares of an own reduction, cancelled since: worth 0, delivered or not (A12, 11)
        if not sensitivity:
            shares_due[:] = [x for x in shares_due if not data.ended(x[2], x[3], day)]

    def owing():  # companies whose shares are due from a claim and not yet delivered, their own included
        return {acquirer for _, acquirer, _, _ in shares_due}

    def on_effective_date(day):  # A8: listed, not raised
        problems.extend(p for s in sorted(held) if (p := data.effective_on_execution(s, day)))

    for k, (rank, day) in enumerate(plan):
        conflicts(day)
        on_effective_date(day)
        cancel(day)
        owed, converted = owing(), set()
        for _ in range(len(data.m.cessations) + 1):  # A2 §1: delivered shares take their own consideration too
            for s in sorted(held):
                resumed = k and attempt(data.resumed, s, plan[k - 1][1], day)
                if data.observed(s, day) and not resumed:
                    continue
                if not data.observed(s, day):
                    cases.setdefault(s, _case(data, s, day))  # before it can leave holdings
                if sensitivity and not resumed:  # a resumed reduction is booked in the sensitivity too
                    held.remove(s)
                    continue
                record = attempt(data.consideration, s, day, spent, bool(resumed), sensitivity)
                if record is None:
                    continue
                if problem := attempt(data.unordered, record, s):
                    problems.append(problem)
                if problem := data.after_record(record, s, day):
                    problems.append(problem)
                if record.kind == "swap":
                    claimed(record)
                    if record.acquirer != s:
                        owed.add(record.acquirer)
                    got = attempt(data.acquirer_close, record, s)
                    if got and got[0] >= day:  # not known at this open: still carried (A4 §8a, A5 §3)
                        pending.add(s)
                        if problem := attempt(data.paid_while_carried, record, s, day):
                            problems.append(problem)
                        continue
                    if got:
                        confirmed(record, s, got[0], day)
                    if record.acquirer in data.m.rows:  # one with no row at all has aborted above
                        shares_due.append((record.share_date, record.acquirer, record, s))
                    not_credited(s, record)
                elif record.kind == "cash":
                    rests_on(record, s, record.effective)
                bought(record, s)
                settled(record, s)
                still_trades(record, s, day)
                converted.add(s)
                kept[s] = data.m.terminal
                held.remove(s)
                pending.discard(s)
                if record.acquirer == s:
                    spent.add((s, record.effective))
                if record.acquirer != s or record.kind == "cash":
                    gone.add(s)
            arrived = False
            for due, acquirer, record, source in shares_due:
                if due <= day:  # held from delivery, even if it is sold at this very execution
                    delivery(record, source, day)
                    held.add(acquirer)
                    arrived = True
                    intervals.setdefault(acquirer, []).append((plan[k - 1][1], day))
            shares_due[:] = [x for x in shares_due if x[0] > day]
            if not arrived:
                break
        if not sensitivity:
            problems.extend(data.moved_while_owed(owed, converted, k and plan[k - 1][1] or None, day))
        on_effective_date(day)  # shares delivered at this open are held into it too
        eligible = data.eligible(rank)[0]
        for s in sorted(held | eligible):
            if data.tradeable(s, day):
                if s in held:
                    attempt(data.adv, s, rank, day, True)
                if s in eligible and s not in held:
                    entered[s] = day
                held.add(s) if s in eligible else held.discard(s)
        following = days[k + 1]
        for s in sorted(held):
            intervals.setdefault(s, []).append((day, following))
            if data.tradeable(s, day):
                carried.pop(s, None)
            else:
                first = carried.get(s)
                if first and first[0] == k - 1 and not seen(s, first[1], day) and not in_effect(s, day):
                    problems.append(Problem(Reason.CARRY_UNDOCUMENTED, "carried across two executions with no "
                                            "documented source", s, day))
                carried[s] = (k, day)
                if not data.observed(s, day):
                    cases.setdefault(s, _case(data, s, day))
            if seen(s, day, following) or in_effect(s, day):
                continue
            if (k + 1 < len(plan) and not data.tradeable(s, following) and in_effect(s, following)
                    and not replaced(s, following)):
                continue  # a second carried execution follows, and the source is in effect there (A4 §4)
            if not any(day < data.session(d) < following and not seen(s, d, following) for d in starts(s)):  # A5 §2
                problems.append(Problem(Reason.CARRY_UNDOCUMENTED, "held name-month with no valid observation", s, day))
    mark, end = data.m.terminal, sessions[-1]
    conflicts(mark)
    cancel(mark)
    todo, queued = sorted(held), set(held)
    owed, converted = owing(), set()
    own = []  # checked after the loop: a delivery from any name, whatever its sort order, counts
    while todo or any(x[0] <= mark for x in shares_due):  # evidence that only the terminal mark consults
        for item in [*shares_due]:  # delivered by the mark: held there, with its own consideration
            due, acquirer, record, source = item
            if due <= mark:
                shares_due.remove(item)
                delivery(record, source, mark)
                intervals.setdefault(acquirer, []).append((plan[-1][1], mark))
                if acquirer not in queued:
                    todo.append(acquirer)
                    queued.add(acquirer)
        if not todo:
            continue
        s = todo.pop(0)
        if not sensitivity and (problem := data.undecided_at_mark(s, spent)):
            problems.append(problem)
        resumed = attempt(data.resumed, s, plan[-1][1], mark)
        if data.observed(s, mark) and not resumed:
            continue
        if not data.observed(s, mark):
            cases.setdefault(s, _case(data, s, mark))
            kept[s] = end
        if sensitivity and not resumed:
            continue
        listed = len(problems)
        # what the book applies at the mark: a name that resumes, or is cancelled, only later has not yet done so there
        booked = attempt(data.consideration, s, mark, spent, bool(resumed), sensitivity)
        if booked is not None and booked.kind == "swap" and booked.acquirer == s and not data.closed_from(s, booked.effective):
            booked = None  # nothing values the new shares by then: the end of the data decides
        record = booked
        if record is None and len(problems) == listed:  # a bad record is listed once, not again by date
            booked = record = attempt(data.consideration, s, end, spent, bool(resumed), sensitivity)
        elif record and record.acquirer == s and record.kind == "swap" and not resumed and data.traded_since(record, s, end):
            record = None  # it trades again after the mark: its own new shares are no claim to deliver there
        if booked is not None:
            still_trades(booked, s, mark)
            converted.add(s)
            try:
                valued = data.acquirer_close(booked, s)[0] if booked.kind == "swap" else booked.effective
            except PitAbort:  # raised below, if the rules need the close
                valued = date.max
            if valued <= mark:  # else it is still frozen there (A11, 17)
                kept[s] = mark
            if booked.kind == "swap" and booked.acquirer != s:
                owed.add(booked.acquirer)
            if problem := attempt(data.unordered, booked, s) or data.after_record(booked, s, mark):
                problems.append(problem)
            own.append((booked, s))
        if record is not None:
            settled(record, s)
        if record is not None and record.kind == "swap" and (record.acquirer != s
                                                             or data.closed_from(s, record.effective)):
            claimed(record)
            got = attempt(data.acquirer_close, record, s)
            if got:
                confirmed(record, s, got[0], mark)
            not_credited(s, record)
            if record.acquirer in data.m.rows:
                shares_due.append((date.max if got and got[0] >= mark else record.share_date, record.acquirer, record, s))
        elif record is not None and record.kind == "cash":
            rests_on(record, s, record.effective)
    for record, s in own:
        bought(record, s)
        if record.acquirer == s and record.kind == "swap" and data.closed_from(s, record.effective):
            if got := attempt(data.acquirer_close, record, s):  # what the book asks of its new shares at the mark
                through = got[0] if got[0] >= mark else record.share_date
                if got[0] < mark < record.share_date:
                    later = data.valued_after_mark(record, s)
                    through = max(record.share_date, later) if later else got[0]
                confirmed(record, s, through, mark)
    if not sensitivity:
        for s, on in sorted({(s, r.effective) for r, s in [*own, *((x[2], x[3]) for x in shares_due)] if r.acquirer == s}):
            attempt(data.cancelled_after_mark, s, spent | {(s, on)})
        problems.extend(data.moved_while_owed(owed, converted, plan[-1][1], mark))
    for _, acquirer, record, source in shares_due:  # own new shares still undelivered: perhaps a later close
        if acquirer == source and data.closed_from(source, record.effective):
            later = data.valued_after_mark(record, source)
            if later:
                confirmed(record, source, max(record.share_date, later), mark)
    for s, spans in intervals.items():
        kept[s] = max([kept.get(s, date.min), *(last for _, last in spans)])
    for s, _, last in claims:
        kept[s] = max(kept.get(s, date.min), last)
    ranks = {s: max((r for r, _ in schedule(data) if s in data.m.members[r]
                     and passes_raw_checks(data.m.rows.get(s, {}), sessions, r)), default=date.min) for s in data.m.open_cases}
    problems.extend(open_cases(data.m, kept, ranks))
    return Walk(intervals, list(cases.values()), list(dict.fromkeys(problems)), uncredited, claims, basis)


def _case(data, s, day):
    last = next((d for d in reversed(data.m.sessions[:data.index[day]]) if data.observed(s, d)), None)
    records = [{k: (v.isoformat() if isinstance(v, date) else v) for k, v in asdict(c).items()}
               for c in data.m.cessations.get(s, [])]
    return {"security": s, "first_frozen": day.isoformat(), "last_trade": last and last.isoformat(),
            "records": records}


def simulate(market, config=Config(), last_close_exit=False, events=None, data=None):
    """One portfolio. top_divisor=1 is the benchmark; last_close_exit is the hindsight-dependent run."""
    data = data or Data(market, events)
    problems = walk(data, config, sensitivity=last_close_exit).problems
    if problems:
        raise PitAbort(problems)
    plan = started(data, config)
    cm = CostModel(k_impact=config.k_impact, brokerage_per_trade=0.0, stt_rate=config.stt_rate)
    book = _Book(data, config.budget)
    out = []
    for rank, day in plan:
        book.advance(day, consider=not last_close_exit)
        order = data.eligible(rank)[1]
        out.append(book.trade(rank, day, sorted(order[:len(order) // config.top_divisor]), cm, config, last_close_exit))
    terminal = book.terminal_value(market.terminal, consider=not last_close_exit)
    equity = [r.equity for r in out] + [terminal]
    return Result(out, terminal, [b / a - 1.0 for a, b in zip(equity, equity[1:])], book.carried, book.waiting_claims(),
                  book.parts)


class _Book:
    def __init__(self, data, cash):
        self.data, self.cash, self.holdings, self.claims, self.day = data, float(cash), {}, [], None
        self.gone = {}  # security -> record that replaced its shares
        self.spent = set()  # (security, effective) of capital reductions with cash already applied
        self.executions = set()
        self.entered = {}  # security -> the last execution (or the mark) that added shares of it
        self.due = []  # (session, rupees) of parts of converted holdings, not yet counted (A10 §4)
        self.parts = []  # the same parts, per old share, for the report
        self.waited = {}  # security -> (record, largest share of equity at a rebalance or None) while it waits (A10 §2)

    def _settle_parts(self, record, s):
        """The parts of a record as data.settle gives them, listed for the report."""
        settled = self.data.settle(record, s)
        first = self.data.acquirer_close(record, s)[0] if waits(self.data.m, record) else date.min
        first = first if first <= self.data.m.sessions[-1] else date.min  # it never lists: only the dates of the parts
        self.parts += [{"security": s, "part": name, "counted": [(max(on, first), *x) for on, *x in counted]}
                       for name, counted in settled]  # nothing counts before F (A11, 8)
        return settled

    def _add_parts(self, record, s, shares, day):
        settled = self._settle_parts(record, s)
        self.due += [(on, shares * amount) for _, counted in settled for on, _, amount in counted]
        self._count_parts(day)

    def _count_parts(self, day):
        """Parts paid or closed on a session before `day` are cash at its open."""
        self.cash += sum(v for on, v in self.due if on < day)
        self.due = [x for x in self.due if x[0] >= day]

    def waiting_claims(self):
        out, mark, index = [], self.data.m.terminal, self.data.index
        for s, (record, largest) in sorted(self.waited.items()):
            first = self.data.session(record.effective)
            last = min(self.data.acquirer_close(record, s)[0], mark)
            out.append({"security": s, "first": first, "last": last, "sessions": index[last] - index[first] + 1,
                        "largest_share": largest})
        return out

    def advance(self, day, consider, mark=False):
        """Corporate actions, claims falling due and documented consideration, all before day's open."""
        data, previous = self.data, self.day
        if not mark:
            self._abort_on_effective_date(day)
            self.executions.add(day)
        if previous is not None:
            self.holdings = {s: data.shares_after(s, q, previous, day, data.holder_asof(s, day))
                             for s, q in self.holdings.items()}
        self._count_parts(day)
        if consider:  # cancelled since: worth 0, delivered or not (A12, 11)
            self.claims = [c for c in self.claims if not data.ended(c["record"], c["from"], day)]
        owed = {c["record"].acquirer for c in self.claims if c["record"] is not None}
        converted = set()
        for claim in [c for c in self.claims if c["due"] <= day]:
            self._settle(claim, day)
        if mark and consider and (problems := [p for s in sorted(self.holdings)
                                               if (p := data.undecided_at_mark(s, self.spent))]):
            raise PitAbort(problems)
        for _ in range(len(data.m.cessations) + 1):  # as in walk; the bound ends a circular swap
            arrived = False
            for s in sorted(self.holdings):
                resumed = previous is not None and data.resumed(s, previous, day)
                if data.observed(s, day) and not resumed:
                    continue
                record = data.consideration(s, day, self.spent, resumed, not consider) if consider or resumed else None
                if record is None:
                    continue
                if record.kind == "swap" and record.acquirer != s:
                    owed.add(record.acquirer)
                if waits(data.m, record):
                    self.waited.setdefault(s, (record, None))
                if record.kind == "swap" and not mark and data.acquirer_close(record, s)[0] >= day:
                    continue  # the close that values it comes after this open: still carried (A4 §8a)
                if mark and record.kind == "swap" and record.acquirer == s and not data.closed_from(s, record.effective):
                    continue  # nothing values the new shares: the mark counts the cash only (answer 8)
                if problem := data.unordered(record, s) or data.after_record(record, s, day):
                    raise PitAbort([problem])
                if problem := data.bought_on_date(record, s, self.executions, self.entered):
                    raise PitAbort([problem])
                shares = self.holdings.pop(s)
                converted.add(s)
                if record.acquirer == s:  # the claim is on the effective-date holding; later events hit the new shares
                    # the holding before the effective date: a factor later trades put on that date is not used
                    before = data.m.sessions[bisect_left(data.m.sessions, record.effective) - 1]
                    shares /= data.shares_after(s, 1.0, before, day, data.holder_asof(s, day))
                    self.spent.add((s, record.effective))
                if record.acquirer != s or record.kind == "cash":
                    self.gone[s] = record
                if record.kind == "cancelled":
                    continue
                self._add_parts(record, s, shares, day)
                if record.cash_per_share:
                    self._claim(day, record.cash_date, shares * record.cash_per_share, None, 0.0)
                if record.kind == "swap":
                    value = shares * data.swap_value(record, s, data.holder_asof(record.acquirer, day))
                    due = date.max if mark and data.valued_at_mark(record, s) else record.share_date
                    self._claim(day, due, value, record, shares * record.ratio, s)
                    arrived |= due <= day
            if not arrived:
                break
        if not mark:
            if consider and (problems := data.moved_while_owed(owed, converted, previous, day)):
                raise PitAbort(problems)
            self._abort_on_effective_date(day)  # shares delivered at this open
        self.owed, self.converted, self.day = owed, converted, day

    def _abort_on_effective_date(self, day):
        problems = [p for s in sorted(self.holdings) if (p := self.data.effective_on_execution(s, day))]
        if problems:
            raise PitAbort(problems)

    def _claim(self, day, due, value, record, shares, source=None):
        claim = {"due": due, "value": value, "record": record, "shares": shares, "from": source}
        self.claims.append(claim)
        if due <= day:
            self._settle(claim, day)

    def _settle(self, claim, day):
        self.claims.remove(claim)
        record = claim["record"]
        if record is None:
            self.cash += claim["value"]
            return
        data, source = self.data, claim["from"]
        asof = data.holder_asof(record.acquirer, day)
        if problem := data.unconfirmed(record, source, record.share_date, asof):
            raise PitAbort([problem])
        shares = data.delivered(record, source, claim["shares"], asof)
        shares = data.shares_after(record.acquirer, shares, record.share_date, day, asof)
        self.holdings[record.acquirer] = self.holdings.get(record.acquirer, 0.0) + shares
        self.entered[record.acquirer] = day

    def trade(self, rank, day, basket, cm, config, last_close_exit):
        data = self.data
        for s in self.gone:
            if data.observed(s, day):
                raise stop(Reason.CONFLICTING_EVIDENCE, "trades after its consideration took effect", s, day)
        before = dict(self.holdings)
        price = {s: data.open(s, day) for s in set(before) | set(basket) if data.tradeable(s, day)}
        value = {s: data.carry(s, day)[0] for s in before if s not in price}
        if last_close_exit:  # frozen names are sold at the last close, with normal sell costs
            for s in [s for s in value if not data.observed(s, day)]:
                price[s] = value.pop(s)
                basket = [b for b in basket if b != s]
        fallbacks, short = [], []
        adv = {s: data.adv(s, rank, day, s in before, fallbacks, short) * price[s] for s in sorted(price)}  # INR
        dropped = tuple(s for s in sorted(basket) if s not in price and s not in before)

        pending = {f"~claim{i}": c["value"] for i, c in enumerate(self.claims)}  # no open: carried, never traded
        holdings = {**before, **{k: 1.0 for k in pending}}
        columns = sorted(set(holdings) | set(basket))
        earlier = pd.Timestamp(day) - pd.Timedelta(days=1)
        index = pd.DatetimeIndex([earlier, pd.Timestamp(day)])
        nan = float("nan")
        closes = pd.DataFrame([[pending.get(c, value.get(c, price.get(c, nan))) for c in columns], [nan] * len(columns)],
                              index=index, columns=columns)
        opens = pd.DataFrame([[nan] * len(columns), [price.get(c, nan) for c in columns]], index=index, columns=columns)

        equity = self.cash + sum(q * price.get(s, value.get(s, 0.0)) for s, q in before.items()) + sum(pending.values())
        locked = sum(before[s] * v for s, v in value.items()) + sum(pending.values())
        if locked > (1 - CASH_TARGET_FRACTION) * equity:
            raise stop(Reason.LOCKED_ABOVE_TARGET, f"frozen value and claims exceed 99.5% of equity at {day}", on=day)
        state = {"cash": self.cash, "holdings": holdings}
        if any(s in price for s in basket):
            state, info = _rebalance_step(state, basket, adv, closes, opens, day, cm, config.spread_bps,
                                          prior_close_carry=True)
            # a negative budget per target would sell shares that are not held and keep the cash (answer 7)
            if (1 - CASH_TARGET_FRACTION) * equity - info["costs"] - locked < 0:
                raise stop(Reason.LOCKED_ABOVE_TARGET, f"frozen value, claims and costs exceed 99.5% of equity at "
                           f"{day}", on=day)
        else:
            state, info = _sell_only(state, price, adv, equity, cm, config.spread_bps)
        self.cash = state["cash"]
        self.holdings = {s: q for s, q in state["holdings"].items() if s not in pending}
        self.entered.update({s: day for s in self.holdings if s not in before})
        trades = {s: (self.holdings.get(s, 0.0) - before.get(s, 0.0)) * price[s] for s in price
                  if self.holdings.get(s, 0.0) != before.get(s, 0.0)}
        claims = sum(pending.values())
        started_with, equity = equity, self.cash + claims + sum(q * price.get(s, value.get(s, 0.0)) for s, q in self.holdings.items())
        if equity > started_with * (1 + 1e-12):
            raise stop(Reason.INVESTED_GATE, f"a trade step raised equity at {day}", on=day)
        for s, (record, largest) in self.waited.items():
            if s in value and s in self.holdings:
                self.waited[s] = record, max(largest or 0.0, self.holdings[s] * value[s] / equity)
        invested = (equity - self.cash) / equity
        if not GATE_INVESTED[0] <= invested <= GATE_INVESTED[1]:
            raise stop(Reason.INVESTED_GATE, f"invested fraction {invested!r} at {day}", on=day)
        return Rebalance(rank, day, trades, dict(self.holdings), claims, self.cash, info["costs"], equity,
                         dropped, tuple(fallbacks), tuple(short))

    def _carried(self, s, day):
        value, source = self.data.carry(s, day)
        self.carried.append((s, source))
        return value

    def terminal_value(self, day, consider):
        """Mark at the terminal open; a name still frozen there follows A2 §1's order of rules."""
        data, end, previous = self.data, self.data.m.sessions[-1], self.day
        self.carried = []  # (security, source day) of every carried price the mark uses
        self.advance(day, consider, mark=True)  # what is effective by the mark has already replaced the shares
        total = self.cash + sum(data.undelivered_at_mark(c, self.spent if consider else ()) if c["record"] is not None
                                and (c["record"].acquirer, c["record"].effective) in self.spent else c["value"]
                                for c in self.claims)
        for s, shares in self.holdings.items():
            if data.observed(s, day):
                if data.tradeable(s, day):
                    total += shares * data.open(s, day)
                else:
                    total += shares * self._carried(s, day)
                continue
            if not consider:  # the sensitivity values it at its last close: the mark is not a trade (A4 §1)
                total += shares * self._carried(s, day)
                continue
            record = data.consideration(s, end, self.spent)
            if record is not None:
                self.converted.add(s)
                if record.kind == "swap" and record.acquirer != s:
                    self.owed.add(record.acquirer)
                if problem := (data.unordered(record, s) or data.after_record(record, s, day)
                               or data.bought_on_date(record, s, self.executions, self.entered)):
                    raise PitAbort([problem])
                if record.kind != "cancelled":  # it counts even if the proceeds arrive later (A4 §10)
                    value = record.cash_per_share + sum(
                        amount for _, counted in self._settle_parts(record, s) for _, _, amount in counted)
                    if record.kind == "swap":
                        value += (data.new_shares_at_mark(record, s) if record.acquirer == s
                                  else data.swap_value(record, s, end))
                    if record.acquirer == s and data.session(record.effective) <= day:  # as in advance: later events
                        before = data.m.sessions[bisect_left(data.m.sessions, record.effective) - 1]  # hit the new shares
                        shares /= data.shares_after(s, 1.0, before, day, end)
                    else:  # A2: shares held then
                        shares = data.shares_after(s, shares, day, record.effective, end)
                    total += shares * value
                continue
            later = next((d for d in data.m.sessions[data.index[day] + 1:] if data.observed(s, d)), None)
            if later is not None:
                total += data.shares_after(s, shares, day, later, end) * data.m.rows[s][later].close
        if consider and (problems := data.moved_while_owed(self.owed, self.converted, previous, day)):
            raise PitAbort(problems)
        return total


def _sell_only(state, price, adv, equity, cm, spread_bps):
    """No target has an open: non-targets are still sold and the cash stays idle (A4 §11)."""
    cash, holdings, costs = state["cash"], dict(state["holdings"]), 0.0
    for s in sorted(s for s in holdings if s in price):
        notional = holdings[s] * price[s]
        if notional > MIN_TRADE_FRACTION * equity:
            cost = cm.total_cost(price=price[s], qty=holdings.pop(s), adv=adv[s] / price[s],
                                 spread_bps=spread_bps, side="SELL")
            cash, costs = cash + notional - cost, costs + cost
    return {"cash": cash, "holdings": holdings}, {"costs": costs}
