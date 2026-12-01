# Protocol template

Copy this file for every new test. Every heading must be filled in before the protocol is merged. "Not applicable" is allowed only with a one-line reason. Each item below comes from a gap that a past protocol missed and that later needed an amendment.

## Before writing
- [ ] Add a row to `research/REGISTRY.md`.
- [ ] Read every function the run will reuse, especially position sizing. (The basket test was invalidated by reusing `simulate()` without reading it.)

## 1. Question and prediction
- Hypothesis in one sentence.
- Predicted point estimate and the chance of each outcome label, written before any data is fetched.
- Outcome labels and the exact rule for each (for example: Candidate = whole interval above 0).

## 2. Data
- Source, universe file, date window, snapshot path and checksum manifest.
- What happens to names that are missing, delisted or have gaps.
- Known biases (survivorship, adjusted prices) and how they limit the wording of the result.

## 3. Calendar (gap: momentum protocol)
- Which sessions count, where holidays come from, how the last session of a month is found.
- When signals are computed and when trades fill (for example, next session's open).

## 4. Trade inputs (gap: momentum protocol)
- Every input each trade needs (price, ADV, spread) and the rule when one is missing.

## 5. Costs and sizing
- Spread, impact, tax, brokerage. Which side pays what.
- Sizing rule and rebalance rule for both strategy and benchmark. They must match.

## 6. Abort gates (gap: momentum protocol)
- Conditions that stop the run before a result (minimum eligible names, invested fraction, data errors), and what is reported if one fires.

## 7. Metrics
- Exact formula, risk-free convention, bootstrap method, block length, resamples, seed.

## 8. Timing and lateness (gaps: forward plan)
- Which timestamp counts as "on time". Use a third-party timestamp (GitHub receipt), never local commit time.
- Scope of late-month rules, month-end detection, holiday rule, and the files needed before each deadline (for example, next year's holidays).
- What happens to a late or missed period. No back-filling.

## 9. Dry run
- [ ] Run the whole pipeline on synthetic data before the real run. Any rule the dry run cannot apply without a guess is a gap: write an amendment before real data is touched.

## 10. Reporting
- Allowed words for each outcome. Banned wording: the BANNED list in scripts/report/check_report.py, and no claims of profit or production readiness.
- Where the result file goes and which report tables read it.

## Amendments
- Dated, merged before the affected number exists, and say what changed and why.
