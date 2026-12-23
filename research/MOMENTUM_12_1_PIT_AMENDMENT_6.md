# Amendment 6 to the point-in-time 12-1 momentum protocol

Written 2026-12-23 (IST), before any #17 price data download or run. Evidence, at `origin/main` commit `d85a8eb` and in the local checkout: the #17 snapshot directory `data_snapshots/nse500-pit-2013-2022/` is absent, and so are `research/momentum/pit/result.json`, `RESULT.md` and `ABORT.md`.

## Reason and scope

[Amendment 5](MOMENTUM_12_1_PIT_AMENDMENT_5.md) left the price history of a resumed capital reduction with cash unadjusted: it is booked under Amendment 4 §9, so no price or share factor joins the prices before and after it. This amendment says what that history may be used for. The signal, top fifth, weights, costs, bootstrap settings, pass bar and predictions are unchanged. Where this file conflicts with the protocol or Amendments 1 to 5, this file applies.

## Decision

1. After a capital reduction with cash on a name that resumes trading, prices and volumes from before the effective date are not used for its momentum signal, completeness count, 40% filter or ADV. It needs a full new window to be eligible again. It stays in the benchmark on the same terms.

## Readings where the decision above does not say

Where there was a choice, the one that aborts was taken unless the text of the decision or the arithmetic settles it.

- "Resumes trading" is the case of Amendment 4 §9 and Amendment 5's last case: no valid observation on the 5 sessions after the effective date, then one later. A name that keeps trading has its factor under Amendment 5 §1 and is not covered.
- It applies from the first resumed trade. A trade on or before the execution day decides it; no later session is read.
- "ADV" includes the impact ADV of a trade. A holder of the resumed shares who must sell before 63 complete sessions exist since the effective date has no window, so the run aborts (`NO_ADV`). The protocol §4 earlier-window rule reaches back only to the effective date.
- "Benchmark on the same terms": the basket and the benchmark use one eligibility rule. Neither has an exemption.
- The effective-date session and later count. The per-security abort scope of Amendment 2, which reads raw closes, is unchanged.

## Note on Amendment 5

Where Amendment 5 says "the 12-month sensitivity", it means the last-close sensitivity run of Amendment 2 §1.

## Answers to the final review

Added 2026-12-23 (IST), before any #17 price data download or run. Evidence, at `origin/main` commit `f611416`, in the local checkout and on this branch: the #17 snapshot directory `data_snapshots/nse500-pit-2013-2022/` is absent, and so are `research/momentum/pit/result.json`, `RESULT.md` and `ABORT.md`. The bhavcopy files already committed under `data_snapshots/pit-universe/raw/` are feasibility samples; a reviewer parsed them and nothing was computed. Signal, top fifth, weights, costs, statistics, pass bar and predictions are unchanged.

The final review of the code (PR #51) asked 11 questions. The owner's answers, as given:

1. Change. Whether a claim is booked at an execution depends only on observations up to and including that execution.
2. Abort if in scope: a cash or cancellation record on a name that keeps trading.
3. Keep. The terminal mark is an open, so a name with a close but no open there is carried at its last earlier valid close. List every case with source date and age.
4. A monthly list's as-of date must be in the rebalance month and no more than 5 calendar days before the rank date; otherwise abort. A date after the rank date is allowed only if no session lies between them. April 2013 keeps its registered exception.
5. Yes, a source is required. For a genuine price gap over 40% the source is the official NSE files checked for that date (name, sha256) and the result "no action found". A record without that does not clear the gap.
6. Change. A holder who must sell resumed shares before 63 sessions exist since the effective date uses the mean share volume of the complete sessions available since then, at least 1. Fewer than 1 -> abort. List each use with the count. Selling and resizing down only; buying still needs a full window.
7. Abort, with a normal reason. Also state in the amendment the exact case and the arithmetic, and add a check that no trade step may raise equity.
8. Change. Documented cash counts at its documented amount. Reduction shares with no valid close by 31 March 2023 are 0, as in the A2 s1 terminal rule.
9. Yes. A sourced ledger record is enough; no second typed record. If both exist and disagree -> abort.
10. Yes, use that wording in RESULT.md.
11. Yes. Match by exact normalised company name; no single match -> abort if in scope.

What they replace: answer 1, Amendment 5 §1 "keeps trading" as far as it booked a claim from later sessions; answer 6, the `NO_ADV` reading above; answer 8, Amendment 4 §9 for reduction shares at the terminal mark; answer 9, the Amendment 4 rule that an export row needs a typed record, for this case; answer 11, the abort on every export row under a symbol with two holders.

## Readings of the answers

Where there was a choice, the one that aborts was taken unless the text of an answer or the arithmetic settles it.

- **1.** A name with no valid observation after the effective date, up to and including an execution, has not kept trading as of that execution. Its claim is booked there (A4 §9) if the close that values it comes before that open (A4 §8a), from the shares held before the effective date, even if it trades again within the five sessions. A later trade changes nothing already booked. A name with a valid observation after the effective date by that execution keeps trading. The terminal mark is not an execution and may use later sessions (A2 §1). A typed action other than a reduction, dated on the effective date of a claim so booked, aborts (`CONFLICTING_EVIDENCE`), because the entitlement is not stated.
- **2.** "Keeps trading" is read as any valid observation after the effective date and no later than the terminal mark, which includes the Amendment 5 §1 case. "Cancellation" includes a reduction with no new shares and no cash. Scope is that of A2.
- **4.** The rank date is the last session of its month, so a list dated after it in the same month has no session between them. The April 2013 exception is the list dated 2013-04-18.
- **5.** A review record clears a gap only if it carries `"files"`, a non-empty list of `{"name", "sha256"}`, and `"finding": "no action found"`.
- **6.** "Complete sessions" are sessions with a valid observation, from the effective date through the rank date, in execution-date share units. The short window applies only to a held name that is not eligible; a buy of such a name aborts (`NO_ADV`). From 63 sessions on, the protocol §4 earlier-window rule applies as before.
- **7.** The case. Let `E` be equity before trading, `L` the value of carried holdings and claims, `C` the trade costs and `n` the targets with an open. Each target's budget is `(0.995 E - C - L) / n`. When `0.995 E - C < L <= 0.995 E` that budget is negative, the sizing step sells more than is held, drops the negative holding and keeps the cash. Equity is then overstated by `L + C - 0.995 E`, relative to `E - C`. Example: `E = 100`, `L = 99.4`, `C = 0.2` gives a budget of -0.1 and equity 99.9 instead of 99.8. The run aborts (`LOCKED_ABOVE_TARGET`) whenever `0.995 E - C - L < 0`.
- **7, the check.** No trade step may end with more equity than it started with. In the case above equity still ends below `E`, so this check does not catch it; the budget abort does.
- **8.** "No valid close" means none after the close that values the claim. Undelivered new shares that trade only after the terminal mark are valued at their first valid close after it (A2 §1 rule 2), as delivered ones are. A reduction with no valid close from its effective date on counts its cash and nothing for its shares at the mark, instead of aborting for want of a valuing close.
- **9.** The ledger record replaces the export row's reduction reading. A typed record for the same security and date disagrees if it is not a reduction with cash, or gives another ratio of new to old shares.
- **11.** A row's company name is matched against the names the monthly lists give each holder of the symbol. The row's split history for the face value (Amendment 5 §9) is unchanged.

## Cases the answers do not settle

- A **swap** record on a name that keeps trading is not named by answer 2. It is still not read while the name trades at executions.
