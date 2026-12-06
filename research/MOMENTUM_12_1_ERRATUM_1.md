# 12-1 momentum, erratum 1: impact cost units

Written 2026-12-06, before any corrected number exists.

## The error
`CostModel.market_impact(price, qty, adv)` (backend/engines/cost_model.py:19-24) computes `k * sqrt(qty / adv) * price * qty`, which needs `qty` and `adv` in the same unit (shares). The callers pass `qty` in shares but `adv` in INR of daily turnover: `point_in_time_adv` returns mean(close x volume) (backend/sandbox/prices.py:160-179), and the rebalance step passes it unchanged (backend/experiments/basket_backtest.py:444-445). The impact term is therefore too small by a factor of sqrt(price). Spread and sell tax are not affected.

The protocol (MOMENTUM_12_1_PROTOCOL.md, "Costs") specifies square-root impact on point-in-time 63-session ADV. The protocol is correct; the implementation did not follow it.

## What stays on record
The registered result (research/momentum/RESULT.md: IR 1.0085, interval [0.5325, 1.5845], "candidate") stays on record as registered, with this erratum linked. It is not replaced.

## Corrected run (post hoc)
Same code, data snapshot, seed and bootstrap settings, with one change: impact uses ADV converted to shares at the trade's own price (equivalently sqrt(notional / ADV in INR)). Because it is run after seeing the registered result on the same data, it cannot upgrade or confirm anything. Wording rule: if the corrected interval lies entirely above 0 the result stays "candidate"; otherwise it becomes "no evidence of an edge", and that label replaces "candidate" everywhere.

## Prediction (written before the corrected run)
Impact was understated, so corrected costs are higher and the basket (turnover about 0.48 per month vs 0.11 for the benchmark) is hit harder. Predicted corrected IR: 0.85 to 1.00. Probability the corrected interval stays entirely above 0: 85%.

## Scope
The same cost path is used by the forward paper test; see MOMENTUM_FORWARD_PLAN_AMENDMENT_2.md. Other experiments that call `market_impact` will be listed in the corrected-run report with whether their ADV input is shares or INR; any affected recorded result gets its own erratum.
