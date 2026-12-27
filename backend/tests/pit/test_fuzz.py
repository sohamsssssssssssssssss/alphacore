"""
Fuzz test of the #17 simulator, written from the protocol and Amendments 1-12 only.

One seed = one market. A seed makes a *spec* (which names, which events, on which session, which
documents); build() derives every price, ratio, cash amount and row from it, so dropping an event
while shrinking never leaves terms that lie. Even seeds are the value family: no price noise, every
event conserves value, so every return must be 0 (P4). Odd seeds also get noise and defects.

    python -m tests.pit.test_fuzz START COUNT     # batch, one process, Amendment 10 records on every market
    python -m tests.pit.test_fuzz old START COUNT # the same markets without them
    python -m tests.pit.test_fuzz 12 START COUNT  # with the shapes of Amendment 12 as well
    python -m tests.pit.test_fuzz shrink SEED     # shrink one seed and print it
"""
import copy
import datetime
import random
import sys
from collections import Counter
from dataclasses import replace
from datetime import timedelta

from experiments.pit import actions as ac
from experiments.pit import loader, simulator
from experiments.pit.actions import Action
from experiments.pit.aborts import PitAbort, Problem, Reason
from experiments.pit.inputs import Cessation, Config, Market, OpenCase, Part, Payment
from experiments.pit.reader import Kind

import pytest

from .market_helpers import S, market, month_ends

FREE = Config(min_eligible=4, top_divisor=1, spread_bps=0, k_impact=0, stt_rate=0)
ENDS = month_ends(S)
RANKS = [13, 14, 15]
E1, E2, E3 = (S.index(ENDS[i]) + 1 for i in RANKS)
MARK = S.index(ENDS[16]) + 1
ENDS_15 = S.index(ENDS[15])
LAST = len(S) - 1

RECORDS = ("swap", "cash", "ownred", "cancel")          # ledger records; at most one per name
SHARE = ("split", "bonus", "red", "ownred")             # change a share count
VALUE = ("div", "demerger", "scheme")                   # not credited to an undelivered claim (A4 8c)


# ---------------------------------------------------------------- spec -> market

def _factor(e, p):
    """Price factor of event e on a theoretical price p."""
    k = e["k"]
    if k == "split":
        return 1 / e["num"]
    if k == "bonus":
        return e["b"] / (e["a"] + e["b"])
    if k == "red":
        return e["old"] / e["new"]
    if k == "ownred":
        return (1 - e["cf"]) / e["r"]
    return e["g"] if k in VALUE else 1.0


def _count(e):
    k = e["k"]
    return (e["num"] if k == "split" else (e["a"] + e["b"]) / e["b"] if k == "bonus"
            else e["new"] / e["old"] if k == "red" else e["r"] if k == "ownred" else 1.0)


def _date(i, wk):
    """Session i, or (wk, Mondays only) a closed day just before it that takes effect on it."""
    return S[i] - timedelta(days=wk) if wk and S[i].weekday() == 0 else S[i]


def gaps(spec):
    """(name, first missing session, last missing session or None=never, documented)."""
    out = list(spec["stops"]) + [(n, 0, first - 1, False) for n, first in spec.get("late", {}).items() if n in spec["names"]]
    for e in spec["events"]:
        if e["k"] in ("swap", "cash", "cancel"):
            last = e["i"] - max(e["lag"], 1 if _date(e["i"], e["wk"]) != S[e["i"]] else 0)
            out.append((e["n"], last + 1, None, e["doc"]))
        elif e["k"] == "ownred" and not e["keeps"]:
            out.append((e["n"], e["i"] + 1, e["i"] + e["gap"], e["doc"]))
    return out


def traded(spec, name, i):
    return not any(n == name and a <= i and (b is None or i <= b) for n, a, b, _ in gaps(spec))


def swapped_on(spec, e):
    """The session on which a record takes effect: the legal one, or the documented stop if it trades on (A10 §1)."""
    if "legal" not in e or not any(traded(spec, e["n"], j) for j in range(e["legal"] + 1, MARK + 1)):
        return e.get("legal", e["i"])
    stops = {a for n, a, _, doc in gaps(spec) if n == e["n"] and doc and a > e["legal"]}
    return stops.pop() if len(stops) == 1 else e["legal"]    # no single stop: it aborts


def settled(p, start=0):
    """
    What the rules count of part p, as {offset from session e["i"]: fraction}, worked out from the spec alone.
    start: the offset of the session on which the record takes effect.
    """
    if p["t"] == "cash":
        return {p["d"]: p["g"]}
    closes = {} if p["close"] is None else {p["close"]: p["g"], p["close"] + 1: 3.5}  # as _part prices them
    if p.get("before"):
        closes[-p["before"]] = 1.5
    first = min((d for d in closes if d >= start), default=None)
    out, traded_first = {}, first is not None and (p["red"] is None or first < p["red"])
    out[first if traded_first else p["red"]] = closes[first] if traded_first else p["g"]
    for g, ex, paid in p["div"]:
        if ex <= first if traded_first else paid <= p["red"]:
            out[paid] = out.get(paid, 0.0) + g
    return out


def by_day(pairs):
    out = {}
    for d, g in pairs:
        out[d] = out.get(d, 0.0) + g
    return out


def _part(p, k, at, unit):
    """(Part, {(isin, series): closes}); unit: rupees per old share, in the document's basis, that a fraction of 1 is."""
    day = lambda d: S[max(0, min(at + d, LAST))]
    if p["t"] == "cash":
        return Part("cash", "p", amount=p["g"] * unit, paid=day(p["d"])), {}
    key = f"INESEC{k}", "P1"
    pays = [Payment("dividend", g * unit / 0.5, day(paid), "p", ex_date=day(ex)) for g, ex, paid in p["div"]]
    if p["red"] is not None:  # the price side is worth something else when the redemption is what counts
        pays.append(Payment("redemption", p["g"] * unit / 0.5, day(p["red"]), "p"))
    closes = {} if p["close"] is None else {day(p["close"]): p["g"] * unit / 0.5, day(p["close"] + 1): 7.0 * unit}
    if p.get("before"):
        closes[day(-p["before"])] = 3.0 * unit
    return Part("security", "p", units=0.5, isin=key[0], series=key[1], payments=tuple(pays)), {key: closes}


def build(spec):
    names = spec["names"]
    evs = [e for e in spec["events"] if e["n"] in names and e.get("acq", e["n"]) in names]
    spec = dict(spec, events=evs, stops=[s for s in spec["stops"] if s[0] in names])
    theo, divs, count = {}, {}, {}
    for n in names:
        p, prices = spec["base"][n], []
        for i in range(len(S)):
            todays = [e for e in evs if e["n"] == n and e["i"] == i]
            for e in sorted(todays, key=lambda e: e["k"] != "div"):   # dividend first (A5 11)
                if e["k"] == "div":
                    divs[id(e)] = p * (1 - e["g"])
                p *= _factor(e, p)
            prices.append(p)
        theo[n] = prices

    def sc(n, t):
        out = 1.0
        for e in evs:
            if e["n"] == n and e["i"] <= t and e["k"] in SHARE:
                out *= _count(e)
        return out

    def price_fn(n):
        noise = spec["noise"].get(n, ())

        def f(i):
            if not traded(spec, n, i):
                return None
            p = theo[n][i]
            for j, mult in noise:
                if i >= j:
                    p *= mult
            return p
        return f

    fns = {n: price_fn(n) for n in names}
    actions, cess, schemes, reviews = {n: [] for n in names}, {n: [] for n in names}, {}, {}
    part_closes = {}
    for k, e in enumerate(evs):
        n, i, kind = e["n"], e["i"], e["k"]
        day, src = _date(i, e["wk"]), f"src{k}"
        common = dict(separate_evidence=f"sep{k}")
        if kind == "split":
            actions[n].append(Action(n, Kind.SPLIT, day, src, old_shares=1.0, new_shares=float(e["num"]), **common))
        elif kind == "bonus":
            actions[n].append(Action(n, Kind.BONUS, day, src, a=float(e["a"]), b=float(e["b"]), **common))
        elif kind == "red":
            actions[n].append(Action(n, Kind.REDUCTION, day, src, old_shares=float(e["old"]),
                                     new_shares=float(e["new"]), **common))
        elif kind == "div":
            actions[n].append(Action(n, Kind.DIVIDEND, day, src, amount=divs[id(e)], component=e["comp"], **common))
        elif kind == "demerger":
            actions[n].append(Action(n, Kind.DEMERGER, day, src, **common))
        elif kind == "scheme":
            actions[n].append(Action(n, Kind.DEMERGER, day, src, if_trading=True, **common))
            schemes.setdefault(n, set()).add(day)
        elif kind == "cancel":
            cess[n].append(Cessation(n, "cancelled", src, effective=day))
        else:
            dsh, dca = min(i + e.get("dsh", 0), LAST), min(i + e.get("dca", 0), LAST)
            later = None if e["terms"] is None else max(0, min(i + e["terms"], LAST))
            t = i                                            # session whose share basis the document uses
            if not e["conf"]:
                # an undated document could have been written at any time: `asof` says when this one was
                t = later if later is not None else {"eff": i, "share": dsh, "cash": dca, "end": LAST}[e.get("asof", "share")]
            per = sc(n, i) / sc(n, t)                        # effective-basis shares per basis-t share
            old_unit, parts = theo[n][i] * per, []               # a part is stated per old share, like the cash
            on_top = sum(sum(settled(p).values()) for p in e.get("parts", ()))
            for j, p in enumerate(e.get("parts", ())):
                part, closes = _part(p, f"{k}-{j}", i, old_unit)
                parts.append(part)
                part_closes.update(closes)
            if "legal" in e:
                day = S[e["legal"]]
            kw = dict(effective=day, terms_dated=None if later is None else S[later],
                      basis_confirmed=f"conf{k}" if e["conf"] else "")
            if kind == "cash":
                rec = Cessation(n, "cash", src, cash_per_share=theo[n][i] * per * e["mult"] * (1 - on_top), parts=tuple(parts),
                                cash_date=_date(dca, e["wkc"]), **kw)
            elif kind == "swap":
                b = e["acq"]
                f = min(spec["late"][b], LAST) if e.get("listing", 0) > i else i  # the session whose acquirer basis values the claim
                tb = f if e["conf"] else t
                if "listing" in e:
                    gone = max(0, e["listing"] - LAST)            # it lists after the data ends
                    kw.update(listing_date=S[min(e["listing"], LAST)] + timedelta(gone), listing_source="l")
                ratio = (1 - e["cf"] - on_top) * theo[n][i] / theo[b][f]
                cash = e["cf"] * theo[n][i]
                rec = Cessation(n, "swap", src, acquirer=b, ratio=ratio * e["mult"] * per / (sc(b, f) / sc(b, tb)), parts=tuple(parts),
                                share_date=_date(dsh, e["wkc"]), cash_per_share=cash * per,
                                cash_date=_date(dca, e["wkc"]) if cash else None, **kw)
            else:                                            # own capital reduction
                cash = e["cf"] * theo[n][i - 1]              # per share before the reduction
                then = sc(n, t) / _count(e) if t >= i else sc(n, t)  # old shares, so without the reduction itself
                per = sc(n, i - 1) / then
                rec = Cessation(n, "reduction", src, ratio=e["r"] * e["mult"], cash_per_share=cash * per,
                                cash_date=_date(dca, e["wkc"]) if cash else None,
                                share_date=_date(dsh, e["wkc"]), **kw)
            cess[n].append(rec)
            if e.get("dup"):                                 # a second document, same terms (A9 10)
                d = max(0, min(i + e["dup"], LAST))
                cess[n].append(replace(rec, source=src + "b", terms_dated=S[d], basis_confirmed=""))
    for e in evs:                                            # documented order and basis (A2 3, A5 11)
        if e["k"] == "div" and e.get("docd"):
            day = _date(e["i"], e["wk"])
            same = [a for a in actions[e["n"]] if a.ex_date == day]
            if any(a.kind in (Kind.SPLIT, Kind.BONUS) for a in same):
                actions[e["n"]] = [a if a.ex_date != day else replace(
                    a, order=1 if a.kind == Kind.DIVIDEND else 2,
                    basis="pre" if a.kind == Kind.DIVIDEND else None, announcement="ann",
                    announced=day - timedelta(20), established_by="circular") for a in actions[e["n"]]]
    for n, a, b, doc in gaps(spec):
        if doc and a <= LAST:
            cess[n].append(Cessation(n, "suspension", f"sus-{n}-{a}", effective=S[max(a, 0)]))
    m = market(fns, RANKS, actions={n: v for n, v in actions.items() if v},
               cessations={n: v for n, v in cess.items() if v}, scheme_dates=schemes, part_closes=part_closes)
    # A reduction booked as a claim puts no factor on the history, so its resumption can look like a
    # missing action; that date alone gets the "official files checked, no action found" record.
    for e in evs:
        if e["k"] == "ownred" and not e["keeps"]:
            back = [d for d in S[e["i"] + 1:] if d in m.rows[e["n"]]]
            if back:
                before = max(d for d in m.rows[e["n"]] if d < back[0])
                if not 0.7 < m.rows[e["n"]][back[0]].open / m.rows[e["n"]][before].close < 1.4:
                    reviews[e["n"], back[0]] = "no_missing_action"
    links = {}
    for n, i in spec.get("links", ()):
        links.setdefault(n, set()).add(S[i])
    return as_loaded(replace(m, reviews=reviews, link_dates=links))


def as_loaded(m):
    """
    The loader's dating of swaps (A10 §1 and §2) and its routing of scheme rows (A5 §1), which these markets
    bypass: only a name that keeps trading has
    `if_trading`; otherwise a record within 60 days governs and the row is not read, or the row stays a plain event.
    """
    m = simulator.placed(m)
    actions = {}
    for n, acts in m.actions.items():
        actions[n] = []
        for a in acts:
            if a.if_trading and not ac.keeps_trading(m.rows[n], m.sessions, a.ex_date):
                if loader._beside_consideration(m.cessations.get(n, []), a.ex_date):
                    continue
                a = replace(a, if_trading=False)
            actions[n].append(a)
    return replace(m, actions=actions)


# ---------------------------------------------------------------- generator

def value_unsafe(spec):
    """Events under which the rules themselves lose value; the value family must not hold them."""
    bad, evs = [], spec["events"]
    for e in evs:
        if e["k"] == "cancel":
            bad.append(e)
        if e["k"] == "scheme" and not any(traded(spec, e["n"], j) for j in range(e["i"] + 1, e["i"] + 6)):
            bad.append(e)  # not read as a value factor (A5 §1), so it may not move a price
        if e["k"] == "swap":
            who, i = e["acq"], e["i"]
            first = next((j for j in range(i, len(S)) if traded(spec, who, j)), LAST)
            end = max(i + e["dsh"], first)
        elif e["k"] == "ownred" and not e["keeps"]:
            who, i = e["n"], e["i"]
            end = max(i + e["dsh"], i + e["gap"] + 1)
        else:
            continue
        bad += [x for x in evs if x is not e and x["n"] == who and i < x["i"] <= end
                and (x["k"] in VALUE or x["k"] == "ownred" and x["cf"])]
    return bad


def generate(seed):
    rng = random.Random(seed)
    conserve = seed % 2 == 0
    dirty = 0.0 if conserve else 1.0
    names = [f"N{j:02d}" for j in range(rng.choice((6, 7, 7)))]
    spec = {"seed": seed, "conserve": conserve, "names": names,
            "base": {n: float(rng.choice((50, 100, 100, 200, 400))) for n in names},
            "noise": {}, "events": [], "stops": []}
    if not conserve:
        for n in names:
            spec["noise"][n] = [(rng.randrange(E1 - 20, MARK + 8), rng.uniform(0.93, 1.07))
                                for _ in range(rng.randrange(4))]
    days = [E1, E2, E3, MARK]

    def defect(p):
        return rng.random() < p * (1 if conserve else 2)

    def when():
        if rng.random() < 0.65:
            i = rng.choice(days) + rng.choice((-5, -3, -2, -1, -1, 0, 1, 1, 2, 3, 6))
        else:
            i = rng.randrange(E1 - 8, MARK + 5)
        wk = 0
        if rng.random() < 0.18:
            i, wk = i - S[i].weekday(), rng.choice((1, 2))
        return i, wk

    target = rng.choice((2, 2, 3, 3, 4, 5, 6))
    tries = 0
    records, stopped, follow = {}, set(), None
    while len(spec["events"]) < target and tries < 60:
        tries += 1
        kind = rng.choice(("swap",) * 6 + ("cash",) * 2 + ("ownred",) * 3 + ("split",) * 3 +
                          ("bonus", "red", "scheme", "demerger") + ("div",) * 2 +
                          (() if conserve else ("cancel",)))
        i, wk = when()
        n = rng.choice(names)
        # bias: events pile onto names already involved (acquirers and replaced names)
        involved = [e.get("acq", e["n"]) for e in spec["events"]]
        if involved and rng.random() < 0.55:
            n = rng.choice(involved)
        aimed = bool(follow) and rng.random() < 0.6         # next event: between, at and after share and cash dates
        if aimed:
            who, at, dsh, dca = follow
            n, wk = rng.choice(who), 0
            i = at + rng.choice((dsh, dca, (dsh + dca) // 2, max(dsh, dca))) + rng.choice((-2, -1, 0, 0, 1, 2, 4, 7))
            if rng.random() < 0.12:
                i = rng.randrange(MARK, LAST + 1)           # long after
            if rng.random() < 0.6:
                kind = rng.choice(("split", "bonus"))
        follow = None
        e = {"k": kind, "n": n, "i": i, "wk": wk}
        if kind == "split":
            e["num"] = 2
        elif kind == "bonus":
            e.update(a=1, b=rng.choice((1, 2)))
        elif kind == "red":
            e.update(old=2, new=1)
        elif kind == "div":
            e.update(g=rng.choice((0.9, 0.95, 0.99)), comp=rng.choice(("interim", "final", "special")), docd=rng.random() < 0.5)
        elif kind in ("demerger", "scheme"):
            e.update(g=rng.choice((0.65, 0.8, 0.9)))
        else:
            if n in records and not defect(0.03):
                continue
            e.update(wkc=rng.choice((0, 0, 0, 1)), mult=1.0 if conserve or rng.random() < 0.6 else rng.uniform(.7, 1.3),
                     terms=None if rng.random() < 0.6 else rng.choice((-25, -10, -3, -1, 0, 2, 8, 20)),
                     conf=rng.random() < 0.3, dup=rng.choice((0,) * 9 + (-3, -20)),
                     doc=not defect(0.03), lag=rng.choice((0, 0, 1, 1, 2, 4, 12)),
                     dsh=rng.choice((0, 1, 2, 3, 6, 15, 30)), dca=rng.choice((0, 1, 5, 20, 40)),
                     asof=rng.choice(("eff", "share", "cash", "end")))
            if kind == "swap":
                others = [x for x in names if x != n]
                pool = [x for x in others if x not in records] or others
                chain = [x for x in others if x in records]
                e["acq"] = rng.choice(chain if chain and rng.random() < 0.45 else pool)
                e["cf"] = 0.0 if rng.random() < 0.65 else rng.choice((0.2, 0.5))
            if kind == "ownred":
                keeps = rng.random() < 0.5
                e.update(keeps=keeps, r=rng.choice((0.5, 0.8, 1.0)), cf=rng.choice((0.1, 0.25, 0.4, 0.4, 0.0 if not keeps else 0.2)),
                         gap=rng.choice((5, 6, 8, 12, 25)))
                e["dsh"] = min(e["dsh"], e["gap"])
        # keep the market mostly free of self-contradiction
        if not E1 - 10 <= i <= (LAST if aimed else MARK + 12):
            continue
        rec = records.get(n)
        gone_split = aimed and kind in ("split", "bonus")    # a replaced company can still have a later split
        if rec and rec["k"] in ("swap", "cash", "cancel") and i >= rec["i"] and not gone_split and not defect(0.03):
            continue
        if kind in ("swap", "cash", "cancel") and any(x["n"] == n and x["i"] >= i for x in spec["events"]) and not defect(0.03):
            continue
        if kind in ("ownred", "red") and any(x["n"] == n and x["k"] in ("ownred", "red") for x in spec["events"]) and not defect(0.03):
            continue
        if kind in ("ownred", "scheme") and i in (E1, E2, E3) and not defect(0.15):
            continue
        clash = [x for x in spec["events"] if x["i"] == i and (x["n"] == n or x.get("acq") == n or x["n"] == e.get("acq"))]
        if clash and not defect(0.06):
            continue
        ends_early = kind in ("swap", "cash", "cancel", "ownred") and not e.get("keeps") and i <= ENDS_15
        if ends_early and len(stopped | {n}) > 3 and not defect(0.02):
            continue
        spec["events"].append(e)
        if i <= MARK + 12:
            days.append(i)
        if kind in RECORDS:
            records[n] = e
        if kind in ("swap", "cash", "ownred"):
            follow = ((e["acq"], e["acq"], n) if kind == "swap" else (n,)), i, e["dsh"], e["dca"]
        if ends_early:
            stopped.add(n)
    for _ in range(rng.choice((0, 0, 0, 1, 1, 2))):
        n = rng.choice(names)
        a = rng.choice(days) + rng.choice((-2, -1, 0, 1))
        b = a + rng.choice((0, 0, 1, 2, 4, 9, 30)) if rng.random() > 0.08 * dirty else None
        if a <= ENDS_15 and len(stopped | {n}) > 3:
            continue
        if a <= ENDS_15:
            stopped.add(n)
        spec["stops"].append((n, a, b, not defect(0.03)))

    def blocked(e):  # a priced-at-open event with no open in the next 5 sessions, or a swap into a silent acquirer
        if e["k"] == "demerger" or e["k"] == "scheme":
            return not any(traded(spec, e["n"], j) for j in range(e["i"], e["i"] + 6))
        if e["k"] == "swap":
            return not any(traded(spec, e["acq"], j) for j in range(e["i"], e["i"] + 6))
        return False

    for e in [e for e in spec["events"] if blocked(e)]:
        if not defect(0.05):
            spec["events"].remove(e)
    if conserve:
        while value_unsafe(spec):
            spec["events"].remove(value_unsafe(spec)[0])
    return spec


def generate10(seed):
    """generate(seed) with Amendment 10 records laid over it, from a stream of its own."""
    spec, rng = generate(seed), random.Random(seed * 7919 + 10)
    conserve, late = spec["conserve"], {}
    odd = lambda p: rng.random() < p * (1 if conserve else 2)
    records = [e for e in spec["events"] if e["k"] in ("swap", "cash")]
    if len(records) < 2 and rng.random() < 0.8:
        busy = {x for e in spec["events"] for x in (e["n"], e.get("acq"))} | {s[0] for s in spec["stops"]}
        free = [n for n in spec["names"] if n not in busy]
        if len(free) > 1 and len(busy) < 4:
            kind = rng.choice(("swap", "swap", "swap", "cash"))
            e = {"k": kind, "n": free[0], "i": rng.choice((E1, E2, E3)) + rng.choice((-6, -2, -1, 0, 1, 3, 8)), "wk": 0,
                 "wkc": 0, "mult": 1.0, "terms": rng.choice((None, -40, -3)), "conf": rng.random() < 0.4, "dup": 0,
                 "doc": True, "lag": 1, "dsh": rng.choice((0, 2, 9, 30)), "dca": rng.choice((0, 5, 20)), "asof": "eff"}
            if kind == "swap":
                e.update(acq=free[1], cf=rng.choice((0.0, 0.0, 0.2)))
            spec["events"].append(e)
            records.append(e)
    for k, e in enumerate(records):
        i = e["i"]
        if e["k"] == "cash" and rng.random() < 0.4:
            e["dca"] = -rng.choice((1, 4, 30))              # an offer paid before the delisting (A10 §3)
        if e["k"] == "swap" and rng.random() < 0.5:         # trades past the legal date (A10 §1)
            e.update(legal=i - rng.choice((2, 3, 5, 8, 15, 30, 60)), wk=0, lag=1, doc=not odd(0.03))
            if rng.random() < 0.3:
                e["dsh"] = -rng.choice((1, 4, 12))
            if odd(0.05):
                e["lag"] = rng.choice((0, 3, 12))
        if e["k"] == "swap" and rng.random() < 0.45:        # the acquirer lists later (A10 §2)
            x, first = f"X{k}", min(i + rng.choice((1, 2, 5, 9, 17, 24, 40, 55, 80)), LAST + 3)
            e.update(acq=x, listing=first - rng.choice((0, 0, 0, 1, 5, 6 if odd(0.1) else 2)))
            spec["names"].append(x)
            late[x] = first
            spec["base"][x] = float(rng.choice((50, 130, 300)))
            if not conserve:
                spec["noise"][x] = [(first + rng.randrange(1, 12), rng.uniform(0.9, 1.1))]
            if rng.random() < 0.35:
                j = min(i + rng.choice((0, 2, first - i, first - i + 1, first - i + 6, 45)), LAST)
                spec["events"].append({"k": "split", "n": x, "i": j, "wk": 0, "num": 2})
        if rng.random() < 0.6:                              # later cash and second securities (A10 §4)
            parts = []
            for _ in range(rng.choice((1, 1, 2, 3))):
                when = lambda: rng.choice((0, 1, 2, 4, 9, 14, 22, 23, 30, 44)) if i < E3 else rng.choice((0, 1, 2, 4, 9))
                g = rng.choice((0.05, 0.1, 0.2))
                if rng.random() < 0.45:
                    parts.append({"t": "cash", "g": g, "d": -1 if odd(0.03) else when()})
                    continue
                c, r = when(), when()
                which = rng.random()
                c, r = (c, None) if which < 0.4 else (None, r) if which < 0.7 else (c, r)
                ends = [x for x in (c, r) if x is not None]
                div = []
                for _ in range(rng.choice((0, 0, 1, 2))):
                    ex = max(0, rng.choice(ends) + rng.choice((-9, -3, -1, 0, 1)))
                    div.append((rng.choice((0.01, 0.03)) + 0.001 * len(div), ex, ex + rng.choice((0, 1, 3, 12))))
                parts.append({"t": "sec", "g": g, "close": c, "red": r, "div": div, "before": rng.choice((0, 0, 0, 7))})
            e["parts"] = parts
    spec["late"] = late
    if rng.random() < 0.3:
        spec["cases"] = [(rng.choice(spec["names"]), rng.choice((None, rng.randrange(E1 - 60, LAST), rng.choice(
            (E1, E2, E3, MARK)) + rng.choice((-1, 0, 1))))) for _ in range(rng.choice((1, 1, 2)))]
    if conserve:
        while value_unsafe(spec):
            spec["events"].remove(value_unsafe(spec)[0])
    return spec


def generate12(seed):
    """generate10(seed) with the shapes of Amendment 12 laid over it: they lose value by the rules, so P4 is not asked."""
    spec, rng = generate10(seed), random.Random(seed * 104729 + 12)
    spec["conserve"] = False
    doc = lambda **kw: {"wk": rng.choice((0, 0, 0, 1)), "doc": True, "lag": rng.choice((0, 1, 1, 3)), **kw}
    busy = {x for e in spec["events"] for x in (e["n"], e.get("acq"))} | {s[0] for s in spec["stops"]}
    free = [n for n in spec["names"] if n not in busy]
    at = lambda: rng.choice((E1, E2, E3, MARK)) + rng.choice((-6, -3, -1, 1, 2, 4, 8, 13))
    if rng.random() < 0.7:                                   # a cash reduction, then a cancellation (11)
        own = [e for e in spec["events"] if e["k"] == "ownred" and not e["keeps"]]
        if not own and free:
            own = [doc(k="ownred", n=free.pop(), i=at(), wk=0, wkc=0, mult=1.0, terms=rng.choice((None, -9)), conf=False, dup=0,
                       dsh=rng.choice((-4, 0, 3, 12, 40)), dca=rng.choice((-4, 0, 5, 40)), asof="eff", keeps=False,
                       r=rng.choice((0.5, 1.0)), cf=rng.choice((0.1, 0.4)), gap=rng.choice((6, 12, 90)))]
            spec["events"] += own
        for e in own:
            i = min(e["i"] + rng.choice((0, 1, 2, 5, 9, 16, 24, 45)), LAST)
            spec["events"].append(doc(k="cancel", n=e["n"], i=i, lag=0 if rng.random() < 0.7 else 2))
    if rng.random() < 0.15 and free:                         # a swap that names the company itself (10)
        n = free.pop()
        spec["events"].append(doc(k="swap", n=n, acq=n, i=at(), wkc=0, mult=1.0, terms=-9, conf=False, dup=0, dsh=rng.choice((0, 9)),
                                  dca=0, asof="eff", cf=0.0))
    swaps = [e for e in spec["events"] if e["k"] in ("swap", "cash")]
    if rng.random() < 0.4 and swaps:                         # an ISIN change with no share ratio (12)
        e = rng.choice(swaps)
        spec["links"] = [(rng.choice((e["n"], e.get("acq", e["n"]))), max(0, min(e["i"] + rng.choice((-30, -5, -1, 0, 1, 3, 9, 40)), LAST)))]
    for e in swaps:                                          # shares and cash dated before the effective session (1)
        if rng.random() < 0.2 and "listing" not in e:
            e["dsh" if e["k"] == "swap" else "dca"] = -rng.choice((1, 3, 8))
    return spec


# ---------------------------------------------------------------- properties

BASKET = Config(min_eligible=4, top_divisor=2)               # with the real costs


def case_oracle(spec, m, result):
    """
    {name: must an open case on it abort} for the names the spec settles alone: a name that was converted, and a
    name no record or claim touches, which is held or listed (every name is on every list) from the results.
    """
    touched = {x for n, v in m.cessations.items() for c in v for x in (n, c.acquirer)}
    out = {}
    for name, at in spec["cases"]:
        since = m.sessions[0] if at is None else S[at]
        if name in touched or name not in m.rows:
            gone = any(c.kind in ("swap", "cash", "cancelled") for c in m.cessations.get(name, []))
            held = [r for r in result.rebalances if name in r.holdings]
            if gone and held and since <= m.terminal and name not in result.rebalances[-1].holdings and all(
                    c.effective <= m.terminal for c in m.cessations[name] if c.kind != "suspension"):
                # converted: held into the effective session, or bought at its open. A name sold before is not settled here
                for c in m.cessations[name]:
                    into = [r for r in result.rebalances if r.day < c.effective][-1:]
                    into += [r for r in result.rebalances if r.day == c.effective]
                    if c.kind != "suspension" and any(name in r.holdings for r in into):
                        out[name] = True
            continue
        days = [r.day for r in result.rebalances] + [m.terminal]
        held = any(name in r.holdings and b >= since for r, b in zip(result.rebalances, days[1:]))
        held |= name in result.rebalances[-1].holdings and S[MARK] not in m.rows[name]  # frozen at the mark
        listed = False
        for rank in m.members:
            window = S[S.index(rank) - 252:S.index(rank) + 1]
            rows = [m.rows[name].get(d) for d in window]
            listed |= rank >= since and all(rows) and sum(r.close * r.qty for r in rows[-63:]) / 63 >= 1e7
        out[name] = out.get(name, False) or held or listed
    return out


def rewritten(m, t, seed):
    """The same documents, every price after session t moved by one factor per security."""
    rng, day = random.Random(seed), S[t]
    rows = {}
    for n, by_day in m.rows.items():
        x, first = rng.uniform(0.85, 1.15), True
        rows[n] = {}
        for d, r in by_day.items():
            if d > day:
                r = replace(r, open=r.open * x, close=r.close * x, prevclose=r.prevclose * (1 if first else x))
                first = False
            rows[n][d] = r
    closes = {k: {d: v * (1.7 if d > day else 1) for d, v in c.items()} for k, c in m.part_closes.items()}
    return replace(m, rows=rows, part_closes=closes)



def walk(m):
    """Phase 1 as the runner assembles it: the walk, and the action checks and 40% review of the names in scope."""
    try:
        w = simulator.walk(simulator.Data(m), FREE)
    except PitAbort as x:                                    # the start and invested gates raise
        return x.problems
    scope = set(w.held) | {c.acquirer for s in w.held for c in m.cessations.get(s, []) if c.acquirer in m.rows}
    out = list(w.problems)
    for s in sorted(scope):  # the loader's abort for a scheme row its ex-date open may not price
        for d in m.scheme_dates.get(s, ()):
            if (any(a.ex_date == d and a.kind is Kind.DEMERGER and not a.if_trading for a in m.actions.get(s, []))
                    and loader._stops_after_ex_date(m.rows[s], m.sessions, d)):
                out.append(Problem(Reason.NO_OPEN_WITHIN_5, "scheme row without a later trade or a record", s, d))
    for s in sorted(scope):
        spans = w.held.get(s, [])
        out += simulator.security_events(m, s, held=lambda day, spans=spans: any(a < day <= b for a, b in spans)).problems
    return list(dict.fromkeys(out))


def raw_book(m):
    d = simulator.Data(m)
    book = simulator._Book(d, FREE.budget)
    cm = simulator.CostModel(k_impact=0, brokerage_per_trade=0.0, stt_rate=0)
    for rank, day in simulator.schedule(d):
        book.advance(day, consider=True)
        book.trade(rank, day, sorted(d.eligible(rank)[1]), cm, FREE, False)
    book.terminal_value(m.terminal, consider=True)


def rename(m):
    """Same market, sort order of the securities reversed."""
    new = {n: f"Z{99 - j:02d}" for j, n in enumerate(sorted(m.rows))}

    def keyed(d, fn=lambda n, v: v):
        return {new[n]: fn(n, d[n]) for n in sorted(d, key=new.get)}

    pair = lambda d: {(new[n], x): v for (n, x), v in d.items()}
    return Market(
        m.sessions,
        keyed(m.rows, lambda n, r: {d: replace(x, symbol=new[n], isin=f"ISIN-{new[n]}") for d, x in r.items()}),
        keyed(m.actions, lambda n, v: [replace(a, symbol=new[n]) for a in v]),
        {d: frozenset(new[n] for n in v) for d, v in m.members.items()},
        m.terminal,
        cessations=keyed(m.cessations, lambda n, v: [
            replace(c, security=new[n], acquirer=new.get(c.acquirer, c.acquirer)) for c in v]),
        reviews=pair(m.reviews),
        scheme_dates=keyed(m.scheme_dates),
        part_closes=m.part_closes,
        open_cases=keyed(m.open_cases),
        link_dates=keyed(m.link_dates),
    ), new


def shuffled(m, seed):
    rng = random.Random(seed)

    def mix(d):
        return {n: rng.sample(v, len(v)) for n, v in d.items()}

    return replace(m, actions=mix(m.actions), cessations=mix(m.cessations))


def cut(m, t):
    """Only what has taken effect by session t; the terminal mark moves to t."""
    day = S[t]
    sessions = [d for d in m.sessions if d <= day]
    keep = lambda d: {n: kept for n, v in d.items() if (kept := v(n))}
    return Market(
        sessions,
        {n: {d: r for d, r in v.items() if d <= day} for n, v in m.rows.items()},
        {n: [a for a in v if a.ex_date <= day] for n, v in m.actions.items()},
        {d: v for d, v in m.members.items() if S[S.index(d) + 1] < day},
        day,
        cessations={n: [c for c in v if c.effective <= day] for n, v in m.cessations.items()},
        reviews={(n, d): v for (n, d), v in m.reviews.items() if d <= day},
        scheme_dates={n: {d for d in v if d <= day} for n, v in m.scheme_dates.items()},
        part_closes={k: {d: p for d, p in v.items() if d <= day} for k, v in m.part_closes.items()},
        link_dates={n: {d for d in v if d <= day} for n, v in m.link_dates.items()},
    )


def keys(problems, back=None):
    back = back or {}
    return {(p.reason.value, back.get(p.symbol, p.symbol), str(p.on)) for p in problems}


def close(a, b):
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def same(a, b):
    return len(a) == len(b) and all(map(close, a, b))


def same_books(a, b):
    return len(a) == len(b) and all(
        x.day == y.day and close(x.equity, y.equity) and close(x.claims, y.claims)
        and x.holdings.keys() == y.holdings.keys()
        and all(close(q, y.holdings[n]) for n, q in x.holdings.items()) for x, y in zip(a, b))


def money(p):
    """A gate that needs rupees, so that only phase 2 can meet it. A trade step that raises equity is a fault."""
    return p.reason in (Reason.LOCKED_ABOVE_TARGET, Reason.INVESTED_GATE) and "raised equity" not in p.detail


def check(spec, stats=None):
    """[(property, detail)] that fail on this spec."""
    stats = Counter() if stats is None else stats
    fails, stage = [], "build"
    try:
        m = build(spec)
        stage = "walk"
        problems = walk(m)
        passed = not problems
        stats["passed"] += passed
        stats["passed_2plus"] += passed and len(spec["events"]) >= 2
        for p in problems:
            stats["reason:" + p.reason.value] += 1
        result = None
        if passed:
            stage = "simulate"
            try:
                result = simulator.simulate(m, FREE)
            except PitAbort as x:
                fails.append(("P2", f"walk passed, simulate aborts: {sorted(keys(x.problems))}"))
            stage = "raw book"
            try:
                raw_book(m)
            except PitAbort as x:
                fails.append(("P2", f"walk passed, raw book aborts: {sorted(keys(x.problems))}"))

        renamed, new = rename(m)
        for prop, stage, other, back in (("P1", "renamed", renamed, {v: k for k, v in new.items()}),
                                         ("P5", "shuffled", shuffled(m, spec["seed"]), {})):
            got = walk(other)
            reductions = Counter(e["n"] for e in spec["events"] if e["k"] == "ownred")
            if prop == "P5" and got and problems and max(reductions.values(), default=0) > 1:
                continue                                     # contradictory records: either order aborts, for either reason
            if keys(got, back) != keys(problems):
                fails.append((prop, f"problems {sorted(keys(problems))} vs {stage} {sorted(keys(got, back))}"))
            elif result:
                try:
                    r = simulator.simulate(other, FREE)
                except PitAbort as x:
                    fails.append((prop, f"{stage} simulate aborts: {sorted(keys(x.problems, back))}"))
                else:
                    if not same(r.returns, result.returns):
                        fails.append((prop, f"returns {result.returns} vs {stage} {r.returns}"))

        if result:
            rng = random.Random(spec["seed"])
            near = [e["i"] + rng.choice((-1, 0, 1, 2)) for e in spec["events"]]
            near = [t for t in near if E1 + 1 < t < MARK]
            for t in [E3] + ([rng.choice(near)] if near else [E2]):
                stage = f"cut at {t}"
                short = cut(m, t)
                if walk(short):
                    continue
                stats["P3"] += 1
                try:
                    r = simulator.simulate(short, FREE)
                except PitAbort as x:
                    fails.append(("P2", f"cut at session {t}: walk passed, simulate aborts {sorted(keys(x.problems))}"))
                    continue
                before = [x for x in result.rebalances if x.day < S[t]]
                if not same_books(before, r.rebalances):
                    a, b = ([(str(x.day), x.equity, x.holdings) for x in v] for v in (before, r.rebalances))
                    fails.append(("P3", f"cut at {S[t]}: full {a} vs cut {b}"))
                stage = f"rewritten after {t}"
                other = rewritten(m, t, spec["seed"])
                stats["P7"] += 1
                try:  # walk problems of the new prices apart, no trade up to t may move
                    r = simulator.simulate(other, FREE)
                except PitAbort:
                    continue
                before = [x for x in result.rebalances if x.day <= S[t]]
                if not same_books(before, r.rebalances[:len(before)]):
                    fails.append(("P7", f"rewritten after {S[t]}: an earlier trade changes"))
            stage = "basket"
            try:
                simulator.simulate(m, BASKET)
            except PitAbort as x:  # two gates need money, so only phase 2 can meet them
                if [p for p in x.problems if not money(p)]:
                    fails.append(("P2", f"walk passed, basket aborts: {sorted(keys(x.problems))}"))
            stage = "last close"
            for config in (FREE, BASKET):
                if not simulator.walk(simulator.Data(m), config, sensitivity=True).problems:
                    stats["P9"] += 1
                    try:
                        simulator.simulate(m, config, last_close_exit=True)
                    except PitAbort as x:
                        if [p for p in x.problems if not money(p)]:
                            fails.append(("P9", f"walk passed, last close aborts: {sorted(keys(x.problems))}"))
            stage = "parts"
            want = {}
            for e in spec["events"]:
                if e.get("parts") and e["n"] in {x["security"] for x in result.parts}:
                    # nothing counts before the first close of an acquirer that lists later (A11, 8)
                    at = swapped_on(spec, e)
                    f = spec["late"][e["acq"]] if e.get("listing", 0) > at else 0
                    want[e["n"]] = [by_day((S[max(e["i"] + d, f if f <= LAST else 0)], g)
                                           for d, g in settled(p, at - e["i"]).items())
                                    for p in e["parts"]]
            got = {}
            for x in result.parts:
                per_day = {}
                for d, _, amount in x["counted"]:
                    per_day[d] = per_day.get(d, 0.0) + amount
                got.setdefault(x["security"], []).append(per_day)
            for n, parts in got.items():
                stats["parts"] += len(parts)
                unit = [a / w for p, q in zip(parts, want[n]) for a, w in zip(p.values(), (q.get(d, 0) or -1 for d in p))]
                if [set(p) for p in parts] != [set(q) for q in want[n]] or not all(close(u, unit[0]) for u in unit):
                    fails.append(("P6", f"{n}: counted {parts}, wanted {want[n]}"))
            stats["waited"] += len(result.waited)
            stats["past"] += sum(bool(c.legal) for x in m.cessations.values() for c in x)
            if spec.get("cases"):
                stage, stats["P8"] = "open cases", stats["P8"] + 1
                cases = {}
                for n, at in spec["cases"]:
                    if n in m.rows:
                        cases.setdefault(n, []).append(OpenCase("e", "m", None if at is None else S[at], "s"))
                got = {p.symbol for p in walk(replace(m, open_cases=cases)) if p.reason is Reason.OPEN_CASE}
                for n, must in case_oracle(spec, m, result).items():
                    stats["P8 names"] += 1
                    if must != (n in got):
                        fails.append(("P8", f"open case on {n}: {'no ' if must else ''}abort"))
            # an acquirer that lists after the data ends leaves shares worth 0 at the mark, as the rules say
            never_lists = any(first > LAST for first in spec.get("late", {}).values())
            # build() prices the main consideration for a swap on e["i"]; on another session a part can be worth more
            moved = any(settled(p, swapped_on(spec, e) - e["i"]) != settled(p) for e in spec["events"] for p in e.get("parts", ()))
            if moved:
                pass
            elif spec["conserve"] and (never_lists or any(e.get("parts") for e in spec["events"])):
                stats["P4"] += 1  # a part is worth 0 until it is counted, then exactly what is missing
                worth = [r.equity / FREE.budget for r in result.rebalances] + [result.terminal_equity / FREE.budget]
                if (abs(worth[-1] - 1) > 1e-9 and not never_lists) or max(worth) > 1 + 1e-9:
                    fails.append(("P4", f"equity over the start {[round(x, 6) for x in worth]}"))
            elif spec["conserve"]:
                stats["P4"] += 1
                if any(abs(x) > 1e-9 for x in result.returns):
                    fails.append(("P4", f"returns {[round(x, 6) for x in result.returns]}"))
    except Exception as x:                                   # PitAbort outside the handled places included
        fails.append(("EXC", f"{stage}: {type(x).__name__}: {x}"))
    return fails


# ---------------------------------------------------------------- shrink and report

def _smaller(spec):
    """Candidate specs one step simpler."""
    def with_(**kw):
        return {**spec, **kw}

    evs, stops = spec["events"], spec["stops"]
    for j in range(len(evs)):
        yield with_(events=evs[:j] + evs[j + 1:])
    for j in range(len(stops)):
        yield with_(stops=stops[:j] + stops[j + 1:])
    used = {x for e in evs for x in (e["n"], e.get("acq"))} | {s[0] for s in stops}
    for n in spec["names"]:
        if n not in used:
            yield with_(names=[x for x in spec["names"] if x != n])
    if any(spec["noise"].values()):
        yield with_(noise={})
    for n in spec["names"]:
        if spec["base"][n] != 100.0:
            yield with_(base={**spec["base"], n: 100.0})
    simple = dict(wk=0, wkc=0, dup=0, mult=1.0, asof="eff", lag=0, dca=0, dsh=0, cf=0.0, terms=None, conf=False, doc=True, docd=False)
    for j, e in enumerate(evs):
        for key, value in simple.items():
            if key in e and e[key] != value:
                yield with_(events=evs[:j] + [{**e, key: value}] + evs[j + 1:])
        for key in ("legal", "parts"):
            if key in e:
                yield with_(events=evs[:j] + [{k: v for k, v in e.items() if k != key}] + evs[j + 1:])
        for q in range(len(e.get("parts", ()))) if len(e.get("parts", ())) > 1 else ():
            yield with_(events=evs[:j] + [{**e, "parts": e["parts"][:q] + e["parts"][q + 1:]}] + evs[j + 1:])
        if e.get("dsh", 0) > 1:
            yield with_(events=evs[:j] + [{**e, "dsh": e["dsh"] // 2}] + evs[j + 1:])


def shrink(spec, prop):
    spec = copy.deepcopy(spec)
    passed = not walk(build(spec))                           # keep it: a different failure otherwise
    changed = True
    while changed:
        changed = False
        for cand in _smaller(spec):
            if cand["conserve"] and value_unsafe(cand):
                continue
            if prop in {p for p, _ in check(cand)} and passed == (not walk(build(cand))):
                spec, changed = cand, True
                break
    return spec


def script(spec):
    """The shrunk market as runnable Python."""
    dates = {"E1": E1, "E2": E2, "E3": E3, "MARK": MARK}
    lines = ["from tests.pit.test_fuzz import build, check, walk, FREE, S, simulator",
             f"# session indexes: {dates}; S[i] is session i",
             f"spec = {spec!r}",
             "m = build(spec)", "print(check(spec))", "print(m.cessations, m.actions, m.scheme_dates, sep='\\n')",
             "print(walk(m) or simulator.simulate(m, FREE).returns)"]
    return "\n".join(lines)


def run(seeds, make=generate10):
    stats, fails = Counter(), []
    for seed in seeds:
        stats["run"] += 1
        spec = make(seed)
        for prop, detail in check(spec, stats):
            fails.append((seed, prop, detail))
    return stats, fails


@pytest.mark.parametrize("make", [generate, generate10, generate12])
def test_fuzz(make):
    stats, fails = run(range(200), make)
    assert stats["passed_2plus"] >= 40, stats
    if fails:
        seed, prop, _ = fails[0]
        small = shrink(make(seed), prop)
        raise AssertionError(f"{len(fails)} failures {[(s, p) for s, p, _ in fails]}\n"
                             f"seed {seed} {prop}: {[d for p, d in check(small) if p == prop]}\n{script(small)}")


def main(argv):
    if argv[0] == "shrink":
        spec = (generate12 if len(argv) > 2 else generate10)(int(argv[1]))
        for prop in sorted({p for p, _ in check(spec)}):
            small = shrink(spec, prop)
            print(f"# {prop}: {[d for p, d in check(small) if p == prop]}\n{script(small)}\n")
        return
    make = {"old": generate, "12": generate12}.get(argv[0], generate10)
    start, count = map(int, argv[-2:])
    stats, fails = run(range(start, start + count), make)
    print(f"markets run {stats['run']}; passed phase 1 {stats['passed']}; "
          f"of those with 2+ ledger events {stats['passed_2plus']}")
    print(f"checked: P1/P5 {stats['run']}, P2 {stats['passed']}, P3 {stats['P3']} cuts, P4 {stats['P4']}, "
          f"P7 {stats['P7']} rewrites, P8 {stats['P8']} ({stats['P8 names']} names), P9 {stats['P9']} last-close runs")
    print(f"in passed markets: swaps past the legal date {stats['past']}, waiting claims {stats['waited']}, "
          f"parts {stats['parts']}")
    print("phase 1 reasons:", {k[7:]: v for k, v in stats.most_common() if k.startswith("reason:")})
    print(f"failures {len(fails)}: {dict(Counter(p for _, p, _ in fails))}")
    for prop in sorted({p for _, p, _ in fails}):
        print(f"  {prop} seeds: {[s for s, p, _ in fails if p == prop]}")
    for seed, prop, detail in fails[:20]:
        print(f"seed {seed} {prop}: {detail[:600]}")


if __name__ == "__main__":
    main(sys.argv[1:])
