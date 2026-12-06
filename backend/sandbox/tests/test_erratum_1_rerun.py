from __future__ import annotations

import math

import pytest

import erratum_1_rerun as er
import momentum_runner as mr
from test_momentum_runner import _panel


def test_instrumentation_changes_no_number_and_impact_adds_up(monkeypatch):
    monkeypatch.setattr(mr, "GATE_MIN_ELIGIBLE", 5)
    closes, opens, volumes = _panel(n_days=700)
    plain = mr.run(closes, opens, volumes)
    with er.instrumented():
        inst = mr.run(closes, opens, volumes)
    for side in ("basket", "benchmark"):
        assert 0 < inst[side].pop("total_impact_costs") < inst[side]["total_costs"]
    assert inst == plain
    assert mr.run is er._ORIG_RUN  # patches are undone


def test_november_restatement_uses_notional_over_inr_adv():
    k, adv, each = 0.0015, 1e7, 1000.0
    held = {"A": 2.0, "B": 5.0}   # prices 500 and 200
    spread = 30 / 2e4 * each
    recorded = sum(k * math.sqrt(q / adv) * (each / q) * q + spread for q in held.values())
    state = {"months": [{"month": "2026-11", "basket": {"costs": recorded}, "benchmark": {"costs": recorded}}],
             "accounts": {s: {"holdings": held, "cash": 50.0, "equity": 50.0 + 2 * each, "carried": []} for s in ("basket", "benchmark")},
             "inputs": {s: {n: {"adv": adv, "adv_date": "2026-11-30"} for n in held} for s in ("basket", "benchmark")}}
    got = er.restate_november(state)["basket"]
    assert got["recorded"] == pytest.approx(recorded)
    assert got["restated_corrected_units"] == pytest.approx(2 * (k * math.sqrt(each / adv) * each + spread))
    assert got["restated_corrected_units"] > got["recorded"]
    state["months"][0]["basket"]["costs"] = recorded * 1.1   # cannot reproduce the recorded number: refuse
    with pytest.raises(ValueError, match="could not reproduce"):
        er.restate_november(state)
