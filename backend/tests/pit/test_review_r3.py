"""Review R3 (arithmetic). Expected values are computed here from the rule text, not with the code's helpers."""
import math
import random
from functools import partial
from dataclasses import replace

import numpy as np
import pytest

from experiments.pit import actions as ac
from experiments.pit import report, simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.bhavcopy import Row
from experiments.pit.inputs import Cessation, Config, Market

from .market_helpers import S, market, month_ends

# undated terms with later share events need a confirmation (A9 §9); these are on the effective-date basis
Cessation = partial(Cessation, basis_confirmed="synthetic terms")

ENDS = month_ends(S)
CFG = Config(min_eligible=4, top_divisor=1)
HALF, K, STT = 0.0015, 0.0015, 0.001
E0, E1 = (S.index(ENDS[i]) + 1 for i in (13, 14))
MARK = S.index(ENDS[15]) + 1
NAMES = ["AAA", "BBB", "CCC", "DDD", "EEE"]


def flat(dark_after=None):
    return lambda i: None if dark_after is not None and i > dark_after else 100.0


def build(dark, cessations, actions=None, outside=()):
    """Flat prices of 100; dark = {name: last traded session index}. `outside` names are never list members."""
    m = market({n: flat(dark.get(n)) for n in NAMES + list(outside)}, [13, 14])
    assert m.terminal == S[MARK]
    return replace(m, members={d: frozenset(NAMES) for d in m.members}, cessations=cessations,
                   actions=actions or {})


def terminal_by_hand(got, market_, value_per_share):
    """cash + holdings; names in value_per_share are worth that per share held after the last rebalance."""
    last = got.rebalances[-1]
    return last.cash + sum(q * value_per_share.get(s, 100.0) for s, q in last.holdings.items())


# ---------- DEFECT 1: terminal consideration ignores share events after the mark ----------

@pytest.mark.parametrize("kind", ["cash", "swap"])
def test_terminal_consideration_uses_the_shares_held_on_its_effective_date(kind):
    """A2 s3 Holdings: "As-traded holdings are multiplied by 1/f on the ex-date" and A2 s1 terminal rule 1:
    "Documented consideration, if the case is resolved by 31 March 2023". A 1:1 bonus after the mark but before
    the effective date doubles the shares the consideration is paid on. (The first-valid-close branch of the
    same function does apply it.)"""
    terms = dict(cash=dict(cash_per_share=50.0, cash_date=S[MARK + 30]),
                 swap=dict(ratio=0.5, acquirer="ZZZ", share_date=S[MARK + 30]))[kind]
    terms["basis_confirmed"] = "terms per share after the bonus"  # A9 §9
    m = build({"AAA": MARK - 4},
              {"AAA": [Cessation("AAA", kind, "src", effective=S[MARK + 10], **terms)]},
              {"AAA": [Action("AAA", Kind.BONUS, S[MARK + 3], "src", a=1, b=1)]}, outside=("ZZZ",))
    got = simulator.simulate(m, CFG)
    assert got.terminal_equity == pytest.approx(terminal_by_hand(got, m, {"AAA": 2 * 50.0}), rel=1e-12)


# ---------- DEFECT 2: consideration of shares delivered at this same open is skipped ----------

@pytest.mark.parametrize("old, new", [("AAA", "YYY"), ("EEE", "AAA")])
def test_shares_delivered_at_an_open_take_their_own_consideration_at_that_open(old, new):
    """A2 s1: "A held name with no valid observation at a scheduled execution open is frozen" and its value
    changes to the "documented amount per share from the legal effective date"; cash "usable" from the
    proceeds-availability date. Since Amendment 9 §10, a company's own record in the interval in which shares of a
    claim reach it aborts, whichever name sorts first."""
    m = build({old: E1 - 8, new: E1 - 5},
              {old: [Cessation(old, "swap", "src", effective=S[E1 - 5], ratio=1.0, acquirer=new,
                               share_date=S[E1 - 4])],
               new: [Cessation(new, "cash", "src", effective=S[E1 - 3], cash_per_share=70.0, cash_date=S[E1 - 2])]},
              outside=("YYY",))
    with pytest.raises(PitAbort) as e:
        simulator.simulate(m, replace(CFG, min_eligible=3))
    assert {(p.reason, p.symbol) for p in e.value.problems} == {(Reason.EFFECTIVE_ON_EXECUTION, new)}


# ---------- report: carried prices at the terminal mark ----------

def test_a_name_written_off_before_the_mark_is_not_reported_as_a_carried_price_at_the_mark():
    """A2 s2: "Every carried price reports its source date and age." A cancelled holding (A2 s1: "0 from the
    legal effective date") is not carried at the mark."""
    m = build({"AAA": E1 + 3}, {"AAA": [Cessation("AAA", "cancelled", "src", effective=S[E1 + 5])]})
    data = simulator.Data(m)
    side = report._side(data, simulator.simulate(m, CFG, data=data))
    assert [c for c in side["carried_prices"] if c["date"] == S[MARK].isoformat()] == []


# ---------- independent recomputation of the ordinary path with corporate actions ----------

def random_market(seed):
    """10 complete names, 5 rank dates; split on an execution day, bonus, dividends, rights, missed opens."""
    rng = random.Random(seed)
    names = [f"N{i}" for i in range(10)]
    ranks = [ENDS[i] for i in (13, 14, 15, 16, 17)]
    execs = [S.index(r) + 1 for r in ranks]
    n = S.index(ENDS[18]) + 5
    #         name: (session, kind, terms)
    events = {"N0": [(execs[1], "split", (2, 10))], "N1": [(execs[2], "dividend", 4.0)],
              "N2": [(execs[0] + 7, "bonus", (1, 2))], "N3": [(execs[3] - 3, "rights", (1, 4, 30.0))],
              "N4": [(execs[2] - 40, "split", (1, 2)), (execs[3] + 4, "dividend", 2.5)]}
    missed = {("N5", execs[0]), ("N6", execs[2]), ("N1", execs[3])}
    rows, fg, actions = {}, {}, {}
    for name in names:
        price, qty_scale, series, prev = rng.uniform(150, 400), 1.0, {}, None
        for i in range(n):
            f = g = 1.0
            for on, kind, t in events.get(name, []):
                if on != i:
                    continue
                if kind == "split":
                    f = g = t[0] / t[1]
                    act = Action(name, Kind.SPLIT, S[i], "src", old_shares=t[0], new_shares=t[1])
                elif kind == "bonus":
                    f = g = t[1] / (t[0] + t[1])
                    act = Action(name, Kind.BONUS, S[i], "src", a=t[0], b=t[1])
                elif kind == "dividend":
                    f = 1 - t / prev
                    act = Action(name, Kind.DIVIDEND, S[i], "src", amount=t)
                else:
                    a, b, issue = t
                    f = (b * prev + a * issue) / (a + b) / prev
                    act = Action(name, Kind.RIGHTS, S[i], "src", a=a, b=b, issue_price=issue)
                actions.setdefault(name, []).append(act)
            qty_scale /= g
            price *= f * math.exp(rng.gauss(0.0005, 0.012))
            opn = 0.0 if (name, i) in missed else price * math.exp(rng.gauss(0, 0.004))
            qty = rng.uniform(60_000, 140_000) * qty_scale
            series[S[i]] = Row(name, "EQ", opn, price, price if prev is None else prev * f, qty, f"ISIN-{name}")
            fg[name, i] = (f, g)
            prev = price
        rows[name] = series
    members = {r: frozenset(names) for r in ranks}
    return Market(S[:n], rows, actions, members, S[S.index(ENDS[18]) + 1]), fg, execs, names


def product(fg, name, after, through, which=0):
    return math.prod(fg[name, i][which] for i in range(after + 1, through + 1))


def oracle(m, fg, execs, names, divisor):
    cash, held, prev, equities, books = 10_000_000.0, {}, None, [], []
    bars = {n: [m.rows[n][d] for d in m.sessions] for n in names}
    for day in execs:
        t = day - 1
        score = {n: bars[n][t - 21].close / bars[n][t - 252].close / product(fg, n, t - 252, t - 21) for n in names}
        target = sorted(names, key=lambda n: (-score[n], n))[: len(names) // divisor]
        held = {n: q / product(fg, n, prev, day) for n, q in held.items()}
        opn = {n: bars[n][day].open for n in names if bars[n][day].open > 0}
        carried = {n: q * bars[n][day - 1].close * fg[n, day][0] for n, q in held.items() if n not in opn}
        equity = cash + sum(carried.values()) + sum(q * opn[n] for n, q in held.items() if n in opn)
        adv = {n: sum(bars[n][i].qty / product(fg, n, i, day, 1) for i in range(t - 62, t + 1)) / 63 for n in names}
        buyable = [n for n in target if n in opn]

        def cost(each):
            total = 0.0
            for n in set(buyable) | {h for h in held if h in opn}:
                delta = (each / opn[n] if n in buyable else 0.0) - held.get(n, 0.0)
                q = abs(delta)
                total += q * opn[n] * (HALF + K * math.sqrt(q / adv[n]) + (STT if delta < 0 else 0.0))
            return total

        lo, hi = 0.0, equity
        for _ in range(200):
            mid = (lo + hi) / 2
            over = mid * len(buyable) + sum(carried.values()) + cost(mid) + 0.005 * equity > equity
            lo, hi = (lo, mid) if over else (mid, hi)
        costs = cost(lo)
        held = {**{n: q for n, q in held.items() if n not in opn}, **{n: lo / opn[n] for n in buyable}}
        cash = equity - costs - sum(carried.values()) - lo * len(buyable)
        equities.append(equity - costs)
        books.append((dict(held), costs))
        prev = day
    mark = m.sessions.index(m.terminal)
    equities.append(cash + sum(q / product(fg, n, prev, mark) * bars[n][mark].open for n, q in held.items()))
    return [b / a - 1 for a, b in zip(equities, equities[1:])], books


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("divisor", [1, 5])
def test_independent_recomputation_matches(seed, divisor):
    m, fg, execs, names = random_market(seed)
    got = simulator.simulate(m, Config(min_eligible=10, top_divisor=divisor))
    returns, books = oracle(m, fg, execs, names, divisor)
    for rebalance, (held, costs) in zip(got.rebalances, books):
        assert rebalance.holdings == pytest.approx(held, rel=1e-9)
        assert rebalance.costs == pytest.approx(costs, rel=1e-9)
    assert got.returns == pytest.approx(returns, abs=1e-12)


def test_statistics_match_an_independent_bootstrap():
    rng = np.random.default_rng(7)
    basket, bench = rng.normal(0.012, 0.05, 107), rng.normal(0.008, 0.045, 107)
    active = list(basket - bench)

    def ir(x):
        mean = sum(x) / len(x)
        return mean / math.sqrt(sum((v - mean) ** 2 for v in x) / len(x)) * math.sqrt(12)

    draw, values, lengths = np.random.default_rng(2026), [], []
    for _ in range(2000):
        sample, start = [], int(draw.integers(0, 107))
        while len(sample) < 107:
            length = int(draw.geometric(1 / 3))
            lengths.append(length)
            sample += [active[(start + j) % 107] for j in range(min(length, 107 - len(sample)))]
            start = int(draw.integers(0, 107))
        values.append(ir(sample))
    values.sort()

    def quantile(q):
        at = q * (len(values) - 1)
        low = int(at)
        return values[low] + (at - low) * (values[low + 1] - values[low])

    got = report.statistics(basket, bench)
    assert sum(lengths) / len(lengths) == pytest.approx(3, rel=0.02)
    assert (got["n"], got["ir"]) == (107, pytest.approx(ir(active), rel=1e-12))
    assert got["ci_lower"] == pytest.approx(quantile(0.025), rel=1e-10)
    assert got["ci_upper"] == pytest.approx(quantile(0.975), rel=1e-10)
    lag1 = sum((a - np.mean(active)) * (b - np.mean(active)) for a, b in zip(active[1:], active))
    assert report.autocorrelation(active)[0] == pytest.approx(lag1 / sum((a - np.mean(active)) ** 2 for a in active))
    assert report.verdict({"ci_lower": 0.0})[0] == "No evidence of an edge"
    assert report.verdict({"ci_lower": 1e-12})[0].startswith("Candidate")


# ---------- Amendment 6, answer 8 ----------

def test_new_shares_of_a_cash_reduction_that_never_trade_are_worth_nothing_whenever_delivered():
    got = {}
    for label, delivery in (("before_mark", E1 - 2), ("after_mark", MARK + 30)):
        m = build({"AAA": E1 - 5}, {"AAA": [Cessation("AAA", "reduction", "src", effective=S[E1 - 5], ratio=0.5,
                                                      cash_per_share=10.0, cash_date=S[E1 - 3],
                                                      share_date=S[delivery]),
                                            Cessation("AAA", "suspension", "src", effective=S[E1 - 4])]})
        run = simulator.simulate(m, CFG)
        got[label] = run.terminal_equity
    assert got["after_mark"] == pytest.approx(got["before_mark"])


# ---------- terminal rules, sensitivity, claims, ADV fallback, same-day factors: by hand ----------

def priced(path, actions=None, cessations=None, qty=None):
    """NAMES plus ZZZ (never a member), flat 100 unless path[name](i) says otherwise."""
    fns = {n: path.get(n, flat()) for n in NAMES + ["ZZZ"]}
    m = market(fns, [13, 14])
    for n, fn in (qty or {}).items():
        m.rows[n] = {d: replace(r, qty=fn(S.index(d))) for d, r in m.rows[n].items()}
    return replace(m, members={d: frozenset(NAMES) for d in m.members}, actions=actions or {},
                   cessations=cessations or {})


def test_terminal_rule_2_first_close_after_the_mark_on_the_adjusted_shares():
    """A2 s1 rule 2: "the first valid close, if trading resumed by 31 March 2023"; s3 Holdings."""
    m = priced({"AAA": lambda i: 100.0 if i <= MARK - 4 else (40.0 if i >= MARK + 10 else None)},
               {"AAA": [Action("AAA", Kind.BONUS, S[MARK + 3], "src", a=1, b=1)]})
    m.rows["AAA"] = {d: replace(r, prevclose=50.0) if d == S[MARK + 10] else r for d, r in m.rows["AAA"].items()}
    got = simulator.simulate(m, CFG)
    assert got.terminal_equity == pytest.approx(terminal_by_hand(got, m, {"AAA": 2 * 40.0}), rel=1e-12)


def test_terminal_rule_3_nothing_documented_and_no_resumption_is_zero():
    m = priced({"AAA": flat(MARK - 4)})
    got = simulator.simulate(m, CFG)
    assert got.terminal_equity == pytest.approx(terminal_by_hand(got, m, {"AAA": 0.0}), rel=1e-12)


def test_sensitivity_sells_at_an_execution_with_costs_and_marks_at_the_mark_without():
    """A2 s1 Sensitivity and A4 s1."""
    got = simulator.simulate(priced({"AAA": flat(E1 - 5), "BBB": flat(MARK - 4)}), CFG, last_close_exit=True)
    first, second = got.rebalances
    q = first.holdings["AAA"]
    assert "AAA" not in second.holdings and second.trades["AAA"] == pytest.approx(-100 * q)
    sale = 100 * q * (HALF + STT + K * math.sqrt(q / 1_000_000))
    others = sum(abs(v) / 100 * 100 * (HALF + (STT if v < 0 else 0) + K * math.sqrt(abs(v) / 100 / 1_000_000))
                 for n, v in second.trades.items() if n != "AAA")
    assert second.costs == pytest.approx(sale + others, rel=1e-9)
    assert got.terminal_equity == pytest.approx(second.cash + sum(100.0 * q for q in second.holdings.values()),
                                                rel=1e-12)


def test_swap_plus_cash_claim_is_fixed_until_delivery_and_follows_an_acquirer_split():
    """A2 s1 swap and cash rows, A4 s8c and s9."""
    share = E1 + 8
    zzz = lambda i: 200.0 if i <= E1 - 5 else (260.0 if i < E1 + 3 else 130.0)  # 1:2 split on E1+3
    m = priced({"AAA": flat(E1 - 6), "ZZZ": zzz},
               {"ZZZ": [Action("ZZZ", Kind.SPLIT, S[E1 + 3], "src", old_shares=1, new_shares=2)]},
               {"AAA": [Cessation("AAA", "swap", "src", effective=S[E1 - 5], ratio=0.5, acquirer="ZZZ",
                                  cash_per_share=7.0, cash_date=S[share], share_date=S[share])]})
    m.rows["ZZZ"] = {d: replace(r, prevclose=130.0) if d == S[E1 + 3] else r for d, r in m.rows["ZZZ"].items()}
    got = simulator.simulate(m, CFG)
    first, second = got.rebalances
    q = first.holdings["AAA"]
    assert second.claims == pytest.approx(q * (0.5 * 200.0 + 7.0), rel=1e-12)
    others = sum(100.0 * v for s, v in second.holdings.items())
    assert got.terminal_equity == pytest.approx(second.cash + others + 7.0 * q + q * 0.5 * 2 * 130.0, rel=1e-12)


def test_held_name_without_a_complete_window_is_costed_on_the_earlier_window_only():
    """Protocol s4: "A held name lacking a complete ADV window uses its most recent earlier complete window"."""
    gap = E1 - 20
    m = priced({}, qty={"AAA": lambda i: 0.0 if i == gap else (1_000_000.0 if i < gap else 4_000.0)})
    got = simulator.simulate(m, CFG)
    second = got.rebalances[1]
    assert second.adv_fallbacks == (("AAA", S[gap - 1]),)
    assert got.rebalances[0].holdings["AAA"] > 0 and "AAA" not in second.dropped
    trades = {n: abs(v) / 100 for n, v in second.trades.items()}
    expected = sum(100 * q * (HALF + (STT if second.trades[n] < 0 else 0) + K * math.sqrt(q / 1_000_000))
                   for n, q in trades.items())
    assert "AAA" in trades and second.costs == pytest.approx(expected, rel=1e-9)


def test_same_day_factors_by_hand():
    """A5 s11, s16, s17."""
    on = S[300]
    bonus = Action("X", Kind.BONUS, on, "src", a=1, b=1)
    split = Action("X", Kind.SPLIT, on, "src", old_shares=2, new_shares=10)
    dividend = Action("X", Kind.DIVIDEND, on, "src", amount=1.0)
    rights = Action("X", Kind.RIGHTS, on, "src", a=1, b=4, issue_price=50.0)
    assert ac.combine([bonus, split], 1000.0) == pytest.approx((0.1, 0.1))
    after = 100.0 - 1.0
    assert ac.combine([dividend, rights], 100.0)[0] == pytest.approx(0.99 * ((4 * after + 50) / 5 / after))
    small = Action("X", Kind.DIVIDEND, on, "src", amount=0.1)  # both bases within 2%, so no document is needed
    assert ac.combine([small, split], 100.0) == pytest.approx((0.999 * 0.2, 0.2))


def test_recorded_close_without_open_at_the_mark_carries_the_close_before_it():
    m = priced({"AAA": lambda i: 100.0 if i < MARK else 130.0})
    m.rows["AAA"][S[MARK]] = replace(m.rows["AAA"][S[MARK]], open=0.0)
    got = simulator.simulate(m, CFG)
    assert got.terminal_equity == pytest.approx(terminal_by_hand(got, m, {}), rel=1e-12)


def test_phase_one_checks_shares_delivered_between_the_last_execution_and_the_mark():
    """Protocol s6 gate: phase 1 ("check") must see every abort phase 2 can raise from availability alone."""
    m = build({"AAA": E1 + 2, "YYY": E1 + 4},
              {"AAA": [Cessation("AAA", "swap", "src", effective=S[E1 + 3], ratio=1.0, acquirer="YYY",
                                 share_date=S[E1 + 4])],
               "YYY": [Cessation("YYY", "cash", "src", effective=S[E1 + 6])]}, outside=("YYY",))
    problems = simulator.walk(simulator.Data(m), CFG).problems
    assert [(p.reason, p.symbol) for p in problems] == [(Reason.MISSING_TERMS, "YYY"),
                                                      (Reason.EFFECTIVE_ON_EXECUTION, "YYY")]
