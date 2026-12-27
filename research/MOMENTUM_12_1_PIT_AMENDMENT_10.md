# Amendment 10 to the point-in-time 12-1 momentum protocol

Written 2026-12-26 (IST), before the code that applies it. The raw #17 price files had been downloaded. Per the owner, no price, factor, signal, return or IR had been computed from them, and neither runner phase had been run on real data. No result file for #17 is in the repository.

## Reason and scope

The company documents were finished in PR #62. They showed events the rules do not decide, or decide by stopping. The owner decided them by category on 26 December 2026 (list in `research/universe/cases/DECISIONS_NEEDED.md`). Which companies the test holds was not looked at.

Disclosure: while listing dates were checked in the press, after §2 had been recommended, public pages showed the last old price and first new prices of GUJRATGAS and first-day prices of GATEWAY. Nothing was computed from them.

Signal, top fifth, weights, costs, statistics, pass bar and predictions are unchanged. "A2" is Amendment 2, and so on. "Session", "valid observation", "scope" and "abort" are as in A2 to A9. A date on a closed day takes effect on the next session (A9 §7).

## 1. A swap whose old shares trade past the legal date

Replaces Amendment 7 for this case.

- **Swap session.** For a `swap` record with a valid observation after its legal effective date, the swap session is the effective session of a sourced exchange suspension record of the same security, dated after that legal date.
- Until the session before it, the old shares are an ordinary holding: held, bought, sold and measured by the normal rules.
- From the swap session, the record applies as if that session were its effective date. Every rule that refers to a swap's effective date (A2 §1, A4 §8 and §10, A6, A8, A9 §7, §9 and §10) uses the swap session. The legal date stays in the ledger.
- Terms (A9 §9): a share-count event up to the swap session counts, not only one up to the legal date.
- **Abort** (`CONFLICTING_EVIDENCE`) if there is no such suspension record, more than one that could apply, or a valid observation on or after the swap session up to the terminal mark.
- A cash or cancellation record on a name that keeps trading still aborts (A6, answer 2).

## 2. A new company not yet listed when the old shares stop

Replaces A4 §8(b) for this case only.

- It applies if the acquirer has no valid observation on or before the swap's effective session (or swap session, §1), and an official document gives its first listing date `L`, after that session.
- The claim is carried at the old shares' last valid close times the old share count. It cannot be sold.
- `F` is the acquirer's first valid close on or after `L`. It must come on `L` or within the next 5 sessions. Otherwise abort (`NO_ACQUIRER_CLOSE`).
- At an execution on or before session `F` the claim still has its carried value. From the close of `F` it is worth ratio times the acquirer's close on `F`, then follows the normal delivery rule. The shares are usable from the later of the documented share date and the session after `F`.
- Acquirer events that change a share count up to and including `F` put the ratio in doubt (A9 §9).
- At the terminal mark, a claim still waiting uses `F` if it is on or before 31 March 2023, otherwise A2 §1 terminal rule 3.
- An acquirer that had traded before and has no close is not this case: A4 §8(b) stands.
- `RESULT.md` lists every claim carried this way: company, first and last session, number of sessions, and largest share of equity in each portfolio. CASES and the console never show it.

## 3. Voluntary delisting: when the cash is usable

A2 §1 assumes the holding was tendered in the offer. Its documented exit price counts from the delisting date. The cash is usable from the later of the delisting date and the last date an official document gives for paying accepted offers. A document that says all accepted offers were paid before a stated date is enough. The later exit window for holders who did not tender is not used.

## 4. A second payment, or a second security

A `swap` or `cash` record may carry further parts, each per old share, each with its own official source. They belong to the shares converted by the record. Sale of what was delivered does not remove them.

**Later cash.** Counted as cash on the official payment date, at the amount the document says was paid. A promised amount is not a paid amount.

**A second security.** It is turned into cash once, by the first of these that happens:

1. Its first valid close in the official NSE files, by the ISIN and series the record names: that close per unit. Cash dividends with an ex-date up to and including that session are added.
2. Its redemption or repayment: the amount an official document says was paid per unit, with any dividend paid with it or before it, each on its payment date.

- After step 1, nothing later is counted: no dividend, no redemption. After step 2, no price is counted. Never both.
- Face value is never used as a price, and is not evidence of the amount paid.
- No spread, impact or tax is charged (A2 §1, corporate actions).
- Cash from a part is usable at the first scheduled execution after the session on which it is counted.
- Before that, a part is worth 0 and is listed. It is not in the invested gate.
- A part not settled by the terminal mark aborts (`MISSING_TERMS`).
- A part whose amount, date, ISIN or series is not documented is an open case (§6).
- `RESULT.md` lists every part: company, dates, and how it was settled.

## 5. Shares cancelled for nothing under a resolution plan

- The value is 0 from the day the exchange withdraws the shares, if the exchange's notice ties the withdrawal to the plan and an official document says the old holders get nothing. That day is the record's effective date.
- From the suspension until then the holding is frozen (A2 §1): it cannot be sold and keeps its last valid close.
- Without both documents it is an open case (§6).

## 6. Missing facts

- Only a date, amount or ratio stated by an official document is used. No nearby date, estimate, press figure or default.
- Exact arithmetic on official figures is allowed, if both figures are for the same class of shares and the same holders. The record names both sources and shows the sum.
- Official sources are searched once more for every open case, whether or not a check lists it, before the check that counts.
- `terms_dated` is the earliest official document that states the recorded ratio. A later document settles the share basis only if its words say what basis the terms are on.
- A dividend row without an amount is no payment if an official document says none was declared. It is covered by another row if an official document places the same dividend on that row's date.
- A demerger or reduction missing from the exchange file is recorded only with an official ex-date. A record date is not an ex-date.

**Open cases.** A case that stays open is written down with the company, the event, the missing fact and `from`: the first session on which the missing fact could change a holding, a price series or a value. If a security in scope is held, ranked or bought on or after `from` with an open case, the run aborts (`OPEN_CASE`). Prices before `from` are used normally. If `from` itself is not known, it is the start of the data window. An open case is never skipped, and its company is never dropped from the lists. CASES shows the company, the event and the missing fact.

Reason: without this, an open case left no trace in the input files, and a run could finish by treating the company as if nothing had happened.

## 7. Record format

- `terms/cessations.jsonl`, `swap`: optional `listing_date` and `listing_source` (§2).
- `terms/cessations.jsonl`, `swap` or `cash`: optional `parts`, a list. Later cash: `{"type": "cash", "amount", "paid", "source"}`. Second security: `{"type": "security", "units", "isin", "series", "source", "payments": [{"amount", "paid", "source"}]}`. `units` is per old share. `amount` in `payments` is per unit.
- `terms/open_cases.jsonl`: `{"security", "event", "missing", "from", "source"}`. The file must exist, even if empty.
- An unknown field in a part or an open case is an error (`SCHEMA`).

Where this file conflicts with the protocol or Amendments 1 to 9, this file applies. Where it leaves a gap that could change a number, the case aborts and the owner decides in a dated amendment.
