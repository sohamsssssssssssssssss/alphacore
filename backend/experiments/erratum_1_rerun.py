"""
Erratum 1 corrected re-run of the registered 12-1 momentum backtest (post hoc).

Runs momentum_runner.main unchanged (same snapshot, seed, bootstrap) with the Erratum 1 call-site
fix already in basket_backtest, and only adds bookkeeping: total impact cost per side (so the
registered and corrected numbers can be compared), the Erratum 1 label, and November's forward
costs restated with corrected units. It writes NEW files only and never touches result.json,
RESULT.md or forward/state.json.

Run from the repo root:
  python3.11 backend/experiments/erratum_1_rerun.py --out research/momentum/erratum_1_result.json \
      --md research/momentum/ERRATUM_1_RESULT.md --registered-repro <repro.json>
With no --registered-repro it is a bare instrumented run (used on the pre-fix commit to reproduce
the registered result and total its impact cost).
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_BACKEND))
sys.path.insert(0, str(_BACKEND / "experiments"))

import basket_backtest as bb  # noqa: E402
import momentum_runner as mr  # noqa: E402
from engines.cost_model import CostModel  # noqa: E402

REPO = mr.REPO_ROOT
ERRATUM = "research/MOMENTUM_12_1_ERRATUM_1.md"
LABEL_ABOVE, LABEL_NOT = "candidate (post hoc, corrected costs)", "no evidence of an edge"
PREDICTED_IR, PREDICTED_P = (0.85, 1.00), 0.85

_LEGS: list = []   # total_cost calls of the rebalance step in progress
_STEPS: list = []  # (impact, total cost) per rebalance step, basket steps first, then benchmark
_ORIG_STEP, _ORIG_RUN = bb._rebalance_step, mr.run


class Ledger(CostModel):
    def total_cost(self, price, qty, adv, spread_bps, side):
        _LEGS.append((price, qty, adv, side))
        return super().total_cost(price, qty, adv, spread_bps, side)


def _step(state, basket, adv_now, closes, opens, day, cost_model, spread_bps, **kw):
    _LEGS.clear()
    out = _ORIG_STEP(state, basket, adv_now, closes, opens, day, cost_model, spread_bps, **kw)
    if out is None:
        _STEPS.append((0.0, 0.0))
        return out
    info = out[1]
    legs = _LEGS[len(_LEGS) - info["n_trades"]:] if info["n_trades"] else []  # the last plan() call is the executed one
    impact = sum(cost_model.market_impact(p, q, a) for p, q, a, _ in legs)
    rest = sum(cost_model.spread_cost(spread_bps, p, q) + cost_model.brokerage_per_trade
               + (cost_model.stt_rate * p * q if s == "SELL" else 0.0) for p, q, _, s in legs)
    if abs(impact + rest - info["costs"]) > 1e-9 * max(1.0, info["costs"]):
        raise RuntimeError(f"impact bookkeeping does not add up at {day}: {impact + rest} vs {info['costs']}")
    _STEPS.append((impact, info["costs"]))
    return out


def _run(*args, **kwargs):
    _STEPS.clear()
    res = _ORIG_RUN(*args, **kwargs)
    half = len(_STEPS) // 2
    if len(_STEPS) != 2 * half:
        raise RuntimeError("basket and benchmark ran different numbers of rebalance steps")
    for side, part in (("basket", _STEPS[:half]), ("benchmark", _STEPS[half:])):
        total = sum(c for _, c in part)
        if abs(total - res[side]["total_costs"]) > 1e-9 * max(1.0, total):
            raise RuntimeError(f"{side}: step costs {total} != simulator total_costs {res[side]['total_costs']}")
        res[side]["total_impact_costs"] = sum(i for i, _ in part)
    return res


@contextmanager
def instrumented():
    saved = (mr.CostModel, mr.run, bb._rebalance_step)
    mr.CostModel, mr.run, bb._rebalance_step = Ledger, _run, _step
    try:
        yield
    finally:
        mr.CostModel, mr.run, bb._rebalance_step = saved


def restate_november(state: dict, k_impact: float = CostModel().k_impact, spread_bps: float = mr.SPREAD_BPS) -> dict:
    """Amendment 2 A: the November mark's costs for the SAME recorded trades, with corrected impact units.

    Inception trades are all buys of equal notional, so each leg's notional is (equity - cash) / names and its
    price is notional / stored quantity; ADV (INR) is the stored point-in-time value at the log date.
    """
    row = next(r for r in state["months"] if r["month"] == "2026-11")
    out = {}
    for side in ("basket", "benchmark"):
        acct, held = state["accounts"][side], state["accounts"][side]["holdings"]
        if acct.get("carried"):
            raise ValueError("November restatement assumes no carried names at inception")
        each = (acct["equity"] - acct["cash"]) / len(held)
        old = new = 0.0
        for sym, qty in held.items():
            item = state["inputs"][side][sym]
            if item["adv_date"] != "2026-11-30":
                raise ValueError(f"{sym}: stored ADV is not the log-date value")
            spread = spread_bps / 2e4 * each
            old += k_impact * math.sqrt(qty / item["adv"]) * (each / qty) * qty + spread   # registered units: qty over ADV in INR
            new += k_impact * math.sqrt(each / item["adv"]) * each + spread                # corrected: notional over ADV in INR
        recorded = row[side]["costs"]
        if abs(old - recorded) > 1e-6 * recorded:
            raise ValueError(f"{side}: could not reproduce the recorded November cost ({old} vs {recorded})")
        out[side] = {"recorded": recorded, "recomputed_recorded_units": old, "restated_corrected_units": new,
                     "legs": len(held), "equity_after_mark": acct["equity"]}
    return out


def _git(*args):
    return subprocess.run(["git", *args], cwd=REPO, check=True, capture_output=True, text=True).stdout.strip()


def summarize(out: dict) -> dict:
    keep = ("standalone_ir", "total_costs", "total_impact_costs", "avg_turnover_after_entry", "final_equity")
    return {"ir": out["ir"], "ci_lower": out["ci_lower"], "ci_upper": out["ci_upper"], "outcome": out["outcome"],
            "n_months": out["n_months"], "code_commit": out["code_commit"],
            **{side: {k: out[side][k] for k in keep if k in out[side]} for side in ("basket", "benchmark")}}


def add_erratum_block(out: dict, registered: dict, repro: dict | None, forward_state: dict) -> dict:
    corrected = summarize(out)
    label = LABEL_ABOVE if out["ci_lower"] > 0 else LABEL_NOT
    block = {"erratum": ERRATUM, "erratum_commit": _git("log", "-1", "--format=%H", "--", ERRATUM),
             "change": "impact ADV converted from INR to shares at the trade's own price in basket_backtest._rebalance_step",
             "label": label,
             "label_rule": "interval entirely above 0 keeps 'candidate'; otherwise 'no evidence of an edge' (Erratum 1)",
             "registered": summarize(registered), "corrected": corrected,
             "prediction": {"ir_between": list(PREDICTED_IR), "p_interval_entirely_above_0": PREDICTED_P,
                            "ir_in_range": PREDICTED_IR[0] <= out["ir"] <= PREDICTED_IR[1],
                            "interval_entirely_above_0": out["ci_lower"] > 0},
             "november_forward_costs": restate_november(forward_state)}
    if repro is not None:
        same = all(repro[k] == registered[k] for k in ("ir", "ci_lower", "ci_upper", "n_months")) and \
            all(repro[s]["total_costs"] == registered[s]["total_costs"] for s in ("basket", "benchmark"))
        block["registered_reproduced_exactly_by_instrumented_run_at"] = {"code_commit": repro["code_commit"], "exact": same}
        for side in ("basket", "benchmark"):
            block["registered"][side]["total_impact_costs"] = repro[side]["total_impact_costs"]
    out["erratum_1"] = block
    return out


def render_md(out: dict) -> str:
    b, r, c = out["erratum_1"], out["erratum_1"]["registered"], out["erratum_1"]["corrected"]
    p, nov = b["prediction"], b["november_forward_costs"]
    f = lambda x: f"{x:,.2f}"  # noqa: E731
    lines = [
        "# 12-1 momentum result, erratum 1 (corrected impact units, post hoc)", "",
        f"**{b['label']}**. Active monthly IR: {out['ir']!r}; 95% stationary-bootstrap interval: [{out['ci_lower']!r}, {out['ci_upper']!r}].", "",
        f"Registered result (stays on record, `RESULT.md`): IR {r['ir']!r}, interval [{r['ci_lower']!r}, {r['ci_upper']!r}], {r['outcome']}.",
        f"This run is post hoc: same data snapshot, seed and bootstrap settings as the registered run, run after seeing it, "
        f"with one change ({b['change']}). It cannot upgrade or confirm the registered result. Label rule: {b['label_rule']}.", "",
        f"{out['n_months']} monthly returns. First rebalance: {out['actionable_first']}; last: {out['actionable_last']}. "
        f"Data window: {out['data_window'][0]} through {out['data_window'][1]}; {out['session_count']} sessions. "
        f"Requested names: {out['tickers_requested']}; loaded: {out['symbols_loaded']}.",
        f"Code commit: `{out['code_commit']}`. Erratum commit: `{b['erratum_commit']}`.", "",
        "## Prediction (written before this run) and actual", "",
        "| Item | Erratum 1 prediction | Actual |", "|---|---|---|",
        f"| IR | {p['ir_between'][0]} to {p['ir_between'][1]} | {out['ir']!r} ({'inside' if p['ir_in_range'] else 'outside'} the range) |",
        f"| Interval entirely above 0 | {p['p_interval_entirely_above_0']:.0%} | {'yes' if p['interval_entirely_above_0'] else 'no'} |", "",
        "## Registered vs corrected", "",
        "| Measurement | Registered | Corrected |", "|---|---:|---:|",
        f"| IR | {r['ir']!r} | {c['ir']!r} |", f"| Interval lower | {r['ci_lower']!r} | {c['ci_lower']!r} |",
        f"| Interval upper | {r['ci_upper']!r} | {c['ci_upper']!r} |"]
    for side in ("basket", "benchmark"):
        lines += [f"| {side.title()} total costs (INR) | {f(r[side]['total_costs'])} | {f(c[side]['total_costs'])} |",
                  f"| {side.title()} total impact costs (INR) | {f(r[side].get('total_impact_costs', float('nan')))} | {f(c[side]['total_impact_costs'])} |",
                  f"| {side.title()} average turnover after entry | {r[side]['avg_turnover_after_entry']!r} | {c[side]['avg_turnover_after_entry']!r} |",
                  f"| {side.title()} final equity (INR) | {f(r[side]['final_equity'])} | {f(c[side]['final_equity'])} |"]
    repro = b.get("registered_reproduced_exactly_by_instrumented_run_at")
    if repro:
        lines += ["", f"Registered impact totals come from re-running the pre-fix code (`{repro['code_commit']}`) with the same bookkeeping; "
                      f"it reproduced the registered IR, interval and total costs exactly: {repro['exact']}."]
    lines += ["", "## Portfolio measurements (corrected)", "", "| Measurement | Basket | Benchmark |", "|---|---:|---:|",
              f"| Standalone IR | {out['basket']['standalone_ir']!r} | {out['benchmark']['standalone_ir']!r} |",
              f"| Invested fraction min / max | {out['basket']['invested_min']!r} / {out['basket']['invested_max']!r} | {out['benchmark']['invested_min']!r} / {out['benchmark']['invested_max']!r} |",
              f"| Carried-name occurrences | {out['basket']['carried_names']} | {out['benchmark']['carried_names']} |",
              "", "## Amendment 3 input uses (corrected run)", "", "| Rule/use | Basket count | Benchmark count |", "|---|---:|---:|"]
    for rule, v in out["basket"]["amendment_3"].items():
        lines.append(f"| {rule} | {v['count']} | {out['benchmark']['amendment_3'][rule]['count']} |")
    lines += ["", "Calendar, skipped month-ends, eligibility counts and the per-date table are as in the registered run (same data); "
                  "per-date values and every input use are in `erratum_1_result.json`.", "",
              "## November 2026 forward costs, restated (Amendment 2 A)", "",
              "Same recorded trades, corrected impact units, from the stored state and inputs. `state.json` is not modified.", "",
              "| Account | Recorded (INR) | Restated, corrected units (INR) | Legs |", "|---|---:|---:|---:|"]
    for side in ("basket", "benchmark"):
        lines.append(f"| {side} | {f(nov[side]['recorded'])} | {f(nov[side]['restated_corrected_units'])} | {nov[side]['legs']} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--md", type=Path)
    ap.add_argument("--snapshot", type=Path, default=mr.UNIVERSE_DIR)
    ap.add_argument("--registered-repro", type=Path)
    ap.add_argument("--forward-state", type=Path, default=REPO / "research/momentum/forward/state.json")
    args = ap.parse_args(argv)
    with instrumented():
        rc = mr.main(["--snapshot", str(args.snapshot), "--out", str(args.out)])
    if rc != 0 or args.registered_repro is None:
        return rc
    out = json.loads(args.out.read_text())
    registered = json.loads(mr.RESULT_PATH.read_text())
    add_erratum_block(out, registered, json.loads(args.registered_repro.read_text()), json.loads(args.forward_state.read_text()))
    args.out.write_text(json.dumps(out, indent=2) + "\n")
    if args.md:
        with args.md.open("x", encoding="utf-8") as fh:
            fh.write(render_md(out))
    print(f"[ERRATUM 1] label: {out['erratum_1']['label']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
