"""The simulator against an independently written one, on seeded random markets."""
from collections import Counter

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.inputs import Config

from . import reference_simulator as reference
from .random_market import S, make

SEEDS = range(260)
FEATURES = ("split", "bonus", "dividend", "two_dividends", "dividend_bonus", "rights", "demerger",
            "delayed_demerger", "gap", "gap_quiet", "reduction_zero", "reduction_ratio", "cancelled", "cash", "swap",
            "list_removal", "missing_open", "late_source", "open_then_gap", "two_missing_opens", "swap_day",
            "swap_and_cash", "substitute_close", "paid_after_end", "cash_reduction")
BASKET, BENCHMARK = Config(min_eligible=5, top_divisor=3), Config(min_eligible=5, top_divisor=1)
RUNS = [("basket", BASKET, False), ("benchmark", BENCHMARK, False),
        ("sensitivity basket", BASKET, True), ("sensitivity benchmark", BENCHMARK, True)]
ABORTS = (PitAbort, reference.ReferenceAbort)  # ReferenceUnsure is never agreement: it fails the test
REFERENCE_REASON = {"a share event on the effective date": Reason.SAME_DAY_ORDER, "99.5%": Reason.LOCKED_ABOVE_TARGET, "undecided at an execution": Reason.EFFECTIVE_ON_EXECUTION, "invested fraction": Reason.INVESTED_GATE,
                    "without documented": Reason.CARRY_UNDOCUMENTED, "without a source": Reason.CARRY_UNDOCUMENTED,
                    "eligible at": Reason.TOO_FEW_ELIGIBLE, "a cash and a cancellation": Reason.CONFLICTING_EVIDENCE}


def differences(a, b):
    """Every field that disagrees by more than 1e-9 relative to the portfolio."""
    out = []
    if [(r.rank_date, r.day) for r in a.rebalances] != [(r.rank_date, r.day) for r in b.rebalances]:
        return ["rebalance dates"]
    for x, y in zip(a.rebalances, b.rebalances):
        scale = x.equity
        for field in ("cash", "costs", "equity", "claims"):
            if abs(getattr(x, field) - getattr(y, field)) > 1e-9 * scale:
                out.append((x.day, field, getattr(x, field), getattr(y, field)))
        for s in set(x.trades) | set(y.trades):
            if abs(x.trades.get(s, 0) - y.trades.get(s, 0)) > 1e-9 * scale:
                out.append((x.day, "trade", s, x.trades.get(s), y.trades.get(s)))
        for s in set(x.holdings) | set(y.holdings):
            p, q = x.holdings.get(s, 0), y.holdings.get(s, 0)
            if abs(p - q) > 1e-9 * max(abs(p), abs(q)):
                out.append((x.day, "holding", s, p, q))
    if abs(a.terminal_equity - b.terminal_equity) > 1e-9 * a.terminal_equity:
        out.append(("terminal", a.terminal_equity, b.terminal_equity))
    out += [("return", i, p, q) for i, (p, q) in enumerate(zip(a.returns, b.returns)) if abs(p - q) > 1e-9]
    return out


def exercised(result, tags):
    """Features that happened to a security while the portfolio held it."""
    hits = set()
    for feature, security, i in tags:
        before = [r for r in result.rebalances if r.day < S[i]]
        if feature == "list_removal":
            if before and security in before[-1].holdings:
                hits.add(feature)
        elif before and security in before[-1].holdings:
            hits.add(feature)
    return hits


def attempt(run):
    try:
        return run()
    except ABORTS as exc:  # anything else is a bug and fails the test
        return exc


def reasons(mine, theirs):
    """(builder's reasons, reference's reasons) over the aborted runs of one mode."""
    built = {p.reason for x in mine if isinstance(x, PitAbort) for p in x.problems}
    said = {next((r for key, r in REFERENCE_REASON.items() if key in str(x)), str(x))
            for x in theirs if isinstance(x, ABORTS)}
    return built, said


def compare(seed, variant=None):
    """
    (differences, features exercised, {mode: reasons if it aborted}). The reference steps basket and benchmark
    together, so a mode (primary or sensitivity) stops on its side if either portfolio stops.
    """
    market, tags = make(seed, variant)
    data = simulator.Data(market)
    # the generator builds only markets the data layer accepts; a problem here would be hidden from the comparison
    assert not [p for s in market.rows for p in simulator.security_events(market, s).problems], seed
    out, hits, stopped = [], set(), {}
    for mode in (RUNS[:2], RUNS[2:]):
        mine = [attempt(lambda: simulator.simulate(market, config, close, data=data)) for _, config, close in mode]
        theirs = [attempt(lambda: reference.simulate(market, config, close)) if config.top_divisor != 1 else
                  attempt(lambda: reference.simulate_benchmark(market, BASKET, close))
                  for _, config, close in mode]
        built, said = reasons(mine, theirs)
        if built or said:
            # the builder lists A8 over the whole run before any book gate; the reference, in order, may meet the gate first
            later = built == {Reason.EFFECTIVE_ON_EXECUTION} and said <= {Reason.LOCKED_ABOVE_TARGET, Reason.INVESTED_GATE}
            if not (built and said and (said <= built or later)):
                out.append((mode[0][0], "aborts differ", sorted(map(str, built)), sorted(map(str, said))))
            stopped[mode[0][0]] = built
            continue
        for (name, _, _), m, r in zip(mode, mine, theirs):
            hits |= exercised(m, tags)
            out += [(name, *d) if isinstance(d, tuple) else (name, d) for d in differences(m, r)]
    return out, hits, stopped


def sweep(seeds, variant=None):
    failures, counts, stops = {}, Counter(), Counter()
    for seed in seeds:
        try:
            found, hits, stopped = compare(seed, variant)
        except reference.ReferenceUnsure as why:
            failures[seed] = [("reference unsure", str(why))]
            continue
        counts.update(hits)
        stops.update((mode, r.value) for mode, rs in stopped.items() for r in rs)
        stops.update(mode for mode in stopped)
        if found:
            failures[seed] = found[:4]
    print(f"\n{variant or 'settled'}: markets {len(seeds)}; stopped {dict(stops)}; held-name counts {dict(counts)}")
    assert not failures, f"{len(failures)} markets differ: {dict(list(failures.items())[:5])}"
    return counts, stops


def test_random_markets_agree():
    counts, stops = sweep(SEEDS)
    assert len(SEEDS) - stops["basket"] >= 200 and len(SEEDS) - stops["sensitivity basket"] >= 200, stops
    assert all(counts[f] for f in FEATURES), {f: counts[f] for f in FEATURES}


@pytest.mark.parametrize("variant,mode,reason", [
    ("no_source", "basket", Reason.CARRY_UNDOCUMENTED),             # A4 §3: the sensitivity still completes
    ("all_no_open", "basket", Reason.LOCKED_ABOVE_TARGET),          # A4 §2
    ("few_targets", "basket", Reason.INVESTED_GATE),                # A4 §11
    ("paid_and_cancelled", "basket", Reason.CONFLICTING_EVIDENCE),  # A13 point 2: the sensitivity still completes
])
def test_variant_markets_agree(variant, mode, reason):
    counts, stops = sweep(range(60), variant)
    assert stops[mode, reason.value] >= 5, stops
    if variant == "no_source":
        assert stops["sensitivity basket"] == stops["sensitivity basket", "EFFECTIVE_ON_EXECUTION"], stops  # A8 only
    if variant == "paid_and_cancelled":
        assert not stops["sensitivity basket", reason.value] and stops["basket", reason.value] >= 20, stops
    if variant == "all_no_open":
        assert 60 - stops["basket"] >= 3, stops  # carried below 99.5% completes numerically
