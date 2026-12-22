"""security_events + holding_after against holder wealth computed from company value and share counts."""
from datetime import date

import pytest

from experiments.pit import simulator
from experiments.pit.actions import Action, Kind
from experiments.pit.bhavcopy import Row
from experiments.pit.inputs import Cessation, Market
from experiments.pit.views import holding_after

from . import brute_wealth, brute_wealth_gaps


def wrong(seq):
    """None, or the first disagreement of one history."""
    s, day = "C", date.fromisoformat
    rows = {day(b["date"]): Row(s, "EQ", b["open"], b["close"], b["prevclose"], 1000.0, "I") for b in seq["bars"]}
    actions = [Action(s, Kind(a["kind"]), day(a["ex_date"]), "c",
                      **{k: v for k, v in a.items() if k not in ("kind", "ex_date")}) for a in seq["actions"]]
    ledger = [Cessation(s, "reduction", "c", effective=day(c["effective"]), ratio=c["ratio"])
              for c in seq.get("ledger_reductions", [])]
    sessions = [day(x) for x in seq["sessions"]]
    got = simulator.security_events(Market(sessions, {s: rows}, {s: actions}, {}, sessions[-1], {s: ledger}), s)
    if got.problems:
        return got.problems[0]
    for d, row in rows.items():
        have = holding_after(seq["initial_shares"], got.events, sessions[0], d) * row.close
        if have != pytest.approx(seq["expected"][d.isoformat()], rel=1e-9):
            return d, have, seq["expected"][d.isoformat()]
    return None


@pytest.mark.parametrize("source", [brute_wealth, brute_wealth_gaps], ids=["spaced", "shared gaps"])
def test_holder_wealth_matches_company_value_arithmetic(source):
    histories = source.generate()[0]
    assert len(histories) >= 200
    found = {seq["id"]: why for seq in histories if (why := wrong(seq))}
    assert not found, dict(list(found.items())[:5])
