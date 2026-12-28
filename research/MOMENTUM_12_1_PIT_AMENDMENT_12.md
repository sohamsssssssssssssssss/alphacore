# Amendment 12 to the point-in-time 12-1 momentum protocol

Accepted by Sam, the owner, on 27 December 2026, before the code that applies it and before any #17 result. The raw #17 price files had been downloaded. No price, factor, signal, return or IR had been computed from them, and neither runner phase had been run on real data. No result file for #17 is in the repository.

## Reason and scope

PR #63 listed 15 older faults of the code. Most can give a wrong number without an abort. They were looked for again on made-up markets and archives at `origin/main` commit `c5a8cc0`; faults 1 to 14 were shown in at least one form. This amendment says what the right outcome is. Where an existing rule decides, it is applied and named; otherwise the run aborts. The numbers of the points are those of the faults. Point 16 is new.

Signal, top fifth, weights, costs, statistics, pass bar and predictions are unchanged. "A2" is Amendment 2, and so on. "Session", "scope" and "abort" are as in A2 to A11. The "effective session" of a record is the session on which it takes effect (A9 §7), or the swap session of A10 §1. `F` is as in A10 §2.

## Swaps

1. **Dates before the effective session** (A11 5, now for every swap). Shares and cash are usable from the later of their documented date and the effective session. Only acquirer events after that session apply to the claim. This includes a capital reduction with cash, which A4 §9 values as a swap.
2. **An unreadable acquirer row** dated from the terms document to the valuing close aborts if the case is in scope. The scope runs on to delivery as before, and to the date of the document if that is later. With an undated document it is the whole data window (A9 §§9 and 10).
3. **The acquirer** is the company that has the symbol on the effective session.
7. **Substitute close** (A4 §8b). The 5 sessions are the 5 after the effective session, also when the date is on a closed day.
9. **Valued at the terminal mark.** If the close that values a swap falls on the session of the mark or later, the claim is worth that close (A2 §1, terminal rule 1; A4 §8b; A5 §3). The shares are not delivered at the mark and valued at its open.
10. **A swap that names the company itself as acquirer** always aborts. A capital reduction keeps A6, answer 8.
12. **An acquirer split between the effective session and the valuing close** multiplies the claimed shares (A4 §8b reading), also when the acquirer had no earlier close. A split known only from an ISIN change: see point 12 under "ISIN changes".

## Which company

4, 5, 14. **A security is its ISIN chain.** The export shows old rows under later symbols (A2, "Evidence on NSE facts"), so the holder of a symbol on a date need not be the company a row means. This extends A6, answer 11.

- **Candidates** are all companies that ever have the symbol: in the price files, or through `symbolchange.csv`, also after the data ends. An acquirer that has not yet listed is one of them. A single candidate gets the row.
- **With several**, the exact company name decides (A6, answer 11). If it fits more than one, the one whose ISIN traded under the symbol on that session gets the row.
- **Otherwise** the run aborts if any candidate is in scope (`UNMATCHED_SYMBOL`). A row that reads only as "no effect" needs no owner and is logged.
- **A typed record** has no company name. It goes to the ISIN it states, else with the export row it quotes. If it does neither and the symbol had several holders, it aborts as above.
- **A problem** belongs to the company it was found on, whatever symbol it is shown under.
- The acquirer of a swap follows point 3, and an open case still reaches every company its symbol can mean (A11 17).

5. **Missing links.**
   - An ISIN that goes on trading under a symbol that `symbolchange.csv` does not link to its earlier one, or not from that date, aborts if in scope (`UNMATCHED_SYMBOL`).
   - A symbol that goes on with an ISIN no file links aborts if in scope (`UNEXPLAINED_ISIN_CHANGE`).
   - No name is valued at 0 for either reason.
   - For a missing symbol link only, the two raw checks of A2 are run on the ISIN's rows under all its symbols. A2 rules out the ISIN chain there, which would hide the very names this point is about.

13. **A cash or cancellation record on a name that keeps trading** aborts (A6, answer 2), whoever had its symbol before.
16. **Rows under the acquirer's symbol before its listing** that belong to the old company, by the points above, are the old company's. They do not abort.

## Action rows

6. **A row with ex-date "-"** is always logged. If its text can change a holding or a price, or cannot be read, the run aborts if a company the row can mean is in scope at any time (`UNDOCUMENTED_EVENT`). It is cleared by a sourced typed record that quotes the row and gives its ex-date, or by a sourced no-effect record that quotes it. If its export file covers only dates after 31 March 2023, it is only logged.
   **A new ISIN that trades only in series BZ** is an ISIN change like any other.
8. **Compound rows.** A typed record of any type that quotes a row naming more than one event names the part it covers, in the row's exact words. The parts nobody names are read from the text and still count. If a record names no part, or what is left cannot be read, the run aborts if in scope (`MISSING_TERMS`). This replaces A5 §5 for compound rows.

## ISIN changes

12. A split or other share-count event is **known only from an ISIN change** if a sourced, continuing ISIN link of the company has no share-count action, capital reduction or scheme row of that company within 60 days (the distance of A3 §11).
   - For a swap or cash record it puts the terms in doubt and aborts (`MISSING_TERMS`). `basis_confirmed` clears only changes up to and including the effective session or, for an acquirer under A10 §2, up to and including `F` (A11 9).
   - For a held or ranked name it aborts (`MISSING_ACTION`; A2 §3, an action missing from the export).
   - It is cleared by a sourced record that gives the share-count action, or by an official document that says the ISIN changed with no change in the share count.

## Cancellations

11. **Cash of a capital reduction** is kept if its effective session is before that of the cancellation. From the cancellation the shares, delivered or not, are worth 0. No valuing close is needed. This is an exception to the last bullet of A9 §10, for a company's own reduction followed by its cancellation only.
   On the same session the run aborts (`SAME_DAY_ORDER`). The same abort applies to a reduction on the session of a swap that names the company itself.

## Left as it is

15. An old cash reduction can block a later merger. That aborts, so it is safe.

## Record format

- `terms/actions.jsonl`: optional `part` (point 8) and `isin` (points 4, 5, 14). A no-effect record that quotes a row with ex-date "-" needs no `ex_date`.
- `terms/cessations.jsonl`, `confirmations.jsonl`, `reviews.jsonl`: optional `isin`, that of `security` or `symbol`, not of the acquirer.
- `terms/isin_links.jsonl`: optional `count_unchanged`, the official document that says the share count did not change (point 12).

## Readings

The readings on points 4, 5, 8 and 11, the one on face values and those marked *(review)* were added while the code was written and reviewed, still before any #17 result. Where there was a choice, the one that aborts was taken.

- **2.** The replaced company is in scope over the same dates, for a swap and for a cash record, because A9 §9 covers its events too.
- **6.** One record clears one row. If two rows with ex-date "-" have the same symbol and text, each needs its own record, in one export file or in two: nothing shows that they are one row *(review)*. A record that quotes a dated row clears that row only. A record for a row without an ex-date does not replace a dated row of the same type on its date: that row needs a record too (`MISSING_TERMS`). A record that states the ISIN of a company the row cannot mean does not clear it *(review)*.
- **4.** A faulty typed record (no source, no date, a missing term) is a problem of every company its symbol can mean, whatever ISIN it states. If the one company the name fits had stopped trading for good, and another that no list names traded under the symbol that session, the row has no single match.
- **4, stated ISIN.** Under a symbol with several holders, a record that states the ISIN of a company that first trades only after the record's date aborts for every holder *(review)*.
- **4, face values.** The face value behind a dividend in per cent (A5 §9) comes from that company's own rows only. A split, a reduction or an ISIN link for a split, consolidation, face-value change or capital reduction that no export row dates (for a link: within 60 days) leaves the values unknown, so an earlier dividend in per cent needs a typed record (`MISSING_TERMS`).
- **5, 13.** A company that goes on under a symbol no file links after a swap, cash or cancellation record took effect is in scope if it was held.
- **8.** A text that cannot be read may name more than one event, so a record that quotes it names its part as well, which may be the whole text. A part is bounded by the ends of the text or by a separator. A part of a text that can be read is one event, not two. A no-effect record on a row that names a meeting and one event names its part too. Two parts of one row with the same type are two events, not a duplicate or a revision; one record must cover both, else it aborts *(review)*.
- **11.** A cash reduction on a name that kept trading is an ordinary action (A5 §1): its cash was reinvested in the shares, and a later cancellation takes it as well. An execution between a reduction and the cancellation still needs a close for the new shares, because the cancellation has not happened yet. New shares still dark at the mark and cancelled by the end of the data are worth 0, delivered or not (A2 §1, terminal rule 1). If another record with proceeds follows the company's own reduction while its new shares are undelivered, or dark at the mark, the run aborts (A9 §10). In the sensitivity, shares that resumed are sold at their last close, before the cancellation (A2 §1). A split after the reduction does not multiply its cash *(review)*.
- **12.** For new shares undelivered at the mark, an ISIN change counts up to the later close that values them *(review)*. A rights issue or demerger does not explain a link of another kind. For a held or ranked name the rule needs a close before the change: without one no price or volume crosses it. `basis_confirmed` settles the terms of a record, not the price and volume history of a name that is then held.

## Answers of 28 December 2026

Given by Sam, the owner, on 28 December 2026, after the mutation check of PR #66, before the code that applies them and before any #17 result. Where an answer differs from the text above or from an earlier amendment, the answer applies.

1. **A new ISIN only in BZ** (point 6). Stop. A new ISIN that no file links is an unexplained ISIN change (`UNEXPLAINED_ISIN_CHANGE`), also when it trades only in BZ from before the first ranking year.
2. **Rows under a later symbol** (points 4, 5, 14). A row can mean every company that ever had its symbol or an earlier symbol that `symbolchange.csv` links to it. Then point 4 applies: the exact company name decides, otherwise stop. A typed record without an ISIN stops if several companies are possible.
3. **A capital reduction with cash between the last rebalance and the mark**, on a held company that goes dark and trades again before the mark. It is booked normally, as between two rebalances (A5, last case).
4. **A swap and a cancellation of the same company.** Stop (`CONFLICTING_EVIDENCE`), whether or not a rebalance falls in between. For a swap record this replaces A2 §1, "Documented cancellation overrides any merger or delisting label".
5. **A capital reduction after the mark.** This changes the last case of A5. For a company still dark at the mark, documented cash from a capital reduction resolved by 31 March 2023 counts as well as the first close. Example: 100 before; 30 in cash and one new share; first close 70. The value is 100, not 70. The cash is never counted twice.
6. **A record that says "cancelled without consideration" but states cash above 0.** Stop (`CONFLICTING_EVIDENCE`).

Readings of these answers, added on the same day before the code. Where there was a choice, the one that aborts was taken.

- **1.** The change is a problem on every session on which the new ISIN trades, not only on its first. It stops the run if the company is in scope on one of them.
- **2.** The dates of the symbol changes do not narrow the companies: whoever had an earlier symbol counts, also if it took that symbol after another company had moved on. A typed record that quotes an export row still goes with that row, if point 4 gives the row to one company. The reading on point 4 about a company that no list names holds for the earlier symbols too.
- **3.** The new shares that the reduction itself delivers at the mark are not "shares bought or delivered on or after the effective date" (A9 §10). Shares from any other record still are.
- **4.** The order of the two records does not matter, and one session for both is no exception. "Cancellation" includes a reduction with no new shares and no cash (A6, answer 2).
- **5.** A4 §9 gives the value: the cash plus the new shares per old share at the close that values them, which has to come within 5 sessions, else the run aborts as before. If the first close after the mark comes before the reduction, that close still holds the cash, so only the close counts. If the company trades in the 5 sessions after the reduction, it is an ordinary action (A5 §1): its factor already holds the cash, so nothing is added. A share date after the first resumed trade aborts, as in the rest of the last case.

Where this file conflicts with the protocol or Amendments 1 to 11, this file applies.
