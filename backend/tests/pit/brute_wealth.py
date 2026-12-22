# Written by a separate agent that was given the economic terms in prose and never saw actions.py, the reference
# simulator or the repository. It works on whole-company value and share counts, with no adjustment factor.
# Events spaced apart, same-day groups, demergers, trading gaps.
"""Brute-force corporate-action histories: company value V, shares N, holder shares h. Stdlib only."""
import datetime as dt
import math
import random
from collections import Counter
from pathlib import Path

SEED, N_SEQ, N_SESSIONS, SPACING = 20261222, 600, 500, 70
DAY = dt.timedelta(days=1)


def weekdays(n):
    d, out = dt.date(2014, 1, 1), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += DAY
    return out


# ---------------------------------------------------------------- templates
# A template is (label, [event kinds in documented order], flags)
def templates():
    t = []

    def add(label, evs, **flags):
        t.append((label, evs, flags))

    for k in ("split", "consolidation", "bonus", "rights_itm", "rights_otm", "dividend", "capred", "demerger"):
        add(k, [k])
    add("demerger_halted", ["demerger"], halt=True)
    for other in ("bonus", "split", "dividend"):
        add(f"demerger+{other}", ["demerger", other])
        add(f"demerger+{other}_halted", ["demerger", other], halt=True)
    add("two_dividends", ["dividend", "dividend"])
    for other in ("split", "consolidation", "bonus"):
        add(f"dividend_pre+{other}", ["dividend", other])
        add(f"dividend_post+{other}", [other, "dividend"])
    # three events: dividend first ("pre") or last ("post") so that basis and order agree
    for a, b in (("split", "bonus"), ("bonus", "split")):
        add(f"three:dividend,{a},{b}", ["dividend", a, b])
        add(f"three:{a},{b},dividend", [a, b, "dividend"])
    # ordered pairs that are not dividend + split/bonus
    for a, b in (("split", "bonus"), ("bonus", "split"), ("bonus", "rights_itm"), ("rights_itm", "bonus"),
                 ("dividend", "rights_itm"), ("rights_itm", "dividend")):
        add(f"ordered:{a},{b}", [a, b])
    for k in ("split", "consolidation", "bonus", "dividend"):
        add(f"gap_{k}", [k], gap=True)
    add("gap_dividend_pre+split", ["dividend", "split"], gap=True)
    add("gap_bonus+dividend_post", ["bonus", "dividend"], gap=True)
    add("saturday_split", ["split"], saturday=True)
    add("saturday_bonus", ["bonus"], saturday=True)
    add("saturday_dividend", ["dividend"], saturday=True)
    add("saturday_demerger", ["demerger"], saturday=True)
    return t


# ---------------------------------------------------------------- schedule
def place(rng, sessions, picks):
    """Choose ex_date, halt and gap for each template so spacing rules hold. None if it cannot."""
    for _ in range(500):
        idx = sorted(rng.sample(range(6, len(sessions) - 46), len(picks)))
        out, blocked, ok, prev_ex, prev_end = [], set(), True, None, -10
        for i, (label, evs, fl) in zip(idx, picks):
            if fl.get("saturday"):
                i += (-sessions[i].weekday()) % 5  # next Monday (5 sessions a week)
                ex = sessions[i] - 2 * DAY
            else:
                ex = sessions[i]
            if prev_ex and (ex - prev_ex).days < SPACING:
                ok = False
                break
            lo, hi = i, i  # [lo, hi) = sessions with no bars
            if fl.get("halt"):
                hi = i + rng.randint(1, 5)
            if fl.get("gap"):
                length = rng.randint(10, 40)
                before = rng.randint(0, length - 1)  # 0: ex-date is the first missing session
                lo, hi = max(5, i - before), max(5, i - before) + length
            margin = 8 if ("demerger" in evs or fl.get("gap")) else 2
            if hi > lo:
                if lo - prev_end < margin or not lo <= i < hi:
                    ok = False
                    break
                blocked.update(range(lo, hi))
            elif i - prev_end < margin:
                ok = False
                break
            prev_ex, prev_end = ex, max(hi, i + 1)
            out.append((i, ex, label, evs, fl))
        if ok:
            return out, blocked
    return None


# ---------------------------------------------------------------- company
class Co:
    def __init__(self, price, n, h):
        self.V, self.N, self.h = price * n, n, h

    @property
    def price(self):
        return self.V / self.N


RATIOS = {"split": [(1, 2), (1, 5), (1, 10), (2, 5), (5, 10)],
          "consolidation": [(2, 1), (5, 1), (10, 1), (5, 2)],
          "capred": [(10, 3), (10, 7), (4, 1), (5, 4), (100, 35)]}
BONUS = [(1, 1), (1, 2), (2, 1), (1, 5), (3, 2)]
RIGHTS = [(1, 4), (1, 2), (2, 5), (1, 1), (3, 10)]


def scale_shares(co, factor, holder):
    co.N *= factor
    if holder:
        co.h *= factor


def apply_event(rng, co, kind, ex, holder, comp=None):
    """Apply one event to the company (and to the holder unless a demerger covers it).
    Returns (action dict, cash paid out, subscriptions received)."""
    base = {"ex_date": ex.isoformat()}
    before = co.price
    if kind in ("split", "consolidation", "capred"):
        old, new = rng.choice(RATIOS[kind][:1] if kind == "split" and before < 100 else RATIOS[kind])
        scale_shares(co, new / old, holder)
        name = "capital_reduction" if kind == "capred" else "split"
        return {"kind": name, **base, "old_shares": old, "new_shares": new}, 0.0, 0.0
    if kind == "bonus":
        a, b = rng.choice(BONUS[1:2] if before < 100 else BONUS)
        scale_shares(co, (a + b) / b, holder)
        return {"kind": "bonus", **base, "a": a, "b": b}, 0.0, 0.0
    if kind == "dividend":
        d = before * rng.uniform(0.005, 0.08)
        paid = d * co.N
        co.V -= paid
        if holder:
            co.h += co.h * d / co.price  # market purchase at the ex price; V, N untouched
        return {"kind": "dividend", **base, "amount": d, "component": comp or rng.choice(["interim", "special", "final"])}, paid, 0.0
    a, b = rng.choice(RIGHTS)
    s = before * (rng.uniform(0.3, 0.85) if kind == "rights_itm" else rng.uniform(1.02, 1.3))
    assert s > 0 and (s < before) == (kind == "rights_itm")
    got = 0.0
    if s < before:
        new = co.N * a / b
        got = s * new
        co.V += got
        co.N += new
        if holder:
            p = co.price
            co.h += co.h * (a / b) * (p - s) / p  # value of rights not taken up, bought back at ex price
    return {"kind": "rights", **base, "a": a, "b": b, "issue_price": s}, 0.0, got


def apply_date(rng, co, ex, evs, out):
    """Apply all events of one ex-date. Returns (actions, ledger rows, wealth to restore at the open or None)."""
    demerger = "demerger" in evs
    last, wealth_before = co.price, co.h * co.price
    v0, paid, got, demerged = co.V, 0.0, 0.0, 0.0
    actions, ledger = [], []
    others = [e for e in evs if e != "demerger"]
    two_div = others == ["dividend", "dividend"]
    div_cap = not demerger and len(evs) == 2 and "dividend" in evs and any(e in ("split", "bonus", "consolidation") for e in evs)
    ordered = not demerger and not two_div and not div_cap and len(evs) > 1
    if demerger:
        demerged = co.V * rng.uniform(0.05, 0.35)
        co.V -= demerged
        actions.append({"kind": "demerger", "ex_date": ex.isoformat()})
    if two_div:
        amounts = []
        for comp in ("interim", "special"):
            d = last * rng.uniform(0.005, 0.05)
            amounts.append(d)
            actions.append({"kind": "dividend", "ex_date": ex.isoformat(), "amount": d, "component": comp})
        total = sum(amounts)
        paid = total * co.N
        co.V -= paid
        co.h += co.h * total / (last - total)
    else:
        for pos, kind in enumerate(others):
            act, p, g = apply_event(rng, co, kind, ex, holder=not demerger)
            paid, got = paid + p, got + g
            if kind == "dividend" and not demerger and any(e in ("split", "bonus", "consolidation") for e in evs):
                first_cap = min(i for i, e in enumerate(evs) if e in ("split", "bonus", "consolidation"))
                act["basis"] = "pre" if pos < first_cap else "post"
                act["announcement"] = "circular"
            if ordered:
                act["order"] = pos + 1
            if kind == "capred" and rng.random() < 0.5:
                ledger.append({"effective": act["ex_date"], "ratio": act["new_shares"] / act["old_shares"]})
                out["capred_in_ledger"] += 1
            else:
                actions.append(act)
    assert math.isclose(v0 + got, co.V + paid + demerged, rel_tol=1e-12), "company value not conserved"
    assert co.V > 0 and co.price > 0
    if not demerger:
        # the events alone never change holder wealth
        assert math.isclose(co.h * co.price, wealth_before, rel_tol=1e-12), ("wealth jump", evs)
    return actions, ledger, (wealth_before if demerger else None)


# ---------------------------------------------------------------- history
def clip(x, m):
    return max(-m, min(m, x))


def build(seq_id, rng, sessions, picks, stats):
    placed = place(rng, sessions, picks)
    if placed is None:
        return None
    events, blocked = placed
    h0 = float(rng.choice([1, 10, 100, 137.5, 1000]))
    n0 = rng.uniform(1e6, 1e9)
    co = Co(rng.uniform(1500, 20000), n0, h0)
    bars, expected, actions, ledger = [], {}, [], []
    queue = list(events)
    pending = None  # wealth to restore at the next open (demerger)
    ex_today = False
    prev_close = prev_wealth = None
    for i, day in enumerate(sessions):
        while queue and queue[0][0] <= i:
            at, ex, label, evs, fl = queue.pop(0)
            assert next(x for x in sessions if x >= ex) == sessions[at] and at == i, (ex, sessions[at])
            acts, led, w = apply_date(rng, co, ex, evs, stats)
            actions += acts
            ledger += led
            pending = w if w is not None else pending
            ex_today = True
            stats["date:" + label] += 1
            if i in blocked and fl.get("gap"):
                stats["gap_exdate_without_bar"] += 1
        if i in blocked:
            continue
        theo = co.price
        resumed = bars and bars[-1]["date"] != sessions[i - 1].isoformat()
        u = clip(rng.gauss(0, 0.006), 0.02 if (ex_today or resumed) else 0.05)
        r = clip(rng.gauss(0, 0.015), 0.05)
        opn = theo * (1 + u)
        demerger_bar = pending is not None
        if demerger_bar:
            co.h = pending / opn
            assert math.isclose(co.h * opn, pending, rel_tol=1e-12)
            r = clip(rng.gauss(0, 0.015), 0.029)  # intraday move from the open; total stays within 5%
            co.V = opn * co.N * (1 + r)
            pending = None
        else:
            co.V *= 1 + r
        close = co.price
        wealth = co.h * close
        date = day.isoformat()
        bars.append({"date": date, "open": opn, "close": close, "prevclose": close if prev_close is None else prev_close})
        expected[date] = wealth
        # continuity: only the market move changes wealth
        if prev_wealth is not None:
            want = close / opn if demerger_bar else 1 + r
            assert math.isclose(wealth / prev_wealth, want, rel_tol=1e-10), (seq_id, date, wealth / prev_wealth, want)
        prev_close, prev_wealth, ex_today = close, wealth, False
    assert not queue and pending is None
    return {"id": seq_id, "initial_shares": h0, "sessions": [d.isoformat() for d in sessions],
            "bars": bars, "actions": actions, "ledger_reductions": ledger, "expected": expected}


def generate():
    rng = random.Random(SEED)
    sessions = weekdays(N_SESSIONS)
    stats, deck, seqs = Counter(), [], []
    while len(seqs) < N_SEQ:
        k = rng.choice([0, 1, 2, 3, 3, 4, 4, 5, 5, 5])
        while len(deck) < k:
            new = templates()
            rng.shuffle(new)
            deck = new + deck  # pop from the end, so leftovers are used first
        picks = [deck.pop() for _ in range(k)]
        for _ in range(20):
            trial = Counter()
            s = build(len(seqs) + 1, rng, sessions, picks, trial)
            if s:
                break
        assert s, ("could not place", [p[0] for p in picks])
        stats += trial
        stats[f"sequences_with_{k}_dates"] += 1
        seqs.append(s)
    return seqs, stats
