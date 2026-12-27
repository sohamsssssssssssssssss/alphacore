# Amendment 12 to the point-in-time 12-1 momentum protocol

**DRAFT of 27 December 2026 (IST). Not in force.** The points marked OPEN wait for Sam, the owner. No code follows this file until they are answered and this line is removed.

Written before the code that applies it and before any #17 result. The raw #17 price files had been downloaded. No price, factor, signal, return or IR had been computed from them, and neither runner phase had been run on real data. No result file for #17 is in the repository.

## Reason and scope

PR #63 listed 15 older faults of the code. Most can give a wrong number without an abort. Each was looked for again on made-up markets and archives at `origin/main` commit `c5a8cc0`. This amendment says what the right outcome is. Where an existing rule decides, it is applied and named; otherwise the run aborts.

Signal, top fifth, weights, costs, statistics, pass bar and predictions are unchanged. "A2" is Amendment 2, and so on. "Session", "scope" and "abort" are as in A2 to A11. The "effective session" of a record is the session on which it takes effect (A9 §7), or the swap session of A10 §1.

## Swaps

1. **Dates before the effective session** (A11 5, now for every swap). Shares and cash are usable from the later of their documented date and the effective session. Only acquirer events after that session apply to the claim. This includes a capital reduction with cash, which A4 §9 values as a swap.
2. **An unreadable acquirer row** dated from the terms document to the valuing close aborts if the case is in scope. The scope runs on to delivery as before, and to the date of the document if that is later. With an undated document it is the whole data window (A9 §§9 and 10).
3. **The acquirer** is the company that has the symbol on the effective session.
7. **Substitute close** (A4 §8b). The 5 sessions are the 5 after the effective session, also when the date is on a closed day.
9. **Valued on the session of the terminal mark.** If the close that values a swap falls on that session, the claim is worth that close, not the open (A2 §1, terminal rule 1). This covers a swap effective on it and a substitute close on it (A4 §8b, A5 §3).
10. **A swap into the company's own shares.** OPEN (question 3).
12. **An acquirer split between the effective session and the valuing close** multiplies the claimed shares (A4 §8b reading), also when the acquirer had no earlier close. A split known only from an ISIN change puts the ratio in doubt and aborts (`MISSING_TERMS`). OPEN (question 7): when a split counts as known only from the ISIN change, and the same gap on a held name.

## Which company

4, 5, 14. **A security is its ISIN chain.** OPEN (question 1): how a row, problem or record under a symbol with more than one holder finds its company.

- An ISIN that goes on trading under a symbol no file links to its earlier one aborts if in scope. OPEN (question 5): how scope is tested here.
- A symbol that goes on with an ISIN no file links aborts if in scope (`UNEXPLAINED_ISIN_CHANGE`).
- No name is valued at 0 for either reason.

13. **A cash or cancellation record on a name that keeps trading** aborts (A6, answer 2), whoever had its symbol before.

16. **Rows under the acquirer's symbol before its listing** that belong to the old company by ISIN are the old company's. They do not abort.

## Action rows

6. **A row with ex-date "-"** is always logged. If its text can change a holding or a price, or cannot be read, it aborts if the company is in scope at any time. OPEN (question 6): whose row it is, and what clears it. **A new ISIN that trades only in series BZ** is an ISIN change like any other.
8. **A no-effect record on a compound row** names the part it covers. The other parts still count. A record that names none aborts. OPEN (question 4): other typed records that quote a compound row.

## Cancellations

11. **Cash of a capital reduction** is kept if its effective session is before that of the cancellation. On the same session the run aborts (`SAME_DAY_ORDER`). The same abort applies to a reduction on the session of a swap into the company's own shares. OPEN (question 2): A9 §10.

## Left as it is

15. An old cash reduction can block a later merger. That aborts, so it is safe.

Where this file conflicts with the protocol or Amendments 1 to 11, this file applies.
