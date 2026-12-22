# Written by a separate agent that was given the economic terms in prose and never saw actions.py, the reference
# simulator or the repository. It works on whole-company value and share counts, with no adjustment factor.
# Several event dates inside one gap; own ex-dates before a delayed demerger open.
"""Extra cases for gen.py: several event dates in one gap; own later ex-date during a delayed demerger open."""
import datetime as dt
import math
import random
from collections import Counter

from .brute_wealth import DAY, Co, apply_event, clip, weekdays

SEED, N_SEQ = 20261223, 300
GAP_KINDS = ["capital", "bonus", "dividend", "rights", "capred"]


def plan(rng, sessions, stats):
    """1-3 blocks per sequence, far enough apart that the 70-day spacing holds between blocks."""
    events, blocked = [], set()  # events: (session index, ex_date, kind)

    def ex_date(j):
        if sessions[j].weekday() == 0 and rng.random() < 0.2:
            stats["saturday_ex_date"] += 1
            return sessions[j] - 2 * DAY
        return sessions[j]

    for b in range(rng.choice([1, 2, 3, 3])):
        lo = 30 + 175 * b + rng.randint(0, 55)
        if rng.random() < 0.55:
            kinds = rng.sample(GAP_KINDS, rng.choice([2, 3]))
            hi = lo + rng.randint(10, 60)
            at = sorted(rng.sample(range(lo, hi), len(kinds)))
            for j, k in zip(at, kinds):
                if k == "capital":
                    k = rng.choice(["split", "consolidation"])
                if k == "rights":
                    k = "rights_itm" if rng.random() < 0.85 else "rights_otm"
                events.append((j, ex_date(j), k))
            stats[f"gap_block_{len(kinds)}_dates"] += 1
        else:
            hi = lo + rng.randint(1, 5)  # first open is session hi
            other = rng.choice(["bonus", "split", "consolidation", "dividend"])
            j = rng.randint(lo + 1, hi)
            events += [(lo, ex_date(lo), "demerger"), (j, ex_date(j), other)]
            stats[f"demerger_then_{other}" + ("_on_first_open" if j == hi else "_before_first_open")] += 1
        blocked.update(range(lo, hi))
    return events, blocked


def build(seq_id, rng, sessions, stats):
    events, blocked = plan(rng, sessions, stats)
    h0 = float(rng.choice([1, 10, 100, 137.5, 1000]))
    co = Co(rng.uniform(1500, 20000), rng.uniform(1e6, 1e9), h0)
    bars, expected, actions, ledger = [], {}, [], []
    queue, pending, prev = list(events), None, None
    for i, day in enumerate(sessions):
        while queue and queue[0][0] <= i:
            at, ex, kind = queue.pop(0)
            assert at == i and next(x for x in sessions if x >= ex) == day
            wealth_before, v0 = co.h * co.price, co.V
            if kind == "demerger":
                assert pending is None
                pending = wealth_before
                demerged = co.V * rng.uniform(0.05, 0.35)
                co.V -= demerged
                actions.append({"kind": "demerger", "ex_date": ex.isoformat()})
                continue
            covered = pending is not None  # the demerger's open-based conversion covers it
            act, paid, got = apply_event(rng, co, kind, ex, holder=not covered)
            assert math.isclose(v0 + got, co.V + paid, rel_tol=1e-12), "company value not conserved"
            if not covered:
                assert math.isclose(co.h * co.price, wealth_before, rel_tol=1e-12), ("wealth jump", kind)
            if kind == "capred" and rng.random() < 0.5:
                ledger.append({"effective": act["ex_date"], "ratio": act["new_shares"] / act["old_shares"]})
            else:
                actions.append(act)
        if i in blocked:
            continue
        theo = co.price
        resumed = bool(bars) and bars[-1]["date"] != sessions[i - 1].isoformat()
        opn = theo * (1 + clip(rng.gauss(0, 0.006), 0.02 if resumed else 0.05))
        demerger_bar = pending is not None
        if demerger_bar:
            co.h = pending / opn
            r = clip(rng.gauss(0, 0.015), 0.029)
            co.V = opn * co.N * (1 + r)
            pending = None
        else:
            r = clip(rng.gauss(0, 0.015), 0.05)
            co.V *= 1 + r
        close = co.price
        wealth = co.h * close
        date = day.isoformat()
        bars.append({"date": date, "open": opn, "close": close, "prevclose": close if prev is None else prev[0]})
        expected[date] = wealth
        if prev:
            want = close / opn if demerger_bar else 1 + r
            assert math.isclose(wealth / prev[1], want, rel_tol=1e-10), (seq_id, date)
        prev = (close, wealth)
    assert not queue and pending is None
    return {"id": seq_id, "initial_shares": h0, "sessions": [d.isoformat() for d in sessions],
            "bars": bars, "actions": actions, "ledger_reductions": ledger, "expected": expected}


def generate():
    rng, sessions, stats = random.Random(SEED), weekdays(500), Counter()
    return [build(i + 1, rng, sessions, stats) for i in range(N_SEQ)], stats
