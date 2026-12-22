"""
Seeded random synthetic markets: splits, bonuses, dividends (some same-day), rights, demergers with delayed
opens, freezes, resumptions, cancellations, cash and share-swap exits, list changes and missing opens.
Each market is built so that the rules settle every case. No market data.
"""
import random
from datetime import date

from experiments.pit.actions import Action, Kind
from experiments.pit.bhavcopy import Row
from experiments.pit.inputs import Cessation, Market

from .helpers import weekdays
from .market_helpers import month_ends

S = weekdays(date(2014, 1, 1), 470)
ENDS = month_ends(S)
RANKS = [ENDS[i] for i in range(12, 18)]
EXEC = [S.index(r) + 1 for r in RANKS]
TERMINAL = S.index(ENDS[18]) + 1
ACQUIRER, OUTSIDER = "ACQ0", "ACQ1"     # ACQ1 is never on a list: received by swap, then sold


def make(seed):
    """(market, tags): tags are (feature, security, day index) for counting what was actually exercised."""
    rng = random.Random(seed)
    names = [f"S{i:02d}" for i in range(rng.randint(22, 28))]
    rows, actions, cessations, reviews, tags = {}, {}, {}, {}, []
    for name in [*names, ACQUIRER, OUTSIDER]:
        plain = name in (ACQUIRER, OUTSIDER)
        events, gone, dead_from, rebased = {}, set(), None, {}
        if not plain:
            for _ in range(rng.choice([0, 1, 1, 2, 3])):
                day = rng.randrange(EXEC[0] - 20, TERMINAL - 2)
                if all(abs(day - other) > 48 for other in events):  # same terms within 60 days would abort
                    events[day] = rng.choice(["split", "bonus", "dividend", "dividend", "two_dividends",
                                              "dividend_bonus", "rights", "demerger"])
            fate = rng.choice([None] * 11 + ["gap", "gap_quiet", "cancelled", "cash", "swap", "swap", "reduction_zero",
                                             "reduction_ratio", "reduction_ratio"])
            start = rng.randrange(EXEC[0] + 2, EXEC[-1] - 6)
            if fate and all(abs(start - d) > 8 for d in events):
                if fate == "gap":  # suspended across one or more executions, then resumes
                    gone = set(range(start, start + rng.choice([25, 45, 60])))
                    cessations[name] = [Cessation(name, "suspension", "circular", effective=S[start])]
                elif fate == "reduction_ratio":  # suspended, share count changes, resumes
                    gone = set(range(start, start + rng.choice([25, 45])))
                    ratio, effective = rng.choice([0.25, 0.5]), start + 10
                    cessations[name] = [Cessation(name, "suspension", "circular", effective=S[start]),
                                        Cessation(name, "reduction", "order", effective=S[effective], ratio=ratio)]
                    rebased[effective] = ratio
                    if rng.random() < 0.5:  # the same event also typed as an action
                        actions.setdefault(name, []).append(
                            Action(name, Kind.REDUCTION, S[effective], "c", old_shares=1, new_shares=ratio))
                elif fate == "gap_quiet":  # one execution missed, no documented event
                    k = rng.randrange(1, len(EXEC))
                    gone = set(range(EXEC[k] - 3, EXEC[k] + 3))
                else:
                    dead_from = start
                    gone = set(range(start, len(S)))
                    records = [Cessation(name, "suspension", "circular", effective=S[start])]
                    effective = start + rng.choice([1, 5, 30, 50])
                    while effective in EXEC or effective >= len(S) - 45:
                        effective -= 1
                    due = S[effective + rng.choice([0, 3, 25, 40])]
                    if fate == "cancelled":
                        records.append(Cessation(name, "cancelled", "order", effective=S[effective]))
                    elif fate == "reduction_zero":
                        records.append(Cessation(name, "reduction", "order", effective=S[effective], ratio=0.0))
                    elif fate == "cash":
                        records.append(Cessation(name, "cash", "offer", effective=S[effective],
                                                 cash_per_share=round(rng.uniform(20, 400), 2), cash_date=due))
                    else:
                        records.append(Cessation(name, "swap", "scheme", effective=S[effective],
                                                 ratio=round(rng.uniform(0.2, 2.5), 3),
                                                 acquirer=rng.choice([ACQUIRER, OUTSIDER]), share_date=due))
                    cessations[name] = records
                    tags.append((fate, name, start))
                if fate.startswith("gap") or fate == "reduction_ratio":
                    tags.append((fate, name, min(gone)))
                    events = {d: k for d, k in events.items() if not (k == "demerger" and d - 6 <= max(gone) and d >= min(gone) - 6)}
        events = {d: k for d, k in events.items() if dead_from is None or d < dead_from - 10}
        events = {d: k for d, k in events.items() if all(abs(d - r) > 6 for r in rebased)}  # one event per date

        price, last, out = rng.uniform(80, 600), None, {}
        qty = rng.choice([400_000, 900_000, 2_000_000])
        skip_until = 0
        drift = rng.uniform(-0.0004, 0.0004)
        for i, day in enumerate(S):
            factor_today, delay = 1.0, 0
            kind = events.get(i)
            if kind and last:
                p = last
                if kind == "split":
                    new = rng.choice([2, 5])
                    actions.setdefault(name, []).append(Action(name, Kind.SPLIT, day, "c", old_shares=1, new_shares=new))
                    factor_today = 1 / new
                elif kind == "bonus":
                    actions.setdefault(name, []).append(Action(name, Kind.BONUS, day, "c", a=1, b=2))
                    factor_today = 2 / 3
                elif kind in ("dividend", "two_dividends"):
                    parts = [("interim", round(p * rng.uniform(0.01, 0.05), 2))]
                    if kind == "two_dividends":
                        parts.append(("special", round(p * rng.uniform(0.01, 0.05), 2)))
                    actions.setdefault(name, []).extend(
                        Action(name, Kind.DIVIDEND, day, "c", amount=a, component=c) for c, a in parts)
                    factor_today = 1 - sum(a for _, a in parts) / p
                elif kind == "dividend_bonus":
                    amount, basis = round(p * 0.02, 2), rng.choice(["pre", "post"])
                    actions.setdefault(name, []).extend([
                        Action(name, Kind.DIVIDEND, day, "c", amount=amount, basis=basis, announcement="a",
                               component="final"),
                        Action(name, Kind.BONUS, day, "c", a=1, b=2)])
                    factor_today = 2 / 3 * (1 - amount / (p if basis == "pre" else 2 / 3 * p))
                elif kind == "rights":
                    s = round(p * rng.choice([0.5, 0.8, 1.2]), 2)
                    actions.setdefault(name, []).append(Action(name, Kind.RIGHTS, day, "c", a=1, b=4, issue_price=s))
                    factor_today = 1.0 if s >= p else (4 * p + s) / 5 / p
                else:
                    delay = rng.choice([0, 0, 2, 5])
                    delay = 0 if name in cessations else delay  # else: an ambiguous two-execution carry
                    actions.setdefault(name, []).append(Action(name, Kind.DEMERGER, day, "c", spos_circular=False))
                    factor_today = rng.uniform(0.65, 0.95)
                    skip_until = i + delay
                tags.append((kind if not delay else "delayed_demerger", name, i))
                price *= factor_today
            price /= rebased.get(i, 1.0)
            if i in gone or (skip_until and i < skip_until):
                continue
            price *= 1 + rng.gauss(drift, 0.012)
            close = round(price, 2)
            open_ = round(price * (1 + rng.gauss(0, 0.004)), 2)
            out[day] = Row(name, "EQ", open_, close, last or close, qty, f"ISIN-{name}")
            last = close
        rows[name] = out

    # missing opens: at most one execution per name, never next to a gap
    for name in names:
        if name not in cessations and not any(n == name and f.startswith("gap") for f, n, _ in tags) and rng.random() < 0.25:
            k = rng.randrange(1, len(EXEC))
            day = S[EXEC[k]]
            nearby = [S[EXEC[j]] for j in (k - 1, k + 1) if 0 <= j < len(EXEC)] + [S[TERMINAL]]
            clear = not any(day <= a.ex_date <= S[EXEC[k] + 6] or S[EXEC[k] - 6] <= a.ex_date <= day
                            for a in actions.get(name, []) if a.kind is Kind.DEMERGER)
            if clear and day in rows[name] and all(d in rows[name] for d in nearby):
                r = rows[name][day]
                rows[name][day] = Row(r.symbol, r.series, 0.0, r.close, r.prevclose, r.qty, r.isin)
                tags.append(("missing_open", name, EXEC[k]))

    members = {}
    for rank in RANKS:
        keep = [n for n in [*names, ACQUIRER] if rng.random() > 0.08]
        for n in set([*names, ACQUIRER]) - set(keep):
            tags.append(("list_removal", n, S.index(rank) + 1))
        members[rank] = frozenset(keep)
    market = Market(S, rows, actions, members, S[TERMINAL], cessations, reviews=reviews)
    return market, tags
