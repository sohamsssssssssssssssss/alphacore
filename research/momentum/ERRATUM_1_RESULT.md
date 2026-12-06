# 12-1 momentum result, erratum 1 (corrected impact units, post hoc)

**candidate (post hoc, corrected costs)**. Active monthly IR: 0.999842462401281; 95% stationary-bootstrap interval: [0.523965667745112, 1.5744417114332065].

Registered result (stays on record, `RESULT.md`): IR 1.0085322482017618, interval [0.5325154945657432, 1.584546179715467], Candidate.
This run is post hoc: same data snapshot, seed and bootstrap settings as the registered run, run after seeing it, with one change (impact ADV converted from INR to shares at the trade's own price in basket_backtest._rebalance_step). It cannot upgrade or confirm the registered result. Label rule: interval entirely above 0 keeps 'candidate'; otherwise 'no evidence of an edge' (Erratum 1).

200 monthly returns. First rebalance: 2010-01-29; last: 2026-09-30. Data window: 2009-01-02 through 2026-10-30; 4394 sessions. Requested names: 453; loaded: 451.
Code commit: `9e567fe81fd2f27bb5e1fb291adbad830aff03aa`. Erratum commit: `41f3102aa3aaef48902806cc855e3f82a0b6235c`.

## Prediction (written before this run) and actual

| Item | Erratum 1 prediction | Actual |
|---|---|---|
| IR | 0.85 to 1.0 | 0.999842462401281 (inside the range) |
| Interval entirely above 0 | 85% | yes |

## Registered vs corrected

| Measurement | Registered | Corrected |
|---|---:|---:|
| IR | 1.0085322482017618 | 0.999842462401281 |
| Interval lower | 0.5325154945657432 | 0.523965667745112 |
| Interval upper | 1.584546179715467 | 1.5744417114332065 |
| Basket total costs (INR) | 40,320,195.90 | 42,765,561.93 |
| Basket total impact costs (INR) | 192,598.57 | 3,103,682.61 |
| Basket average turnover after entry | 0.4840886098143285 | 0.4840706737936466 |
| Basket final equity (INR) | 1,023,597,486.58 | 1,009,168,617.87 |
| Benchmark total costs (INR) | 2,323,755.75 | 2,356,428.76 |
| Benchmark total impact costs (INR) | 4,746.91 | 39,488.97 |
| Benchmark average turnover after entry | 0.10948257981218487 | 0.10948220424745106 |
| Benchmark final equity (INR) | 228,663,766.26 | 228,420,976.67 |

Registered impact totals come from re-running the pre-fix code (`5365769a7aabb9bc6ed47522be32057d92d01d9c`) with the same bookkeeping; it reproduced the registered IR, interval and total costs exactly: True.

## Portfolio measurements (corrected)

| Measurement | Basket | Benchmark |
|---|---:|---:|
| Standalone IR | 1.3877473327846044 | 0.9785836287310143 |
| Invested fraction min / max | 0.9949913812185173 / 0.994997237119432 | 0.9949922937652053 / 0.9949994059748848 |
| Carried-name occurrences | 2 | 2 |

## Amendment 3 input uses (corrected run)

| Rule/use | Basket count | Benchmark count |
|---|---:|---:|
| held_adv_fallback | 8 | 43 |
| unheld_target_no_open | 0 | 0 |
| held_no_open | 2 | 2 |
| resumed_held_trades | 1 | 1 |
| carried_invested | 2 | 2 |

Calendar, skipped month-ends, eligibility counts and the per-date table are as in the registered run (same data); per-date values and every input use are in `erratum_1_result.json`.

## November 2026 forward costs, restated (Amendment 2 A)

Same recorded trades, corrected impact units, from the stored state and inputs. `state.json` is not modified.

| Account | Recorded (INR) | Restated, corrected units (INR) | Legs |
|---|---:|---:|---:|
| basket | 14,907.18 | 15,043.68 | 79 |
| benchmark | 14,907.27 | 14,993.89 | 395 |
