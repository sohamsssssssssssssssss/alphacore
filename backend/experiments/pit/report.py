"""Statistics and rendering for registry #17 (protocol §7, A2 §§8-11)."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

from . import simulator  # (also puts backend/ paths in place for the imports below)

import numpy as np
from engines.backtest_metrics import stationary_bootstrap_sharpe_ci
from oos_basket import _ir

from .aborts import PitAbort, Problem, Reason

N_BOOTSTRAP, MEAN_BLOCK, SEED, CONFIDENCE, PERIODS_PER_YEAR = 2000, 3, 2026, 0.95, 12


def statistics(basket_returns, benchmark_returns):
    active = np.asarray(basket_returns, dtype=float) - np.asarray(benchmark_returns, dtype=float)
    ci = stationary_bootstrap_sharpe_ci(active.tolist(), n_bootstrap=N_BOOTSTRAP, confidence=CONFIDENCE,
                                        mean_block_length=MEAN_BLOCK, periods_per_year=PERIODS_PER_YEAR,
                                        seed=SEED, risk_free=0.0)
    return {"n": int(active.size), "ir": _ir(active), "ci_lower": float(ci["ci_lower"]),
            "ci_upper": float(ci["ci_upper"])}


# ---------- arms, assembly and rendering ----------

YAHOO = Path(__file__).resolve().parents[3] / "research" / "momentum" / "erratum_1_result.json"
YAHOO_WINDOW = ("2013-05-31", "2022-03-31")
POST_HOC = ("Post hoc robustness check, not new out-of-sample evidence. The forward paper test remains the "
            "deciding test.")
FALSIFIED = "12-1 momentum candidate status does not survive point-in-time universe."
NOT_ESTABLISHED = ("Fails the prespecified confidence criterion; does not establish absence of momentum or how much "
                   "of #14 was survivorship bias.")
WHOLLY_NEGATIVE = "The whole interval is below zero: adverse evidence, stronger than a failure to clear zero."


def autocorrelation(values, lags=range(1, 13)):
    x = np.asarray(values, dtype=float) - np.mean(values)
    denominator = float(np.sum(x * x))
    return [float(np.sum(x[k:] * x[:-k]) / denominator) if denominator and k < len(x) else None for k in lags]


def _side(data, result):
    rebalances = result.rebalances
    invested = [(r.equity - r.cash) / r.equity for r in rebalances]
    turnover = [sum(abs(v) for v in r.trades.values()) / (r.equity + r.costs) for r in rebalances[1:]]
    carried = []
    used = [(r.day, security, data.carry(security, r.day)[1])
            for r in rebalances for security in r.holdings if not data.tradeable(security, r.day)]
    used += [(data.m.terminal, security, source) for security, source in result.carried_at_mark]
    for day, security, price_day in used:
        carried.append({"date": day.isoformat(), "security": security, "source_date": price_day.isoformat(),
                        "age_sessions": data.index[day] - data.index[price_day]})
    return {"standalone_ir": _ir(np.asarray(result.returns)),
            "total_costs": sum(r.costs for r in rebalances),
            "turnover_after_entry": float(np.mean(turnover)) if turnover else 0.0,
            "invested": [min(invested), float(np.mean(invested)), max(invested)],
            "carried_prices": carried,
            "adv_fallbacks": [{"date": r.day.isoformat(), "security": s, "window_end": e.isoformat()}
                              for r in rebalances for s, e in r.adv_fallbacks],
            "adv_short": [{"date": r.day.isoformat(), "security": s, "sessions": n}
                          for r in rebalances for s, n in r.adv_short],
            "waiting_claims": [{**x, "first": x["first"].isoformat(), "last": x["last"].isoformat()} for x in result.waited],
            "parts": [{**x, "counted": [[on.isoformat(), what, amount] for on, what, amount in x["counted"]]}
                      for x in result.parts],
            "dropped_targets": [{"date": r.day.isoformat(), "security": s} for r in rebalances for s in r.dropped],
            "rebalances": [{"rank_date": r.rank_date.isoformat(), "execution": r.day.isoformat(),
                            "positions": len(r.holdings), "costs": r.costs, "claims": r.claims, "cash": r.cash,
                            "equity": r.equity} for r in rebalances]}


def run_arm(data, config, last_close_exit=False):
    """Basket and benchmark; nothing is computed from returns until both have passed every gate."""
    def portfolio(name, c):
        try:
            return simulator.simulate(data.m, c, last_close_exit, data=data)
        except PitAbort as exc:  # protocol §6: the abort names the portfolio
            raise PitAbort([replace(p, detail=f"{name}: {p.detail}") for p in exc.problems], exc.listed) from exc

    basket = portfolio("basket", config)
    benchmark = portfolio("benchmark", replace(config, top_divisor=1))
    dates = [r.rank_date for r in basket.rebalances]
    periods = [d.isoformat() for d in [*[r.day for r in basket.rebalances][1:], data.m.terminal]]
    stats = statistics(basket.returns, benchmark.returns)
    active = [a - b for a, b in zip(basket.returns, benchmark.returns)]
    stats["autocorrelation"] = autocorrelation(active)
    means = [PERIODS_PER_YEAR * float(np.mean(r.returns)) for r in (basket, benchmark)]
    skipped = [{"rank_date": d.isoformat(), "eligible": len(data.eligible(d)[0])}
               for d in sorted(data.m.members) if d < dates[0]]
    return {"statistics": stats,
            "contributions": {"basket": means[0], "benchmark": means[1], "difference": means[0] - means[1]},
            "periods": periods, "start_skips": skipped,
            "eligible_counts": {d.isoformat(): len(data.eligible(d)[0]) for d in dates},
            "monthly": [{"rank_date": d.isoformat(), "period_end": end, "basket_net": b, "benchmark_net": m,
                         "active": b - m}
                        for d, end, b, m in zip(dates, periods, basket.returns, benchmark.returns)],
            "basket": _side(data, basket), "benchmark": _side(data, benchmark)}


def yahoo_rows(path, expected):
    rows = [r for r in json.loads(Path(path).read_text())["monthly"]
            if YAHOO_WINDOW[0] <= r["rebalance_date"] <= YAHOO_WINDOW[1]]
    if expected is not None and len(rows) != expected:
        raise PitAbort([Problem(Reason.SCHEMA, f"Yahoo row: {len(rows)} months in the window, expected {expected}")])
    return rows


def verdict(statistics):
    if statistics["ci_lower"] > 0:  # decided on the unrounded endpoint
        return "Candidate (post hoc robustness)", [POST_HOC]
    worse = [WHOLLY_NEGATIVE] if statistics.get("ci_upper", 0) < 0 else []
    return "No evidence of an edge", [POST_HOC, FALSIFIED, NOT_ESTABLISHED, *worse]


def assemble(arms, aborted, sensitivity, yahoo, record, prepared):
    primary = arms["point_in_time"]
    outcome, wording = verdict(primary["statistics"])
    other = arms.get("frozen_list")
    same = other is not None and [m["period_end"] for m in other["monthly"]] == [m["period_end"] for m in primary["monthly"]]
    y = statistics([r["basket_net"] for r in yahoo], [r["benchmark_net"] for r in yahoo])
    d = prepared.loaded
    for arm in arms.values():  # security ids -> the symbol on that date
        for side in ("basket", "benchmark"):
            for key in ("carried_prices", "adv_fallbacks", "adv_short", "dropped_targets"):
                for x in arm[side][key]:
                    x["security"] = d.symbol(x["security"], date.fromisoformat(x["date"]))
            for x in [*arm[side]["waiting_claims"], *arm[side]["parts"]]:
                x["security"] = d.symbol(x["security"])
    shown = {(x["symbol"], x["ex_date"]): x for x in record["demergers"]}
    demergers = []
    for x in prepared.demergers:
        symbol = d.symbol(x["symbol"], x["ex_date"])
        seen = shown[(symbol, x["ex_date"].isoformat())]
        demergers.append({**seen, "p": x["p"], "open": x["open"], "f": x["f"]})
    return {
        "status": "complete",
        "outcome": outcome,
        "wording": wording,
        "prediction": {"ir_between": [0.5, 0.9], "p_lower_bound_above_zero": 0.40},
        "code_commit": record["code_commit"],
        "input_hash": record["input_hash"],
        "arms": arms,
        "aborted_arms": aborted,
        "comparison_estimand": "descriptive effect of replacing historical index membership with frozen November "
                               "2026 membership under otherwise identical registered rules",
        "ir_difference_frozen_minus_point_in_time":
            other["statistics"]["ir"] - primary["statistics"]["ir"] if same else None,
        "membership_overlap": record["membership_overlap"],
        "sensitivity": {"label": "hindsight-dependent", **sensitivity},
        "yahoo": {"label": "historical context only, not comparable", "statistics": y},
        "demergers": demergers,
        "prior_close_ages": [{"symbol": d.symbol(x["symbol"], x["ex_date"]), "ex_date": x["ex_date"].isoformat(),
                              "age_sessions": x["age_sessions"]} for x in prepared.priors],
        "exclusions": record["exclusions"],
        "frozen_list_differences": record["frozen_list_differences"],
        "unmatched_action_rows": record["unmatched_action_rows"],
        "list_changes": record["list_changes"],
        "out_of_scope": record["out_of_scope"],
        "case_ledger": {arm: record["arms"][arm]["cases"] for arm in record["arms"]},
        "dropped_no_effect": record["dropped_no_effect"],
        "uncredited_acquirer_events": record["uncredited_acquirer_events"],
    }


def render(result):
    def stats_row(name, s):
        return f"| {name} | {s['n']} | {s['ir']!r} | {s['ci_lower']!r} | {s['ci_upper']!r} |"

    lines = ["# Registry #17: 12-1 momentum on point-in-time Nifty 500 membership", "",
             f"**{result['outcome']}.** " + " ".join(result["wording"]), "",
             "Point-in-time membership here is a retrospective reconstruction of effective membership.", "",
             "## Monthly active IR", "", "| Run | Months | IR | 95% lower | 95% upper |", "|---|---|---|---|---|"]
    for arm, got in result["arms"].items():
        lines.append(stats_row(arm, got["statistics"]))
    if "statistics" in result["sensitivity"]:
        lines.append(stats_row("sensitivity (hindsight-dependent)", result["sensitivity"]["statistics"]))
    if "abort" in result["sensitivity"]:
        lines.append("| sensitivity (hindsight-dependent): aborted | | | | |")
    lines.append(stats_row(f"Yahoo ({result['yahoo']['label']})", result["yahoo"]["statistics"]))
    lines += ["", f"IR difference, frozen list minus point in time: {result['ir_difference_frozen_minus_point_in_time']!r}",
              f"Comparison: {result['comparison_estimand']}.", ""]
    for arm, problems in result["aborted_arms"].items():
        lines += [f"Arm {arm} aborted: " + "; ".join(p["reason"] for p in problems), ""]
    for p in result["sensitivity"].get("abort", []):
        lines += [f"Sensitivity run aborted: {p['reason']} {p['symbol'] or ''} {p['date'] or ''} {p['detail']}", ""]
    primary = result["arms"]["point_in_time"]
    lines += ["## Autocorrelation of monthly active returns, lags 1-12", "",
              ", ".join(repr(v) for v in primary["statistics"]["autocorrelation"]), ""]
    for arm, got in result["arms"].items():
        lines += [f"## {arm}", "", "| Side | Standalone IR | Costs | Turnover | Invested min/mean/max | Carried |",
                  "|---|---|---|---|---|---|"]
        for side in ("basket", "benchmark"):
            s = got[side]
            lines.append(f"| {side} | {s['standalone_ir']:.4f} | {s['total_costs']:.0f} | "
                         f"{s['turnover_after_entry']:.4f} | " + "/".join(f"{v:.4f}" for v in s["invested"])
                         + f" | {len(s['carried_prices'])} |")
        frozen = len(result["case_ledger"][arm])
        ceased = sum(1 for c in result["case_ledger"][arm] if c["records"])
        lines += ["", f"Frozen names: {frozen}. With a ledger record: {ceased}.", "",
                  "| Rank date | Eligible | Period end | Basket | Benchmark | Active |", "|---|---|---|---|---|---|"]
        for m in got["monthly"]:
            lines.append(f"| {m['rank_date']} | {got['eligible_counts'][m['rank_date']]} | {m['period_end']} | "
                         f"{m['basket_net']:.6f} | {m['benchmark_net']:.6f} | {m['active']:.6f} |")
        lines += ["", "| Side | Rank date | Execution | Positions | Costs | Claims | Cash | Equity |",
                  "|---|---|---|---|---|---|---|---|"]
        lines += [f"| {side} | {r['rank_date']} | {r['execution']} | {r['positions']} | {r['costs']:.2f} | "
                  f"{r['claims']:.2f} | {r['cash']:.2f} | {r['equity']:.2f} |"
                  for side in ("basket", "benchmark") for r in got[side]["rebalances"]]
        lines.append("")
    lines += ["## Demergers", "", "| Security | Ex-date | P | Open | f | Delay | SPOS circular |",
              "|---|---|---|---|---|---|---|"]
    lines += [f"| {x['symbol']} | {x['ex_date']} | {x['p']} | {x['open']} | {x['f']:.6f} | {x['delay_sessions']} | "
              f"{x['spos_circular']} |" for x in result["demergers"]]
    lines += ["", "## Calendar", ""]
    for arm, got in result["arms"].items():
        months = got["monthly"]
        lines.append(f"- {arm}: first rank date {months[0]['rank_date']}, terminal mark {months[-1]['period_end']}, "
                     f"{len(months)} periods; skipped at the start: "
                     + (", ".join(f"{x['rank_date']} ({x['eligible']} eligible)" for x in got["start_skips"]) or "none"))
    lines += ["", "## Inputs used by exception", "",
              "| Arm | Side | Carried prices | Earlier ADV window | Short ADV window | Unheld target dropped |",
              "|---|---|---|---|---|---|"]
    lines += [f"| {arm} | {side} | {len(got[side]['carried_prices'])} | {len(got[side]['adv_fallbacks'])} | "
              f"{len(got[side]['adv_short'])} | "
              f"{len(got[side]['dropped_targets'])} |"
              for arm, got in result["arms"].items() for side in ("basket", "benchmark")]
    lines += ["", "Each use, with source date and age, is listed in result.json.", "",
              "## Universe differences", "", f"Excluded securities: {', '.join(result['exclusions']) or 'none'}.", ""]
    for arm, diff in result["frozen_list_differences"].items():
        lines += [f"- {arm}: only in the frozen list: {', '.join(diff['only_in_frozen_list']) or 'none'}",
                  f"- {arm}: only in the arm: {', '.join(diff['only_in_arm']) or 'none'}"]
    lines += ["", f"Logged unmatched action rows: {result['unmatched_action_rows']['count']}. "
              f"Unexplained list changes: {sum(x['unexplained_count'] for x in result['list_changes'])}. "
              f"Out-of-scope input problems listed: {len(result['out_of_scope'])}.", "", "## Stopped names", "",
              "| Arm | Security | First frozen | Last trade | Sources |", "|---|---|---|---|---|"]
    lines += [f"| {arm} | {c['symbol']} | {c['first_frozen']} | {c['last_trade']} | "
              + "; ".join(f"{r['kind']}: {r['source']}" for r in c["records"]) + " |"
              for arm, cases in result["case_ledger"].items() for c in cases]
    lines += ["", "## Claims on companies not yet listed", "",
              "The largest share is measured at the rebalances at which the claim waited.", "",
              "| Arm | Security | First session | Last session | Sessions | Largest share of equity, basket | benchmark |",
              "|---|---|---|---|---|---|---|"]
    for arm, got in result["arms"].items():
        found = {(x["security"], x["first"], x["last"], x["sessions"]): {} for side in ("basket", "benchmark")
                 for x in got[side]["waiting_claims"]}
        for side in ("basket", "benchmark"):
            for x in got[side]["waiting_claims"]:
                found[x["security"], x["first"], x["last"], x["sessions"]][side] = (
                    "at no rebalance" if x["largest_share"] is None else f"{x['largest_share']:.6f}")
        lines += [f"| {arm} | {s} | {a} | {b} | {n} | {shares.get('basket', 'not held')} | {shares.get('benchmark', 'not held')} |"
                  for (s, a, b, n), shares in sorted(found.items())]
    lines += ["", "## Later cash and second securities", "", "Amounts are rupees per old share.", "",
              "| Arm | Security | Part | Counted | Held by |", "|---|---|---|---|---|"]
    for arm, got in result["arms"].items():
        found = {}
        for side in ("basket", "benchmark"):
            for x in got[side]["parts"]:
                how = ", ".join(f"{on} {what} {amount:.10g}" for on, what, amount in x["counted"])
                found.setdefault((x["security"], x["part"], how), []).append(side)
        lines += [f"| {arm} | {' | '.join(k)} | {' and '.join(sides)} |" for k, sides in sorted(found.items())]
    lines += ["", "## Contributions (12 x mean monthly net return)", "",
              "| Arm | Basket | Benchmark | Difference |", "|---|---|---|---|"]
    lines += [f"| {arm} | {c['basket']:.6f} | {c['benchmark']:.6f} | {c['difference']:.6f} |"
              for arm, c in ((arm, got["contributions"]) for arm, got in result["arms"].items())]
    lines += ["", "## Acquirer events not credited before delivery", "",
              ", ".join(f"{x['security']} {x['date']} (from {x['swapped_from']})"
                        for x in result["uncredited_acquirer_events"]) or "none",
              "", f"No-effect records dropped beside another record that day: {len(result['dropped_no_effect'])}, "
              "each listed in result.json.", "",
              f"Code commit {result['code_commit']}; input hash {result['input_hash']}.", "", POST_HOC, ""]
    return "\n".join(lines)
