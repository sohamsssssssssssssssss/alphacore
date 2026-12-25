"""Amendment 8, widened: at an execution every factor of a held name must be decided."""
from dataclasses import replace

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.actions import Action, Kind
from experiments.pit.inputs import Cessation
from tests.pit import test_fuzz
from tests.pit.market_helpers import S
from tests.pit.test_holding_rules import E1, FREE, absent, build, flat_equity, note, run

HELD = Reason.EFFECTIVE_ON_EXECUTION


def market_with(kind, k, traded=()):
    """AAA's scheme row or cash reduction takes effect k sessions before E1; it is then dark, but for `traded`."""
    x = E1 - k
    dark = set(range(x + 1, x + 10)) - set(traded)
    price = lambda i: None if i in dark else 100
    if kind == "scheme":
        m = build(price, [Action("AAA", Kind.DEMERGER, S[x], "row", if_trading=True)])
        m.scheme_dates["AAA"] = {S[x]}
        return m
    record = Cessation("AAA", "reduction", "order", effective=S[x], ratio=0.8, cash_per_share=20.0,
                       share_date=S[x + 12], cash_date=S[x + 12], basis_confirmed="order p.1")
    return build(price, cessations=[note(x + 1), record])


KINDS = pytest.mark.parametrize("kind", ["scheme", "reduction"])


@KINDS
@pytest.mark.parametrize("k", [1, 4])
def test_a_name_still_undecided_at_an_execution_aborts(kind, k):
    m = market_with(kind, k)
    assert (HELD, "AAA") in {(p.reason, p.symbol) for p in simulator.walk(simulator.Data(m), FREE).problems}
    with pytest.raises(PitAbort) as e:
        run(m)
    assert {(p.reason, p.symbol) for p in e.value.problems} == {(HELD, "AAA")}


@KINDS
@pytest.mark.parametrize("k", [5, 6])
def test_after_five_sessions_without_a_trade_the_factor_is_decided(kind, k):
    m = market_with(kind, k)
    assert not simulator.walk(simulator.Data(m), FREE).problems
    run(m)


@KINDS
def test_a_trade_between_the_date_and_the_execution_decides_it(kind):
    m = market_with(kind, 3, traded=[E1 - 1])
    assert not simulator.walk(simulator.Data(m), FREE).problems
    run(m)


@KINDS
def test_a_name_that_is_not_held_does_not_abort(kind):
    m = market_with(kind, 1)
    m.members.update({r: v - {"AAA"} for r, v in m.members.items()})
    assert not simulator.walk(simulator.Data(m), FREE).problems
    flat_equity(run(m))


def test_fuzz_seed_27760():
    """Shrunk: a scheme row the day before an execution on which the name is dark, trading again two later."""
    spec = {"seed": 27760, "conserve": True, "names": ["N00", "N04", "N05", "N06"], "noise": {},
            "base": {n: 100.0 for n in ("N00", "N04", "N05", "N06")},
            "events": [{"k": "scheme", "n": "N00", "i": 346, "wk": 0, "g": 0.9}], "stops": [("N00", 347, 348, True)]}
    m = test_fuzz.build(spec)
    assert (HELD, "N00") in {(p.reason, p.symbol) for p in test_fuzz.walk(m)}
    with pytest.raises(PitAbort):
        simulator.simulate(m, test_fuzz.FREE)
