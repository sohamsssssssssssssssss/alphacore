# Amendment 2 to the point-in-time 12-1 momentum protocol

Written 2026-12-22 (IST), before any #17 data download or run. Evidence, at `origin/main` commit `096f3b6`: the #17 snapshot directory `data_snapshots/nse500-pit-2013-2022/` is absent, and so are `research/momentum/pit/result.json`, `RESULT.md` and `ABORT.md`.

## Reason and scope

Two pre-data reviews found rules that were missing or left to judgment at run time. This amendment fixes them. The signal, top fifth, weights, cost formula, bootstrap settings, pass bar and predictions are unchanged.

"Protocol" means [MOMENTUM_12_1_PIT_PROTOCOL.md](MOMENTUM_12_1_PIT_PROTOCOL.md). "Amendment 1" means [MOMENTUM_12_1_PIT_AMENDMENT_1.md](MOMENTUM_12_1_PIT_AMENDMENT_1.md). Each section names what it replaces. Where this file conflicts with either, this file applies.

"Abort" means: write `ABORT.md` with the diagnostic, report no performance statistic, and take no further step without a new dated amendment. Every abort condition that can be checked from inputs is checked, and the case ledger completed, before any return is computed.

**Scope of per-security aborts** (§§1, 2, 3 and 6). They apply to a security only if, in either arm, it is held by the basket or benchmark, or it is on that arm's list at a rebalance after exclusions and passes two raw checks: a close on all 253 sessions, and INR ADV of at least 10,000,000. Both checks use the dated symbols linked by `symbolchange.csv`, with no adjustment factor or ISIN chain. The abort covers problems on any date whose data that security's calculations use. An out-of-scope problem is listed and does not stop the run. File-level, calendar and membership-list aborts are not limited by this scope.

## Evidence on NSE facts

Files are under `data_snapshots/pit-universe/raw/`. Web documents were read on 2026-12-22 and are not committed; their SHA-256 values are given.

**`PREVCLOSE` in the legacy CM bhavcopy**

- On days without an event it equals the official prior-session close. `PREVCLOSE` in `cm03OCT2017bhav.csv.zip` matches the close in the Nifty 500 list in `indices_dataSep2017.zip` for 501 of 501 names. `cm01APR2022bhav.csv.zip` against `indices_dataMar2022.zip` matches 500 of 500.
- **It is not adjusted for face-value splits.** Each line gives ex-date, `PREVCLOSE`, `OPEN`: POLYMED 10 to 5 (2015-02-02, 999.15, 501.20), GAEL 2 to 1 (2020-10-01, 217.65, 109.50), SOTL 10 to 2 (2022-09-01, 1731.35, 348.65).
- **It is not adjusted for bonus issues.** PANAMAPET 1:2 (2017-10-03, 220.85, 148.00), MOTHERSON 1:2 (2022-10-03, 109.00, 74.90).
- Ex-dates are from `corporate-actions/nse-<year>.csv`.
- **Rights: unverified.** SUZLON (2022-10-03, 8.70, 7.60) and KOKUYOCMLN (2013-08-01, 28.45, 26.95) cannot be tested without the prior close.
- **Demergers, schemes of arrangement, capital reductions, consolidations: unverified.** No testable case is saved.
- **Cash dividends: unverified.** No saved ex-date can be compared with its prior close.
- No official NSE document defining the bhavcopy field was found. The "base price" or "adjusted close" in NSE's pre-open FAQs refers to the trading system and is not evidence about this field.

**Other facts**

- Series: NSE's [legend of series](https://www.nseindia.in/static/market-data/legend-of-series) (SHA-256 `1c434a3a51b43ec16ae6762146a116b9ec24213bc57497561024bdd74cfe9c2c`) gives EQ as rolling settlement, BE as trade-for-trade surveillance and BZ as trade-for-trade for non-compliance with listing conditions. The `Readme.txt` in `PR031017.zip` describes EQ and BE as fully paid equity. It does not list BZ.
- ISINs change on face-value splits: in the saved bhavcopies SOTL, GAEL and POLYMED each carry a new ISIN after their split.
- The corporate-action export has no ISIN column and no publication or revision time. It uses later symbols for earlier events (for example BOSCH-HCIL). Its `FACE VALUE` column is not documented as the value on the ex-date.
- Special pre-open session (SPOS): NSE's [FAQ](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/FAQs%20on%20Special%20Pre-Open%20Session.pdf) (updated 17/10/25, SHA-256 `bcb53970455029c57ae3e67be352a9769dd6e3207c7913194fd481fed79a15bd`) applies it after restructuring to stocks with derivatives contracts. An [NSE Indices release](https://www.niftyindices.com/Press_Release/ind_prs26042023.pdf) (SHA-256 `9566a48ac191bf81fa6623fb1394236df2004e3d6c547848413a646d5c9a7981`), citing NSE's circular of May 27, 2020, says all restructuring cases. Neither establishes what applied to a given 2012–2023 event, so whether a circular was found is recorded for each case and is not required (§3).
- `symbolchange.csv` records TATAMOTORS to TMPV on 24-OCT-2025, as does [NSE circular CML70875](https://nsearchives.nseindia.com/content/circulars/CML70875.pdf) (SHA-256 `ae7140b4eb8e13430323dd565f2018f5d5474aa443ba64746a71ff863f0977df`). The TMCV equity symbol and ISIN are **unverified**.

## 1. Stopped trading

Replaces protocol §2 rules 4a, 4b and 4c, the two §4 bullets that apply them ("For 4a use..." and the sensitivity), and the 4a/4b wording of §6 and §9.

A held name with no valid observation (§2) at a scheduled execution open is **frozen**. It is not sold, releases no cash and is carried at its last valid close.

Its value then changes only as follows:

| Event, from official sources | Value and date | Cash usable |
|---|---|---|
| Equity cancelled without consideration | 0 from the legal effective date | none |
| Cash offer or cash amalgamation | documented amount per share from the legal effective date | proceeds-availability date |
| Share swap | swap ratio × acquirer as-traded close on the legal effective date, held at that value until the shares are available | from the share-availability date the holding is the acquirer's shares, traded at the next scheduled rebalance |
| Liquidation | documented payout from its legal effective date | proceeds-availability date |
| Insolvency resolution | the row matching what the approved plan does to the old equity; if the equity continues, stays frozen until it trades | per that row |
| Compulsory delisting | the delisting label sets no value. Only a documented payment to holders counts; an announced or valuer price alone does not | proceeds-availability date |
| Voluntary delisting | documented exit price, assuming the holding is tendered, from the delisting date | offer payment date |
| Capital reduction | documented new shares per old share and any documented cash; cancellation without consideration gives 0 | proceeds-availability date for cash |
| Cancel and relist | old equity follows the cancellation or swap row. Relisted equity is a new security unless a documented entitlement gives it to old holders | per that row |

- Documented cancellation overrides any merger or delisting label.
- A corporate action or consideration carries no spread, impact or sell tax.
- Frozen value and consideration not yet usable count as invested in the gate of protocol §6. A position written to 0 contributes 0.
- Trading resumes: the name unfreezes and trades normally at the next scheduled rebalance.

**Terminal mark.** A name still frozen at the terminal mark is valued there by the first of these rules that applies:

1. Documented consideration, if the case is resolved by 31 March 2023 (a swap at the acquirer's close on the effective date; cancellation is 0).
2. Otherwise the first valid close, if trading resumed by 31 March 2023.
3. Otherwise 0.

Official bhavcopies, as well as action and event files, are therefore needed through 31 March 2023. The terminal rule uses later information **for valuation only**, never for selection, sizing or execution.

**Evidence.** Conflicting or insufficient official evidence about an event, its terms or its dates aborts. A frozen name with no documented event is not conflicting evidence: it is carried, then valued by the terminal rule, subject to §2.

**Case ledger.** For every case: last trade, announcement, suspension, legal effective and proceeds dates; consideration; source URL.

**Sensitivity (never the headline).** A frozen name is exited at its last valid close at the execution where it first froze, with normal sell costs. Label it "hindsight-dependent": at the time it was not known that this close was the last chance to sell.

## 2. Valid observations and staleness

Replaces the series and matching assumptions in protocol §2, the "temporary missing execution open" bullet of §4 where it differs, and adds to the data gate in §6.

- Series EQ, BE and BZ, fully paid equity only, matched by ISIN along the security's chain (§6). A BZ row counts only if its ISIN is in that chain. A name trading in any of these series is trading, not frozen.
- A valid observation has a positive close and traded quantity above 0. A valid execution also needs a positive open.
- One ISIN in more than one of these series on a date: use EQ, else BE, else BZ. Two rows in the same series on one date: abort.
- A held name-month is the calendar sessions from one execution session to the next.
- Every carried price reports its source date and age in sessions.
- A carry across two consecutive scheduled executions needs a documented NSE suspension or cessation source, else abort. A held name-month with no valid observation at all needs the same.
- The schema of every file is validated. A missing archive file on a calendar session aborts, formation period included.

## 3. Price adjustment

Replaces "adjusted for splits/bonuses/dividends from NSE corporate-action files only" in protocol §2 and "Dividends affect the return series and leave the share count unchanged" in §4.

`PREVCLOSE(ex-date) / raw CLOSE(previous session)` is **not** used as the adjustment factor, because of the evidence above. Each factor `f` comes from documented terms, applies on the ex-date (or on the delayed-open date, for a demerger or scheme with a delayed open) to all earlier prices, and applies equally to opens and closes. `P` is the last valid raw close before the ex-date, adjusted by the factors of any events between that close and the ex-date. Report its age in sessions.

| Event | Price factor `f` | Shares |
|---|---|---|
| Split or consolidation, paid-up capital unchanged | old shares / new shares (equals new face value / old face value) | share basis changes |
| Bonus equity `a` new for `b` held | `b / (a + b)` | share basis changes |
| Rights `a` for `b` at issue price `S` | 1 if `S ≥ P`; else `((bP + aS) / (a + b)) / P` | holding only |
| Cash dividend `D` per share, gross: interim, final and special | `1 − D / P`; `D ≥ P` aborts | holding only |
| Demerger or scheme distributing value, documented in an official NSE file with a clear ex-date, with or without an SPOS circular | `OPEN(ex-date) / P` (delayed open: below) | holding only |
| Capital reduction or reconstruction, no other distribution | old shares / new shares, from documented terms. A face-value cut with an unchanged share count has `f = 1`. Unclear effect on share count: abort | share basis changes if the count changes |
| Scheme documented to change neither holding nor value | 1 | none |
| Preference shares, debentures or other distributions in kind made outside a demerger or scheme; partly paid rights; or anything not listed | abort | |

- **Combined steps.** A reduction followed by a consolidation, or similar, is applied step by step in the documented order. Unclear order: abort.
- **Holdings.** As-traded holdings are multiplied by `1/f` on the ex-date (or on the delayed-open date, for a demerger or scheme with a delayed open) for every row above. A dividend is therefore reinvested through the factor and is never also credited as cash.
- **Count once.** `P` is always the raw prior close, never `PREVCLOSE`, so a dividend enters once even if `PREVCLOSE` reflects it.
- **Demerger and scheme open.** Abort if the event or its ex-date is not officially documented, or if there is no valid open (§2) on the ex-date and none within the next 5 sessions. If the first valid open is later than the ex-date but within those 5 sessions, use it in place of `OPEN(ex-date)`, apply the factor and the holding multiplier on that date instead of the ex-date, and report the delay.
- **Demerger limitation.** This treats the whole move from `P` to that open as distributed value, so a genuine market move over that gap is ignored for that security.
- **Demerger report.** For every case used: security, ex-date, `P`, open, `f`, whether an SPOS circular was found (yes/no), and in which arm it was held or eligible.
- **Terms.** Rights face value (needed for `S` when a premium is quoted) comes from a dated document. A percentage dividend is percentage × face value on the ex-date from a dated document. An amount with no currency unit needs a dated official announcement. Otherwise abort.
- **Same-day events.** A dividend with a split or bonus: the order and the share basis of `D` must come from the official announcement. If `D` is per pre-event share, apply `1 − D/P` first and then the share-basis factor. If `D` is per post-event share and the share-basis factor is `g`, apply `g` first and then `1 − D/(gP)`. Unclear basis: abort. Any other same-day combination without a documented order: abort.
- **Cross-checks.** `PREVCLOSE / P` must be within 0.5% of 1 or of the documented `f`, else abort. A difference above 0.5% from 1 with no matching action in the NSE file aborts. For a share-basis event with `f ≤ 0.8` or `f ≥ 1.25`, `OPEN / P` must be on the same side of 1 as `f`, else abort.
- **Missing actions.** For a held name whose `f`-adjusted open differs from `P` by more than 40%, check that date's NSE `Bc` file and circulars. An action missing from the export aborts. Otherwise keep the observed price and list the case.
- **Identity of records.** Map each action row to an ISIN chain through `symbolchange.csv` and the dated bhavcopy. Unmatched or ambiguous: abort.
- **Duplicate or revised records.** Use the latest official record dated before the ex-date, established by a dated circular or `Bc` file. Unresolved: abort.
- **Coverage.** Action inputs cover the whole formation period (from April 2012) through 31 March 2023.
- **Events between ranking and execution.** Size and execute on the as-traded open, using holdings already multiplied by `1/f`.

## 4. Which price each calculation uses

Replaces the ADV sentences of protocol §4, including its last sentence on the descriptive comparison.

| Calculation | Input |
|---|---|
| Momentum signal and 40% move filter | total-return adjusted close (all factors in §3) |
| Eligibility ADV | as-traded close × as-traded quantity (INR), 63 sessions |
| Execution, sizing and fills | as-traded open |
| Impact ADV | registered share-ADV estimator of protocol §4: mean bhavcopy volume over 63 sessions, converted exactly once into execution-date share units |
| Valuation | as-traded close × as-traded holding, subject to §1 |

- The conversion to execution-date share units uses share-basis factors only (split, consolidation, face value, bonus, capital reduction), never dividend, rights or demerger factors, and only events up to the execution date.
- Both NSE arms use the identical estimator and code. Erratum 1's INR/own-price conversion applies only to the Yahoo row.

## 5. Calendar

Replaces the session definition in protocol §3 (the half-of-listed-names rule).

- A session is a weekday with an official NSE CM bhavcopy file. A weekday without one must be documented as a non-trading day by an NSE holiday or closure circular, else abort.
- One common calendar serves all NSE arms.
- Panel coverage is a check only. A session file where fewer than half of listed names have a close, with no official explanation, aborts.
- Appending later data must not change which earlier dates are sessions.

## 6. Identity and exclusions

Replaces the exclusion and symbol-change sentences of protocol §2.

- One effective-dated, ISIN-based exclusion map implements the 49 names and is applied identically to both NSE arms.
- A security's ISIN chain is extended only by a documented continuing security: a symbol change, or an ISIN change from a face-value or capital event. An unexplained ISIN change aborts.
- A new successor does not inherit its predecessor's price history. One historical security maps to at most one successor.
- **TATAMOTORS.** TMPV is the same security renamed, so the exclusion covers it in both arms. The frozen November 2026 list kept TMPV and TMCV; excluding TMPV is a difference from that list. TMCV inherits no history and has no bhavcopy rows in the window, so it is never eligible. Its unverified symbol and ISIN do not affect the run.
- **TATAMTRDVR** stays omitted from selection and benchmark eligibility in both arms.
- Report every difference between each arm's securities and the frozen symbol list.
- The 49-name exclusion was chosen retrospectively, so survivorship bias is reduced, not fully removed.

## 7. Membership timing

Adds to protocol §2 decision 1.

- NSE's official monthly list is authoritative for membership as of its date.
- Record notice and effective dates where a change notice exists.
- A difference between consecutive lists with no matching notice or documented symbol change is logged as "unexplained by notice" and does not abort.
- If a notice and the list disagree, the list applies. Log it.
- Report the count and names of unexplained changes for each month.
- Abort if a monthly list is missing, unreadable or fails schema validation, or if its row count is outside 495–505.
- The April 2013 acceptance in protocol §2 stands.
- Where publication timing is unknown, claim only a "retrospective reconstruction of effective membership".

## 8. Comparison

Adds to Amendment 1 "Replacement comparison".

- Estimand: "descriptive effect of replacing historical index membership with frozen November 2026 membership under otherwise identical registered rules".
- Both arms use the same calendar, capital, inputs and realized periods.
- Report per arm: eligible counts, turnover, counts of frozen and ceased names, and basket and benchmark contributions. Report membership overlap at every rebalance.
- Two separate confidence intervals are not a confidence interval for the difference.

## 9. Yahoo row and aborts

Replaces Amendment 1's sentence "If an arm aborts or the gates yield different realized holding periods, report the reason and any available realized dates and metrics. Report the difference only for matched holding periods." and defines its third row.

- The Yahoo row is the corrected #14 run, [momentum/erratum_1_result.json](momentum/erratum_1_result.json). Nothing is re-run. Take the `monthly` rows whose `rebalance_date`, which is the period end, runs from 2013-05-31 through 2022-03-31: 107 rows. Compute IR and interval with the same settings. Label it "historical context only, not comparable".
- An aborted arm reports no performance statistics.
- The IR difference is reported only if both NSE arms complete identical periods.
- If the primary arm aborts, no comparison table is published.

## 10. Statistics

Adds to protocol §§1 and 7. The 40% prediction is unchanged.

- Planning approximations at 107 months: standard error of annualised IR about 0.335; probability that the lower bound exceeds 0 about 32%, 55% and 77% at true IR 0.5, 0.7 and 0.9.
- The 40% is a subjective pre-run probability, conditional on the run completing.
- A fail is weak evidence.
- Report full-precision interval endpoints, observation count, autocorrelations of monthly active returns at lags 1–12, and the code commit. Decide on the unrounded lower endpoint.
- No re-run with another seed or block length for any reason.

## 11. Wording

Adds to protocol §§1 and 10.

- Every outcome, registry row and headline carries: "Post hoc robustness check, not new out-of-sample evidence. The forward paper test remains the deciding test."
- A fail keeps the protocol's falsification sentence and adds: "Fails the prespecified confidence criterion; does not establish absence of momentum or how much of #14 was survivorship bias."

## 12. Preconditions for any real run

Adds to protocol §9. All pass on synthetic data before any real #17 input is fetched.

- Wealth conservation for every event type in §§1 and 3.
- Future-action invariance: appending a later corporate action changes no earlier eligibility decision, selection, trade quantity in as-traded shares, or cost.
- ADV unit tests across a share-basis change.
- Cases for conflicting cessation evidence, predecessor identity and a missing series.
- A test for every abort condition above, including: an undocumented demerger event or ex-date; no valid open on the ex-date or within the next 5 sessions; and a monthly list that is missing, unreadable, fails schema validation or has a row count outside 495–505.
- A demerger whose first valid open is later than the ex-date but within 5 sessions: the delayed open is used, wealth is conserved and the delay is reported.
- Unexplained list changes and notice-list disagreements are logged and do not abort.

## Known risk of abort

Several rules still abort rather than guess, so the run may not complete. Examples are an undocumented demerger event or ex-date, no valid open within the §3 limit, missing terms for another corporate action, and an action row that cannot be matched to a security. The saved 2013–2022 action exports hold 54 demerger rows and 62 arrangement or amalgamation rows across all listed equity (not filtered to index members, and possibly overlapping). The official notice listing is already known to be incomplete ([FEASIBILITY.md](universe/FEASIBILITY.md)); under §7 that is logged, not an abort. The 2012 formation-period bhavcopies and action files have not been sampled. An abort is not a fail and not a pass. Aborts are checked before any return is computed, so a dated amendment resolving one is still written without knowledge of the result.
