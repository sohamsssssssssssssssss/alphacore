"""
Registry #17 simulator (protocol §§1-6, Amendments 2 and 3). Selection, sizing and the cost model are
#14's own functions; this file supplies their inputs from point-in-time data and applies the holding rules.

Where the rules do not settle a case it raises UNSETTLED_RULE; nothing is chosen.
"""
from __future__ import annotations

import sys
from bisect import bisect_right
import math
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path

import pandas as pd

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (_BACKEND / "sandbox", _BACKEND / "experiments"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))

from basket_backtest import CASH_TARGET_FRACTION, _rebalance_step  # noqa: E402
from engines.cost_model import CostModel  # noqa: E402
from momentum_12_1 import LOOKBACK_SESSIONS, eligibility, signal  # noqa: E402

from . import actions as ac  # noqa: E402
from .aborts import PitAbort, Problem, Reason  # noqa: E402
from .bhavcopy import valid_execution, valid_observation  # noqa: E402
from .inputs import Config, Rebalance, Result  # noqa: E402
from .views import holding_after, impact_adv  # noqa: E402

GATE_INVESTED = (0.99, 1.00)
CONSIDERATION = ("cancelled", "cash", "swap", "reduction")


def stop(reason, detail, security=None, on=None):
    return PitAbort([Problem(reason, detail, security, on)])


def unsettled(question, security=None, on=None):
    return stop(Reason.UNSETTLED_RULE, question, security, on)


def _with_ledger_reductions(market, security):
    """
    A ledger capital reduction without cash changes the share count once: an action record for it (same ratio,
    ex-date within the moved-date window) is that one change, otherwise the ledger supplies it.
    """
    actions = list(market.actions.get(security, []))
    recorded = [a for a in actions if a.kind is ac.Kind.REDUCTION and a.ex_date]
    ledger = {(c.effective, c.ratio): c for c in market.cessations.get(security, [])
              if c.kind == "reduction" and c.ratio > 0 and not c.cash_per_share and c.effective}
    problems = []
    for (effective, ratio), c in sorted(ledger.items()):
        near = [a for a in recorded if abs((a.ex_date - effective).days) <= ac.MOVED_DAYS]
        if not near:
            added = ac.Action(security, ac.Kind.REDUCTION, effective, c.source, old_shares=1, new_shares=ratio)
            actions.append(added)
            recorded.append(added)
        elif not any(math.isclose(a.new_shares / a.old_shares, ratio) for a in near):
            problems.append(Problem(Reason.CONFLICTING_EVIDENCE, "two different ratios for one capital reduction",
                                    security, effective))
    return _without_idle_records(actions), problems


def _without_idle_records(actions):
    """A no-effect record changes nothing, so it must not make its date need a same-day order."""
    out, idle = [], {}
    for a in actions:
        if a.kind is ac.Kind.NO_EFFECT:
            idle.setdefault(a.ex_date, a)
        else:
            out.append(a)
    busy = {a.ex_date for a in out}
    return out + [a for day, a in idle.items() if day not in busy]


def security_events(market, security, held=lambda day: False):
    actions, conflicts = _with_ledger_reductions(market, security)
    got = ac.security_events(security, market.rows[security], market.sessions, actions,
                             weekend=market.weekend.get(security), held=held,
                             reviews={d: v for (s, d), v in market.reviews.items() if s == security})
    return replace(got, problems=got.problems + conflicts)


class Data:
    """A market with its per-security events, and the point-in-time lookups the rules ask for."""

    def __init__(self, market, events=None):
        self.m = market
        self.events = events if events is not None else {s: security_events(market, s).events for s in market.rows}
        self.index = {d: i for i, d in enumerate(market.sessions)}
        self._elig = {}

    def observed(self, s, day):
        row = self.m.rows[s].get(day)
        return bool(row) and valid_observation(row)

    def tradeable(self, s, day):
        row = self.m.rows[s].get(day)
        return bool(row) and valid_execution(row)

    def open(self, s, day):
        return self.m.rows[s][day].open

    def shares_after(self, s, shares, after, through):
        return holding_after(shares, self.events.get(s, []), after, through)

    def carry(self, s, day):
        """(value per current share at day's open, source date): last close x every factor since it."""
        for i in range(self.index[day] - 1, -1, -1):
            source = self.m.sessions[i]
            if self.observed(s, source):
                # a price moves by f where a holding moves by 1/f
                return self.m.rows[s][source].close / self.shares_after(s, 1.0, source, day), source
        raise stop(Reason.CARRY_UNDOCUMENTED, "no earlier close at all", s, day)

    def adv(self, s, rank, day, held, used=None):
        got = impact_adv(self.m.rows[s], self.m.sessions, self.events.get(s, []), rank, day, held=held)
        if got is None:
            raise stop(Reason.NO_ADV, "no complete 63-session ADV window to cost a trade", s, day)
        if used is not None and got[1] != self.m.sessions[bisect_right(self.m.sessions, rank) - 1]:
            used.append((s, got[1]))
        return got[0]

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
            events = self.events.get(s, [])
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

    def consideration(self, s, day):
        """The record that has replaced s's shares by `day`, or None. Only asked when s has no observation."""
        due = [c for c in self.m.cessations.get(s, []) if c.kind in CONSIDERATION and c.effective and c.effective <= day]
        cancelled = [c for c in due if c.kind == "cancelled"
                     or (c.kind == "reduction" and not c.ratio and not c.cash_per_share)]  # no consideration: 0
        if cancelled:  # documented cancellation overrides any merger or delisting label
            return replace(cancelled[0], kind="cancelled")
        due = [c for c in due if c.kind != "reduction" or c.cash_per_share]
        if not due:
            return None  # a reduction without cash is the capital-reduction action; counted there, once
        record = due[0]
        terms = {(c.kind, c.cash_per_share, c.cash_date, c.ratio, c.acquirer, c.share_date) for c in due}
        if len(terms) > 1:
            raise stop(Reason.CONFLICTING_EVIDENCE, "two different considerations", s, day)
        if record.kind == "reduction":
            raise unsettled("capital reduction with cash on a held name: the value of the new shares is not stated", s, day)
        missing = (not record.source
                   or (record.kind == "cash" and (record.cash_per_share <= 0 or record.cash_date is None))
                   or (record.kind == "swap" and (record.ratio <= 0 or not record.acquirer or record.share_date is None
                                                  or (record.cash_per_share and record.cash_date is None))))
        if missing:
            raise stop(Reason.MISSING_TERMS, f"{record.kind}: insufficient evidence", s, day)
        return record

    def acquirer_close(self, record, s, day):
        if record.effective == day:
            raise unsettled("swap effective on the execution day: the acquirer's close comes after that open", s, day)
        row = self.m.rows.get(record.acquirer, {}).get(record.effective)
        if not row or not valid_observation(row):
            raise unsettled("acquirer has no valid close on the legal effective date", s, record.effective)
        if any(record.effective < a.ex_date <= record.share_date
               for a in self.m.actions.get(record.acquirer, []) if a.ex_date):
            raise unsettled("acquirer corporate action between the effective date and share availability", s, day)
        return row.close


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


def walk(data, config):
    """
    Which securities the benchmark holds (a superset of the basket), from availability alone: no money and
    no return. Runs the carry, name-month, evidence and ADV checks on the way.
    """
    plan = started(data, config)
    days = [day for _, day in plan] + [data.m.terminal]
    held, shares_due, carried, gone = set(), [], {}, set()
    intervals, cases, problems = {}, {}, []

    def attempt(fn, *args):
        try:
            return fn(*args)
        except PitAbort as exc:
            problems.extend(exc.problems)
            return None

    def documented(s, first, by):
        dates = [d for c in data.m.cessations.get(s, []) if (d := c.suspended or c.effective)]
        if any(d <= first for d in dates):
            return True
        if any(d <= by for d in dates):
            problems.append(Problem(Reason.UNSETTLED_RULE, "the documented suspension or cessation is dated between "
                                    "the two executions", s, by))
            return True
        return False

    for k, (rank, day) in enumerate(plan):
        for s in sorted(gone):
            if data.observed(s, day):
                problems.append(Problem(Reason.CONFLICTING_EVIDENCE, "trades after its consideration took effect",
                                        s, day))
        for s in sorted(held):
            if data.observed(s, day):
                continue
            cases.setdefault(s, _case(data, s, day))  # before it can leave holdings
            record = attempt(data.consideration, s, day)
            if record is None:
                continue
            held.remove(s)
            gone.add(s)
            if record.kind == "swap":
                attempt(data.acquirer_close, record, s, day)
                shares_due.append((record.share_date, record.acquirer))
        for due, acquirer in shares_due:
            if due <= day:  # held from delivery, even if it is sold at this very execution
                held.add(acquirer)
                intervals.setdefault(acquirer, []).append((plan[k - 1][1], day))
        shares_due = [(due, acquirer) for due, acquirer in shares_due if due > day]
        eligible = data.eligible(rank)[0]
        for s in sorted(held | eligible):
            if data.tradeable(s, day):
                if s in held:
                    attempt(data.adv, s, rank, day, True)
                held.add(s) if s in eligible else held.discard(s)
        order = data.eligible(rank)[1]
        if not any(data.tradeable(s, day) for s in order[:len(order) // config.top_divisor]):
            problems.append(Problem(Reason.UNSETTLED_RULE, f"no target can be traded at {day}: the rules do not say "
                                    "whether to still sell", on=day))
        following = days[k + 1]
        for s in sorted(held):
            intervals.setdefault(s, []).append((day, following))
            if data.tradeable(s, day):
                carried.pop(s, None)
            else:
                if s in carried and carried[s][0] == k - 1:
                    first, unseen = carried[s][1], carried[s][2]
                    if not documented(s, first, day):
                        both = unseen and not data.observed(s, day)
                        problems.append(Problem(
                            Reason.CARRY_UNDOCUMENTED if both else Reason.UNSETTLED_RULE,
                            "carried across two executions with no documented source" if both else
                            "two executions without a valid open but with an observation: is that a carry?", s, day))
                carried[s] = (k, day, not data.observed(s, day))
                if not data.observed(s, day):
                    cases.setdefault(s, _case(data, s, day))
            month = data.m.sessions[data.index[day]:data.index[following]]
            if not any(data.observed(s, d) for d in month) and not documented(s, day, following):
                if data.observed(s, following):
                    problems.append(Problem(Reason.UNSETTLED_RULE, "no observation from one execution to the next "
                                            "except on the next: does the name-month include it?", s, day))
                else:
                    problems.append(Problem(Reason.CARRY_UNDOCUMENTED, "held name-month with no valid observation", s, day))
    last = len(plan) - 1
    for s, (k, first, _) in carried.items():
        if s in held and k == last and not data.tradeable(s, data.m.terminal) and not documented(s, first, data.m.terminal):
            problems.append(Problem(Reason.UNSETTLED_RULE, "carried at the last execution and at the terminal mark: "
                                    "is the mark a scheduled execution for the two-execution rule?", s, data.m.terminal))
    mark, end = data.m.terminal, data.m.sessions[-1]
    for s in sorted(held):  # evidence that only the terminal mark consults
        if data.observed(s, mark):
            continue
        cases.setdefault(s, _case(data, s, mark))
        record = attempt(data.consideration, s, end)
        if record is None or record.kind == "cancelled":
            continue
        if max((d for d in (record.cash_date, record.share_date) if d), default=end) > end:
            problems.append(Problem(Reason.UNSETTLED_RULE, "effective by the data end but proceeds after it: is the "
                                    "case resolved?", s, mark))
        elif record.kind == "swap":
            attempt(data.acquirer_close, record, s, mark if record.effective != mark else end)
    return Walk(intervals, list(cases.values()), list(dict.fromkeys(problems)))


def _case(data, s, day):
    last = next((d for d in reversed(data.m.sessions[:data.index[day]]) if data.observed(s, d)), None)
    records = [{k: (v.isoformat() if isinstance(v, date) else v) for k, v in asdict(c).items()}
               for c in data.m.cessations.get(s, [])]
    return {"security": s, "first_frozen": day.isoformat(), "last_trade": last and last.isoformat(),
            "records": records}


def simulate(market, config=Config(), last_close_exit=False, events=None, data=None):
    """One portfolio. top_divisor=1 is the benchmark; last_close_exit is the hindsight-dependent run."""
    data = data or Data(market, events)
    problems = walk(data, config).problems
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
    return Result(out, terminal, [b / a - 1.0 for a, b in zip(equity, equity[1:])])


class _Book:
    def __init__(self, data, cash):
        self.data, self.cash, self.holdings, self.claims, self.day = data, float(cash), {}, [], None
        self.gone = {}  # security -> record that replaced its shares

    def advance(self, day, consider, mark=False):
        """Corporate actions, claims falling due and documented consideration, all before day's open."""
        data, previous = self.data, self.day
        if previous is not None:
            self.holdings = {s: data.shares_after(s, q, previous, day) for s, q in self.holdings.items()}
        for claim in [c for c in self.claims if c["due"] <= day]:
            self._settle(claim, day)
        for s in sorted(self.holdings):
            if data.observed(s, day):
                continue
            record = data.consideration(s, day) if consider else None
            if record is None:
                continue
            shares = self.holdings.pop(s)
            self.gone[s] = record
            if record.kind == "cancelled":
                continue
            if record.cash_per_share:
                self._claim(day, record.cash_date, shares * record.cash_per_share, None, 0.0)
            if record.kind == "swap":
                # at the mark, a swap effective that day has no open to follow its close
                price = data.acquirer_close(record, s, data.m.sessions[-1] if mark and record.effective == day else day)
                self._claim(day, record.share_date, shares * record.ratio * price, record, shares * record.ratio)
        self.day = day

    def _claim(self, day, due, value, record, shares):
        claim = {"due": due, "value": value, "record": record, "shares": shares}
        self.claims.append(claim)
        if due <= day:
            self._settle(claim, day)

    def _settle(self, claim, day):
        self.claims.remove(claim)
        record = claim["record"]
        if record is None:
            self.cash += claim["value"]
            return
        shares = self.data.shares_after(record.acquirer, claim["shares"], record.share_date, day)
        self.holdings[record.acquirer] = self.holdings.get(record.acquirer, 0.0) + shares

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
        fallbacks = []
        adv = {s: data.adv(s, rank, day, s in before, fallbacks) * price[s] for s in sorted(price)}  # INR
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
            raise unsettled(f"frozen value and claims exceed 99.5% of equity at {day}: how are targets sized?", on=day)
        step = _rebalance_step({"cash": self.cash, "holdings": holdings}, basket, adv, closes, opens, day, cm,
                               config.spread_bps, prior_close_carry=True)
        if step is None:
            raise unsettled(f"no target can be traded at {day}: the rules do not say whether to still sell", on=day)
        state, info = step
        self.cash = state["cash"]
        self.holdings = {s: q for s, q in state["holdings"].items() if s not in pending}
        trades = {s: (self.holdings.get(s, 0.0) - before.get(s, 0.0)) * price[s] for s in price
                  if self.holdings.get(s, 0.0) != before.get(s, 0.0)}
        claims = sum(pending.values())
        equity = self.cash + claims + sum(q * price.get(s, value.get(s, 0.0)) for s, q in self.holdings.items())
        invested = (equity - self.cash) / equity
        if not GATE_INVESTED[0] <= invested <= GATE_INVESTED[1]:
            raise stop(Reason.INVESTED_GATE, f"invested fraction {invested!r} at {day}", on=day)
        return Rebalance(rank, day, trades, dict(self.holdings), claims, self.cash, info["costs"], equity,
                         dropped, tuple(fallbacks))

    def terminal_value(self, day, consider):
        """Mark at the terminal open; a name still frozen there follows A2 §1's order of rules."""
        data, end, before = self.data, self.data.m.sessions[-1], set(self.gone)
        self.advance(day, consider, mark=True)  # what is effective by the mark has already replaced the shares
        for s in set(self.gone) - before:
            record = self.gone[s]
            if record.kind != "cancelled" and max((d for d in (record.cash_date, record.share_date) if d), default=end) > end:
                raise unsettled("effective by the data end but proceeds after it: is the case resolved?", s, day)
        total = self.cash + sum(c["value"] for c in self.claims)
        for s, shares in self.holdings.items():
            if data.observed(s, day):
                total += shares * (data.open(s, day) if data.tradeable(s, day) else data.carry(s, day)[0])
                continue
            if not consider:  # earlier frozen names were already sold, so this one first froze at the mark
                raise unsettled("first freezes at the terminal mark: the sensitivity exits at the execution where "
                                "a name froze, and the mark is not an execution", s, day)
            record = data.consideration(s, end)
            if record is not None:
                if record.kind == "cancelled":
                    continue
                last = max((d for d in (record.cash_date, record.share_date) if d), default=end)
                if last > end:
                    raise unsettled("effective by the data end but proceeds after it: is the case resolved?", s, day)
                value = record.cash_per_share
                if record.kind == "swap":
                    value += record.ratio * data.acquirer_close(record, s, day if record.effective != day else end)
                total += shares * value
                continue
            later = next((d for d in data.m.sessions[data.index[day] + 1:] if data.observed(s, d)), None)
            if later is not None:
                total += data.shares_after(s, shares, day, later) * data.m.rows[s][later].close
        return total
