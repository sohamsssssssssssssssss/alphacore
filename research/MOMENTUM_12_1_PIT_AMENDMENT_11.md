# Amendment 11 to the point-in-time 12-1 momentum protocol

Accepted by Sam, the owner, on 26 December 2026, before the code that applies it and before any #17 result. The raw #17 price files had been downloaded. No price, factor, signal, return or IR had been computed from them, and neither runner phase had been run on real data. No result file for #17 is in the repository.

## Reason and scope

Reading [Amendment 10](MOMENTUM_12_1_PIT_AMENDMENT_10.md) ("A10") against the earlier amendments and the code, and small checks on made-up markets, showed 18 points A10 leaves open. Sam answered them. A10 itself is unchanged. "A2" is Amendment 2, and so on. `L` and `F` are as in A10 §2. The "swap session" is that of A10 §1; for a swap that does not trade past its legal date, §§2 to 4 use its effective session in the same place.

Signal, top fifth, weights, costs, statistics, pass bar and predictions are unchanged.

## Swaps that trade past the legal date (A10 §1)

1. **No trade at a rebalance, then trading again.** If the name is held into a rebalance after its legal effective session, has no valid observation from after that session up to and including the rebalance, and trades again later by the terminal mark, the run aborts (`EFFECTIVE_ON_EXECUTION`). Only the later trade would show that the shares were not yet swapped (A6, answer 1).
2. **Legal date on a closed day.** The date takes effect on the next session. An observation on that session is not after the legal date. A suspension that takes effect on it is not after it either.
3. **Trades only after the terminal mark** do not count. A10 §1 applies only if there is a valid observation after the legal date and no later than the terminal mark (A7).
4. **Scheme rows.** The 60 days of A5 §1 and A9 §9 are counted from the swap session.
5. **Dates before the swap session.** The new shares and the cash are usable from the later of their documented date and the swap session. Only acquirer events after the swap session apply to the claim.
6. **Several suspension records** after the legal date that take effect on one session count as one. Different sessions abort (`CONFLICTING_EVIDENCE`).

## Acquirer not yet listed (A10 §2)

7. **Trading history.** For shares of an acquirer of A10 §2, a sale before 63 sessions exist since `F` uses the mean share volume of the complete sessions since `F`, at least 1 (A6, answer 6). Selling and resizing down only. Each use is listed with its count.
8. **Cash and parts while waiting.** No cash and no part of the record is counted before the close of `F`: the old close already holds their value. If the shares end at 0, documented cash still counts (A6, answer 8).
9. **`basis_confirmed`** must confirm the share basis at `F`. It is needed only if an event that changes a share count (A9 §9, undated terms included) puts the ratio in doubt up to and including `F`. Without such an event no confirmation is needed.
10. **Trading before the listing date.** A valid close of the acquirer after the swap session and before `L` aborts (`CONFLICTING_EVIDENCE`).
11. **Listing just before the data ends.** If `L` is on or before 31 March 2023, no close follows by that date and the 5 sessions run past it, the run aborts (`NO_ACQUIRER_CLOSE`).

## Second payments (A10 §4)

12. **Format.** Each entry of `payments` has a `type`, `"dividend"` or `"redemption"`. A dividend also has an `ex_date`. This extends A10 §7.
13. **Dividends on a second security.** Every dividend counts on its own payment date, never earlier. It counts if its ex-date is on or before the session of the first close, or, with no first close, if it was paid before or with the redemption. This replaces "are added" in A10 §4, step 1. A dividend that counts and is unpaid at the terminal mark aborts (`MISSING_TERMS`).
14. **Timing.**
    - Paid, or first closed, on the session of a rebalance: worth 0 at that open, counted afterwards.
    - Paid, or first closed, on the session of the terminal mark: not settled, so it aborts (`MISSING_TERMS`).
    - First close and redemption on one session: abort (`SAME_DAY_ORDER`).
    - A second security that already traded before the swap session: its first valid close on or after that session is used.
    - Later cash paid before the swap session: abort (`CONFLICTING_EVIDENCE`).
15. **Share basis.** A9 §9 covers the `units` and the amounts of parts as it covers the ratio and the cash. In doubt, the run aborts.

## Shares cancelled under a plan (A10 §5)

16. **Trades after the suspension.** A2 applies while the name trades. It is frozen after its last trade.

## Open cases (A10 §6)

17. **What counts as held, ranked or bought on or after `from`.**
    - Ranked: on the arm's list after exclusions at a rank date on or after `from`, and passing the two raw checks of A2. Whether the name is then eligible does not matter, because the missing fact may be what decides that.
    - Held: also a claim on the company's shares that is not yet delivered, and shares of the company already converted by its record, both up to the terminal mark. A name still frozen at the mark counts as held through 31 March 2023.
    - A name sold at the open on `from` was held on `from`.
18. **A dividend row that is no payment, or is covered by another row,** is recorded as a typed no-effect record that quotes the row and names its source. A3 §11 does not apply between no-effect records.

## Confirmed as written

- A10 §3: the cash is usable from the later of the two dates.
- A10 §4: a part paid after the terminal mark aborts, although A4 §10 lets ordinary proceeds arrive later.

## Readings of the answers

A10 says a gap that could change a number aborts. These follow from that.

- **9.** Terms with no date, and terms dated after `F`, stay under A9 §9 and §10: an event after `F` can put those in doubt too.
- **13.** More than one redemption payment for a security that has no earlier first close: abort (`MISSING_TERMS`). The rules do not say which of them the dividends are measured against.
- **13, 14.** A payment on a second security whose payment or ex-date falls before the swap session, or a dividend whose ex-date is after its payment date: abort (`CONFLICTING_EVIDENCE`).
- **12.** A part or a payment listed twice is an error (`SCHEMA`), as are `parts` on a record that is not a `swap` or `cash` record, and listing fields on one that is not a `swap`.
- **14.** A part counted after the last rebalance and before the terminal mark is in the terminal value.

Where this file conflicts with the protocol or Amendments 1 to 10, this file applies.
