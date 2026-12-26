# Low volatility on point-in-time Nifty 500 membership (registry #18)

Written 24 December 2026, final text 26 December 2026. The GitHub merge to `main` is the registration record. It must happen after #17 Amendments 8 and 9 are merged and before any #17 result exists.

When this was written, the raw #17 price files had already been downloaded. No price, volatility, signal, return or Sharpe ratio had been computed from them for this test, and #17 had not been run.

"#17 rules" means #17's membership, identity, eligibility, accounting, execution, cost and data-quality rules, as they stand on `main` in the commit that merges this file. That commit must already contain #17 Amendments 8 and 9. #17's comparison arms, statistical decisions and output requirements are not inherited, except where this file names them. A later change to #17's rules applies here only through a dated #18 amendment, merged before any #18 calculation. The amendment must say whether #17's outcome was known when it was written.

## Before writing

- Registry row #18 is added in the same pull request.
- Shared code to read before building: `backend/experiments/pit/` (`views`, `simulator`, `runner`, `report`) and `backend/engines/backtest_metrics.py`.

## 1. Question and prediction

**Question.** Among eligible Nifty 500 stocks, did the calmest fifth earn more return per unit of risk, after modelled costs, than all eligible stocks held equally?

**Deciding number.** D = annualised net Sharpe ratio of the calm basket minus that of the benchmark (§7).

**Prediction.** D = +0.15, with a 25% chance to pass, conditional on the run completing. It is a judgment, written before any result.

| 95% interval for D | Label |
|---|---|
| Unrounded lower end above 0 | Exploratory candidate |
| Contains 0 (either end exactly 0 included) | Criterion failed. Evidence inconclusive. Strategy retired |
| Unrounded upper end below 0 | Criterion failed, with stronger adverse evidence. Strategy retired |
| Abort, or fewer than 107 monthly returns | Diagnostics only, no label |

Whether the upper end is below +0.10 is reported as a description. It never decides anything.

A fail does not show that the effect is absent. A pass is not evidence of an edge independent of this project's other tests.

## 2. Data

- **Prices, actions, membership, identity:** the frozen #17 archive and its manifest. Nothing new is downloaded for prices.
- **Universe:** each month-end's official Nifty 500 list. The 49 names that #17 excludes are **kept**. Reason: they were excluded in #14 because earlier tests of other signals had used them. No low-volatility test has used them, and removing the largest companies would change this question. #17's ISIN-based exclusion map is switched off, including its TATAMOTORS/TMPV entry. Only the separate TATAMTRDVR omission stays.
- **Eligibility:** #17 rules unchanged, for basket and benchmark alike: 253 closes, mean daily traded value of at least INR 10,000,000 over 63 sessions, and no daily move above 40% in the 253-session window.
- **What the 40% rule does here.** It removes the wildest stocks before the ranking. The hypothesis therefore covers only stocks that survive it, in the basket and in the benchmark.
- **Risk-free rate:** Reserve Bank of India, Handbook of Statistics on Indian Economy, "Auctions of 91-Day Government of India Treasury Bills", column "Implicit Yield at Cut-off Price". Reconcile the Handbook editions with the monthly RBI Bulletin auction tables throughout the window. Include every documented 91-day auction. An auction where no bids were accepted has no yield: it is listed, and never used as 0 or filled in. "Latest auction" below means the latest one with a published yield. Compare duplicate yields at their common published precision and keep the more precise value. An unresolved disagreement aborts. A collection on 24 December 2026 found 468 auctions from April 2013 to March 2022 in both sources, with no disagreement; 466 have a yield (27 January and 24 February 2016 do not). No other source. Record URL, UTC retrieval time and SHA-256 for every file. Freeze and checksum the dated series before the check phase.

## 3. Calendar

#17 rules: rebalances from April 2013 to February 2022, ranking at the last session's close, execution at the next session's open, terminal mark as in #17. At most 107 monthly returns.

## 4. Signal and trade inputs

- **Calm** = the sample standard deviation (divisor 251) of the 252 daily simple returns formed by the 253 closes ending on the rank date. No skipped month.
- Closes are the total-return adjusted closes #17 uses for its signal, using only actions with an ex-date up to the rank date.
- Lower is calmer. Ties: ascending symbol, as listed on the rank date.
- No minimum volatility, sector cap, beta screen or smoothing.
- Missing opens, volumes and stopped trading: #17 rules.

## 5. Costs and sizing

- Basket: the calmest `n_eligible // 5` names, equal weight, long only. Benchmark: every eligible name, equal weight.
- Starting equity, cash target, spread, impact, sell tax and brokerage: #17 rules, the same for both.

## 6. Abort gates

- Every #17 gate, applied to this basket, this benchmark and this universe. The 49 names add cases #17 may not have needed. The complete event-review scope is worked out again for the larger universe, and the cases are settled by event category under #17's decision rules, before the run.
- For each holding period, the latest auction dated strictly before the opening execution must be no more than 14 calendar days old. Otherwise abort.
- Fewer than 107 completed monthly returns produces diagnostics and descriptive statistics only. No label is awarded, and the run is not repeated.

## 7. Metrics

**Risk-free return** for a holding period of `d` calendar days between executions (or to the terminal mark), with `p` the yield in percent from the latest auction dated strictly before the opening execution:

`rf = (p / 100) × (d / 365)`

**Sharpe ratio.** For monthly net returns minus `rf`: mean divided by population standard deviation (divisor T), times √12.

**Interval.** Symmetric studentized 95% interval from a paired stationary bootstrap.

1. Let `x`, `y` be the basket's and benchmark's monthly excess returns, `S_x`, `S_y` their monthly Sharpe ratios and `δ = S_x − S_y`.
2. Standard error: with `u`, `w` the standardised `x`, `y` (mean removed, divided by population standard deviation), set `ψ_t = u_t − ½S_x(u_t² − 1) − w_t + ½S_y(w_t² − 1)`. Then `se = √(V/T)`, where `V = γ_0 + 2 Σ_{l=1..3} (1 − l/4) γ_l` and `γ_l = (1/T) Σ_{t=l+1..T} ψ_t ψ_{t−l}`, without wrapping. An undefined Sharpe ratio or a non-positive `se` here aborts.
3. Draw 10,000 resamples, one after another, from a single NumPy PCG64 generator with seed 2026. For each: repeatedly draw a start with `integers(0, T)`, then a length with `geometric(1/3)`, append that block of months with circular wrapping, and cut at T months. The same month indices are used for both series. Record the NumPy version.
4. In each resample recompute `δ*` and `se*` by steps 1 and 2, and `q* = |δ* − δ| / se*`. A resample with an undefined Sharpe ratio or a non-positive `se*` counts as infinite.
5. `c` = the 9,500th smallest `q*`. The interval for D is `√12 × (δ ± c × se)`.

The pass rule uses the unrounded lower end. One specification: no other look-back, fifth, block length, level, seed or window.

**Reported, never deciding**

- For both portfolios: arithmetic and compounded return, volatility, Sharpe ratio, maximum drawdown, turnover, costs, invested fraction, number of names.
- CAPM alpha and beta of the basket's excess return on the benchmark's. This cannot show that the effect is separate from beta; that would need sorting within beta groups.
- Stale prices: each portfolio's weighted share of zero daily returns over the formation windows.
- Sectors: each month's largest absolute sector overweight against the benchmark, using weights just after execution and the Industry column of that month's official list. Names whose industry cannot be read count as "unknown", and their weight is shown.
- Last-close sensitivity as in #17. Autocorrelations of the monthly return difference at lags 1 to 12.

## 8. Timing

- Registered before #17's result. No code before January 2027, after the December forward log and mark are done.
- **#18 is run whatever #17 shows**, including if #17 fails or aborts.
- #17 goes first. No #18 number is computed until #17's outcome is published or #17 is formally stopped.
- #18 code goes in new files. #17's code is not changed before #17's outcome is published, and #17 is never re-run to check #18.
- If #18 has not run by 30 June 2027, the registry row says "not run" with the reason. The row is never removed.

## 9. Dry run and the single run

- The whole pipeline runs on synthetic data first, including a hand-worked example of §7 and a check that data after a date never changes an earlier decision.
- Then the steps of #17's Amendment 9, which this file does inherit: a blind check phase, a decisions log, an attempts log, a merged run declaration and **one** run, started by the owner, with its rules for interruptions, aborts and existing result files.

## 10. Reporting

- Every outcome is published in `research/lowvol/RESULT.md` (or `ABORT.md`) and in the registry.
- Every headline carries: "Exploratory test on years already used by #14 and #17. No claim of significance across the project's tests."
- The result links the whole registry, including its failures.
- Wording follows the BANNED list in `scripts/report/check_report.py`.

## 11. Known limits

- **Published effect.** Low volatility is well known, and NSE already sells it as an index. Studies of India overlap these years, so the prediction is not blind to the period.
- **Low power.** See §12. The likeliest result is a wide interval around a small number.
- **Beta.** A higher Sharpe ratio may only reflect lower market exposure.
- **Many tests.** The registry already holds more than ten. No correction makes this one independent.
- **One market, one nine-year window, modelled costs.**
- **Authorship.** Two AI systems, Claude and Astra, drafted and reviewed the design. Astra had read Claude's preferences, so their agreement is not independent confirmation. The owner decided to register it.

## 12. Calibration of the interval (synthetic data only)

Code, the rule written beforehand and the raw output: [CALIBRATION.md](lowvol/CALIBRATION.md).

A plain percentile interval was the first choice. A limit was set before testing it: with no true gain, the lower end may be above 0 in at most 3.5% of experiments in every case (the nominal rate is 2.5%). A first check with 3,000 experiments per case broke the limit in 3 of 10 cases, with a worst case of 4.33%.

The next rule was written down at 2026-12-23T19:00:49Z, before the second run: 10,000 experiments per case and three methods. Keep the percentile interval if it meets the limit everywhere. Otherwise take the method that meets it everywhere and passes most often when there is a true gain. No fourth method.

No true gain, share of experiments that pass by mistake (correlation 0.95 / 0.83):

| Monthly volatility | Percentile 95% | **Studentized 95% (used)** | Percentile 98% |
|---|---|---|---|
| No clustering | 2.97% / 3.08% | 2.66% / 2.76% | 1.42% / 1.45% |
| GARCH(0.10, 0.85), shared | 2.97% / 2.93% | 2.58% / 2.53% | 1.34% / 1.33% |
| GARCH(0.25, 0.70), shared | 2.90% / 2.89% | 2.65% / 2.65% | 1.28% / 1.29% |
| GARCH(0.25, 0.70), separate | 3.27% / 3.31% | 2.54% / 2.65% | 1.55% / 1.50% |
| Same, plus autocorrelation 0.1 | 3.71% / 3.92% | 2.51% / 2.75% | 1.77% / 1.74% |
| **Meets the 3.5% limit in all ten cases** | No (2 misses) | **Yes** | Yes |

True gain, share that pass (GARCH(0.10, 0.85), separate volatility, 4,000 experiments):

| True D | Percentile 95% | **Studentized 95% (used)** | Percentile 98% |
|---|---|---|---|
| +0.15 | 36.05% / 16.05% | 33.65% / 14.33% | 26.20% / 9.85% |
| +0.26 | 73.28% / 32.73% | 70.73% / 30.43% | 62.53% / 22.98% |

A second program, written only from the text of §7, repeated the percentile interval's worst case (correlation 0.83, separate volatility, autocorrelation 0.1) with 20,000 experiments and got 2.73% for the studentized interval and 3.90% for the percentile one. (A smaller first try with 1,500 experiments had given 4.00% and 5.47%; the larger repeat was made to settle that difference.) Astra wrote a third program for the same case and got 2.82% and 3.79% over 50,000 experiments. It did not repeat the other nine. The studentized interval's own highest rate, 2.76%, came without clustering.

Experiments: 107 months, Student-t returns with 6 degrees of freedom, scaled to unit variance. Volatility and beta come from two papers: Joshipura and Joshipura 2020 (correlation 0.95, benchmark Sharpe 0.46) and 2016 (correlation 0.83, benchmark Sharpe 0.24). These cases are simplified and do not cover every way real returns can behave.

## Amendments

Dated, and merged before the affected number exists. A disappointing result is never a reason for one.
