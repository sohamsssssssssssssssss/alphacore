# Test registry

Every test this project has run, in one place. Add a row before any new test touches data, and fill in the outcome after.

"Registered" means a protocol file was merged to `main` before the data was fetched or the run was made, and the commit history shows that order. For experiments 1–9 a protocol file exists, but it was committed on 2026-11-13, after the original runs, so the timing cannot be shown. They are marked "file only".

| # | Test | Data | Protocol | Registered? | Result date | Outcome | Result file |
|---|---|---|---|---|---|---|---|
| 1 | Single-symbol momentum / mean-reversion / OFI | NSE | selection rule in `backend/experiments/run_real_backtest.py` | no | before 2026-11 | Not re-run (would re-select weights) | `research/ALPHACORE_BACKTEST_REPORT.md` |
| 2 | NSGA-II vs equal signal weights | synthetic + NSE | `EXPERIMENT_PROTOCOL.md`, `REAL_DATA_EXPERIMENT_PROTOCOL.md` | file only | before 2026-11 | Not re-run (would re-select weights) | `research/SIGNAL_WEIGHT_EXPERIMENT_REPORT.md` |
| 3 | Cross-sectional long/short, 5-day rebalance | NSE 49, frozen | `CROSS_SECTIONAL_EXPERIMENT_PROTOCOL.md` | file only | 2026-11-13 (re-run) | Significantly negative | `research/v2/experiment_3_cross_sectional.json` |
| 4 | Cross-sectional long/short, monthly | NSE 49, frozen | `CROSS_SECTIONAL_MONTHLY_PROTOCOL.md` | file only | 2026-11-13 (re-run) | Significantly negative | `research/v2/experiment_4_monthly.json` |
| 5 | Overnight gap reversal | NSE 49, frozen | `OVERNIGHT_GAP_EXPERIMENT_PROTOCOL.md` | file only | 2026-11-13 (re-run) | Significantly negative | `research/v2/experiment_5_overnight_gap.json` |
| 6 | Post-earnings drift (30 trades) | NSE 49, frozen | `OVERNIGHT_GAP_EXPERIMENT_PROTOCOL.md` | file only | 2026-11-13 (re-run) | Inconclusive | `research/v2/experiment_6_pead.json` |
| 7 | Universe 5 and 49 | NSE, frozen | `UNIVERSE_EXPANSION_EXPERIMENT_PROTOCOL.md` | file only | 2026-11-13 (re-run) | Significantly negative (Universe 49 = K=1 run) | `research/v2/experiment_7_universe_*.json` |
| 8 | Position count K = 1 / 5 / 10 | NSE 49, frozen | `K_EXPANSION_EXPERIMENT_PROTOCOL.md` | file only | 2026-11-13 (re-run) | Significantly negative | `research/v2/experiment_8_k*.json` |
| 9 | Same signal on 60-minute bars | NSE | `INTRADAY_SIGNAL_EXPERIMENT_PROTOCOL.md` | file only | — | Not reproducible (source data gone) | `research/v2/experiment_9_hourly.json` |
| 10 | K=12 top-quartile basket (old Sharpe 0.6610) | NSE 49 | `K12_BASKET_HYPOTHESIS.md` (contains results) | no | 2026-11-13 | Withdrawn | `research/K12_BASKET_PROVENANCE.md` |
| 11 | K=12 basket out-of-sample, as registered (Arm A) | US S&P 100, 2010–2026 | `OOS_BASKET_PROTOCOL.md` | yes | 2026-11-14 | Fail on record; comparison invalid (cash drift) | `research/oos/ARM_A_RESULT.md` |
| 12 | Same, corrected simulator | US S&P 100 | `OOS_BASKET_AMENDMENT_1.md` | post hoc | 2026-11-14 | No evidence of an edge; basket retired | `research/oos/ARM_A_CORRECTED.md` |
| 13 | Same basket on NSE, restated | NSE 49 | `OOS_BASKET_AMENDMENT_1.md` | descriptive only | 2026-11-14 | Trails equal weight | `research/oos/K12_RESTATED.md` |
| 14 | 12-1 momentum, top fifth | 451 Nifty 500 names outside the original 49, 2010–2026 | `MOMENTUM_12_1_PROTOCOL.md` + amendments 1–3 | yes | 2026-11-15 | Candidate (survivorship caveat) | `research/momentum/RESULT.md` |
| 14a | 12-1 momentum, corrected impact units (post hoc) | same as #14 | `MOMENTUM_12_1_ERRATUM_1.md` | post hoc (prediction registered first) | 2026-12-06 | Candidate (post hoc, corrected costs); prediction held | `research/momentum/ERRATUM_1_RESULT.md` |
| 15 | Forward paper test of #14 | live NSE, Nov 2026 – Nov 2028 | `MOMENTUM_FORWARD_PLAN.md` + amendment 1 | yes | running | No result until after the Nov 2028 rebalance | `research/momentum/forward/` |
| 16 | Forward paper test of the one-month basket (Arm B) | live | `MOMENTUM_FORWARD_PLAN.md` | yes | — | Discontinued | — |
| 17 | 12-1 momentum, point-in-time Nifty 500 (post hoc robustness) | NSE monthly membership and bhavcopy, Apr 2013–Feb 2022 rebalances | `MOMENTUM_12_1_PIT_PROTOCOL.md` + [amendment 1](MOMENTUM_12_1_PIT_AMENDMENT_1.md) + [amendment 2](MOMENTUM_12_1_PIT_AMENDMENT_2.md) + [amendment 3](MOMENTUM_12_1_PIT_AMENDMENT_3.md) + [amendment 4](MOMENTUM_12_1_PIT_AMENDMENT_4.md) + [amendment 5](MOMENTUM_12_1_PIT_AMENDMENT_5.md) + [amendment 6](MOMENTUM_12_1_PIT_AMENDMENT_6.md) + [amendment 7](MOMENTUM_12_1_PIT_AMENDMENT_7.md) + [amendment 8](MOMENTUM_12_1_PIT_AMENDMENT_8.md) + [amendment 9](MOMENTUM_12_1_PIT_AMENDMENT_9.md) + [amendment 10](MOMENTUM_12_1_PIT_AMENDMENT_10.md) + [amendment 11](MOMENTUM_12_1_PIT_AMENDMENT_11.md) | Registered | — | Pending. Post hoc robustness check, not new out-of-sample evidence. The forward paper test remains the deciding test. | — |
| 18 | Low volatility, calmest fifth, point-in-time Nifty 500 (exploratory) | same archive as #17, Apr 2013–Feb 2022 rebalances | [`LOW_VOL_PIT_PROTOCOL.md`](LOW_VOL_PIT_PROTOCOL.md) | Registered | — | Pending. Runs after #17, whatever #17 shows. Years already used by #14 and #17. If not run by 30 June 2027: "not run", with the reason. | — |

Numbers for each row are in the result file, not here. This table holds outcomes only, so it cannot drift from the results.
