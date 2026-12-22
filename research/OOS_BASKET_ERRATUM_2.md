# Erratum 2: impact cost units in the basket simulator (post hoc)

Written 2026-12-23, post hoc, before any corrected number exists. No registered test is re-run by this change and no new result on market data was computed for it.

## The error
`CostModel.market_impact(price, qty, adv)` (backend/engines/cost_model.py) computes `k * sqrt(qty / adv) * price * qty`, which needs `qty` and `adv` in the same unit (shares). The basket code passed `qty` in shares and `adv` as traded value in currency: mean(close x volume), from `prices.point_in_time_adv` or `prices.fetch_daily_bars` (INR on NSE, USD on US data). The impact term was therefore wrong by a factor of sqrt(price): too small wherever price is above 1, too large below 1 (possible for adjusted US prices early in the window). Spread, brokerage and sell tax are not affected. `CostModel` itself is correct.

This is the error of [Erratum 1](MOMENTUM_12_1_ERRATUM_1.md), in two places:

1. `basket_backtest.simulate()`, both cost calls (buy and sell). Fixed by this erratum.
2. `basket_backtest._rebalance_step`, used by `simulate_rebalanced`. Already fixed by Erratum 1 (commit `5b2c75a`, 2026-12-06), but results recorded before that commit used the old code.

## Who is affected
| Registry / output | Path | Evidence |
|---|---|---|
| #10, K=12 basket (withdrawn) | `simulate()` | `scripts/rerun_v2.py` builds `adv` as mean(Close x Volume) and calls `simulate()`: `research/v2/k12_basket.json`. The fresh run in `K12_BASKET_PROVENANCE.md` and the quoted 0.6610 come from the CLI, whose `adv` is from `fetch_daily_bars`. |
| #11, Arm A as registered | `simulate()` | `oos_basket.run_arm` passes `adv_by_date=point_in_time_adv(...)`, basket and benchmark. |
| #12, Arm A corrected | `_rebalance_step`, before the Erratum 1 fix | `research/oos/arm_a_corrected.json` records code `c5f5a07`; there the step passes `adv=adv_now[s]`. |
| #13, K=12 restated | `_rebalance_step`, before the Erratum 1 fix | `research/oos/k12_restated.json` records code `4588099`; same line. |
| `oos_exposure_diag.py` | `simulate()` | Both traces (Arm A and K12): `arm_a_exposure.json`, `k12_exposure.json`. |
| `sandbox/regime_diagnostic.py` | `simulate()` | Takes `adv` from the CLI cache (`fetch_daily_bars`). No recorded output of it was found. |
| Sandbox phase 2 figures (split halves, k and lookback neighbours) | `simulate()` through the CLI | Same `adv`. |

Not affected by this unit error:
- #3 to #8: their `total_cost` calls pass `adv=None`, so the model uses the trade quantity as ADV. That is a separate approximation, not a unit mismatch.
- `weight_comparison.py`, `real_data_validation.py`, `engines/backtester.py`: they read `adv_lookup`, which is empty when built as `CostModel()`.
- #14: covered by Erratum 1. #15 and #16: forward costs are covered by `MOMENTUM_FORWARD_PLAN_AMENDMENT_2.md`.
- #17: `experiments/pit/simulator.py` already divides ADV by the price.

Found while tracing and not changed here: `sandbox/harness.py` passes the same currency `adv` to `sandbox/costs.assumed_total_cost`, which only affects the cost estimate written in sandbox order plans.

## The fix
`simulate()` now divides the currency ADV by the trade's own price before calling the cost model. A missing ADV in the legacy mode is still passed as missing.

## What stays on record
Every recorded result and outcome label stays as it is, with this erratum linked. Nothing is replaced.

The code after this change no longer reproduces the figures made with `simulate()`. Use commit `d85a8eb` to reproduce them:
- `oos_exposure_diag.py` asserts exact equality with the recorded returns, so it will now fail.
- `scripts/rerun_v2.py` would write different numbers over `research/v2/k12_basket.json`.
- The K12 step of `scripts/reproduce.py` would report a mismatch.

## Prediction (written before any re-run)
No re-run is planned or authorised here. If one is made, this is what is expected.

Basis: recorded outputs and the formula only. Corrected impact per unit of notional is `0.0015 * sqrt(trade value / ADV value)`. Assumed, not measured: ADV of at least USD 100 million for S&P 100 names and INR 1 billion for Nifty 50 names. Trade sizes follow from the recorded budget (1,000,000), basket sizes and final equity, which give extra impact of at most about 1.4 basis points per unit traded, and usually well under 1.

| Result | Recorded | Predicted corrected | Probability |
|---|---|---|---|
| #10, K=12 Sharpe (zero rf), `k12_basket.json` | 1.2348, interval [0.5708, 1.9478] | 1.230 to 1.235 | 90% |
| #10, zero-rf interval stays above 0 | yes | yes | 99% |
| #11, IR | -0.8374, Fail | -0.845 to -0.837 | 90% |
| #11, stays Fail | Fail | Fail | 99% |
| #12, IR | 0.1638, no evidence of an edge | 0.130 to 0.164 | 90% |
| #12, stays "no evidence of an edge" | yes | yes | 98% |
| #13, active IR | -0.6088, interval [-1.3654, 0.1585] | -0.615 to -0.608 | 90% |
| #13, interval still includes 0 | yes | yes | 97% |
