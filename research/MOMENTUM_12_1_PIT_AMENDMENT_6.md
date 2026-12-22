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
