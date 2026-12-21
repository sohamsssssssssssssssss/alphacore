from datetime import date

import pytest

from experiments.pit import views as vw
from experiments.pit.views import Event

from .helpers import row, weekdays

S = weekdays(date(2014, 1, 1), 300)


def series(price=100.0, qty=1000.0, days=S):
    return {d: row(open=price, close=price, qty=qty) for d in days}


def test_total_return_applies_factors_to_opens_and_closes_and_keeps_as_traded():
    # split 1:5 on S[2]: 500 before, 100 after; adjusted series is flat.
    rows = {S[0]: row(open=500, close=500), S[1]: row(open=500, close=500), S[2]: row(open=100, close=100)}
    closes, opens = vw.total_return(rows, [Event(S[2], 0.2, 0.2)], S[2])
    assert closes[S[0]] / closes[S[2]] == pytest.approx(1.0) and opens[S[0]] / opens[S[2]] == pytest.approx(1.0)
    assert rows[S[0]].close == 500 and rows[S[0]].open == 500


def test_prior_close_adjusted_for_intervening_events_with_age():
    rows = {S[0]: row(close=500)}
    assert vw.prior_close(rows, [], S, S[1]) == (500, 1)
    assert vw.prior_close(rows, [Event(S[2], 0.2, 0.2)], S, S[4]) == (pytest.approx(100), 4)


def test_inr_adv_is_as_traded_and_needs_all_63_sessions():
    rows = series(100, 1000)
    assert vw.inr_adv(rows, S, S[100]) == 100_000
    del rows[S[60]]
    assert vw.inr_adv(rows, S, S[100]) is None


def test_adv_across_a_split():
    # before S[70]: 1000 shares at 500. From S[70]: 5000 shares at 100. Same money, same post-split shares.
    rows = {d: row(open=500, close=500, qty=1000) if i < 70 else row(open=100, close=100, qty=5000)
            for i, d in enumerate(S)}
    events = [Event(S[70], 0.2, 0.2)]
    assert vw.inr_adv(rows, S, S[100]) == pytest.approx(500_000)
    assert vw.impact_adv(rows, S, events, S[100], S[101]) == (pytest.approx(5000), S[100])


def test_split_between_ranking_and_execution_converts_exactly_once():
    rows = series(500, 1000)
    events = [Event(S[101], 0.2, 0.2)]
    assert vw.impact_adv(rows, S, events, S[100], S[101])[0] == pytest.approx(5000)
    assert vw.impact_adv(rows, S, events, S[99], S[100])[0] == pytest.approx(1000)


def test_holding_only_events_do_not_convert_volume():
    events = [Event(S[101], 0.96, 1.0)]
    assert vw.impact_adv(series(), S, events, S[100], S[101])[0] == 1000


def test_held_name_falls_back_to_earlier_complete_window():
    rows = series()
    del rows[S[100]]
    assert vw.impact_adv(rows, S, [], S[100], S[101]) is None
    assert vw.impact_adv(rows, S, [], S[100], S[101], held=True) == (1000, S[99])


@pytest.mark.parametrize("events,open_after", [
    ([Event(S[101], 0.2, 0.2)], 20.0),   # split
    ([Event(S[101], 0.96, 1.0)], 96.0),  # dividend
    ([Event(S[101], 0.85, 1.0)], 85.0),  # rights
    ([Event(S[101], 0.7, 1.0)], 70.0),   # demerger
])
def test_wealth_between_ranking_and_execution(events, open_after):
    # 10 shares at 100 at ranking; sized at the as-traded open with holdings already multiplied.
    shares = vw.holding_after(10, events, S[100], S[101])
    assert shares * open_after == pytest.approx(1000)


LATER = {"split": Event(S[280], 0.2, 0.2), "bonus": Event(S[280], 2 / 3, 2 / 3), "dividend": Event(S[280], 0.96, 1.0),
         "rights": Event(S[280], 0.85, 1.0), "demerger": Event(S[280], 0.7, 1.0)}


@pytest.mark.parametrize("name", LATER)
def test_future_action_invariance(name):
    rows = {d: row(open=100 + i, close=100 + i, qty=1000 + i) for i, d in enumerate(S)}
    base = [Event(S[30], 0.96, 1.0)]
    rank = 260

    def view(events):
        closes, opens = vw.total_return(rows, events, S[rank])
        return (closes[S[rank - 21]] / closes[S[rank - 252]], opens[S[rank]], vw.inr_adv(rows, S, S[rank]),
                vw.impact_adv(rows, S, events, S[rank], S[rank + 1]), rows[S[rank + 1]].open,
                vw.holding_after(10, events, S[0], S[rank + 1]))

    assert view(base + [LATER[name]]) == view(base)


def test_raw_checks_need_253_closes_and_inr_adv():
    assert vw.passes_raw_checks(series(100, 100_000), S, S[260])          # ADV exactly 10,000,000
    assert not vw.passes_raw_checks(series(100, 99_999), S, S[260])
    gap = series(100, 100_000)
    del gap[S[10]]
    assert not vw.passes_raw_checks(gap, S, S[260])
    assert not vw.passes_raw_checks(series(100, 100_000), S, S[200])      # fewer than 253 sessions
