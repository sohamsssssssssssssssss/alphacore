"""Amendment 6: nothing before a resumed cash reduction's effective date feeds signal, filters or ADV."""
from dataclasses import replace

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import Reason
from experiments.pit.views import impact_adv

from .helpers import stops
from .test_amendment_4 import cash_reduction
from .test_holding_rules import E0, E1, FREE, S, aborts, build, note, run

X = E1 - 14  # effective between two executions; trades again 8 sessions later, before the next one


def resumed(x=X, gap=8):
    return lambda i: 100 if i <= x else None if i < x + gap else 112.5  # 0.8 new shares at 112.5 + 10 cash


def market(price=None, x=X):
    record = replace(cash_reduction(), effective=S[x], ratio=0.8, cash_date=S[x + 5], share_date=S[x + 6])
    return build(price or resumed(x), cessations=[note(x + 1), record])


def adv(m, i, held=True):
    """Data.adv for AAA executing at session i."""
    return simulator.Data(m).adv("AAA", S[i - 1], S[i], held)


@pytest.mark.parametrize("sensitivity", [False, True])
def test_selling_the_resumed_shares_has_no_window_and_aborts(sensitivity):
    aborts(Reason.NO_ADV, market(), last_close_exit=sensitivity)


def test_the_earlier_window_rule_stops_at_the_effective_date():
    stops(Reason.NO_ADV, adv, market(), E1)


def test_a_full_window_after_resumption_is_used_alone():
    m = market(x=E0)
    for i in range(E0 + 8, len(S[:len(m.sessions)])):
        day = m.sessions[i]
        m.rows["AAA"][day] = replace(m.rows["AAA"][day], qty=500)
    assert adv(m, E0 + 8 + 63) == pytest.approx(500)


def test_nothing_is_cut_before_the_name_has_traded_again():
    assert adv(market(), X) == pytest.approx(1_000_000)  # later silence is not known on the effective date
    assert adv(market(), X + 1) == pytest.approx(1_000_000)


def test_a_name_that_keeps_trading_keeps_its_history():
    assert 800_000 < adv(market(lambda i: 100), E1) < 1_000_000  # old volume, in new shares, still counts


@pytest.mark.parametrize("x,eligible", [(40, True), (100, False)])
def test_eligibility_needs_a_full_window_after_the_effective_date(x, eligible):
    m = market(x=x)
    rank = m.sessions[E0 - 1]  # the window starts at session E0 - 253
    assert (E0 - 253 > x) is eligible
    assert ("AAA" in simulator.Data(m).eligible(rank)[0]) is eligible



def test_a_reduction_and_resumption_inside_the_skip_month_still_make_the_name_ineligible():
    m = market(x=E0 - 15)  # resumes 7 sessions before the rank; the signal's own window is all pre-effective
    rank = m.sessions[E0 - 1]
    assert "AAA" not in simulator.Data(m).eligible(rank)[0]
