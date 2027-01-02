# Amendment 13 to the point-in-time 12-1 momentum protocol

Decided by Sam, the owner, on 30 December 2026 (points 1 and 2) and 2 January 2027 (point 3), before the code that applies it and before any #17 result. The raw #17 price files had been downloaded (A12). No result file for #17 is in the repository. The code for this amendment was written and tested on made-up markets and archives only.

## Reason and scope

Point 1 says who the holder is, which no earlier file states. Point 2 closes a fault: a cash record of 100 followed by a cancellation record of the same company, with no rebalance in between, was worth 0. Point 3 says when several official documents together show that a share count did not change.

Signal, top fifth, weights, costs, statistics, pass bar and predictions are unchanged. "A2" is Amendment 2, and so on. "Session", "scope" and "abort" are as in A2 to A12.

## 1. The holder

- The holder is an Indian resident, for every company. It is never chosen company by company.
- Where holders could choose and no rule models the choice, the default for a holder who does nothing applies.
- Existing rules stand: the holding is tendered in an exit offer (A2 §1), and a second security is turned into cash by A10 §4.
- ADVANTA and GEOMETRIC stay open until the amounts, dates and conversion terms for residents are documented.

## 2. Cash and a cancellation

- A cash record and a cancellation record of the same company abort (`CONFLICTING_EVIDENCE`), whether or not a rebalance falls between them, in either order, and also on one session. For a cash record this replaces A2 §1, "Documented cancellation overrides any merger or delisting label", as A12, answer 4 does for a swap. The scope is that of A12, answer 4.
- A12 point 11 stays: a company's own capital reduction with cash, followed by its cancellation, keeps its cash.
- The report names the company, the ISIN, both effective dates, the cash per share and the source of the cancellation record. The `CASES` file of the blind check shows only what A9 §1 allows.
- A cash record already ends the holding. If official documents later show that both events are true, the cash record stands and the cancellation is written into its sources. The payment is then kept once. This needs no new format.

## 3. An ISIN change with an unchanged share count

A12 point 12 clears an ISIN change with "an official document that says the ISIN changed with no change in the share count". Official documents may also show this together, if they state all of these, each with its own quote, page and hash:

- **a)** the old and the new ISIN, and the date of the change;
- **b)** the total share count is the same before and after the step that changed the ISIN or the face value;
- **c)** every other change in the count in the same transition is a cancellation of shares held by named group entities, not by public holders;
- **d)** the counts add up exactly: the count before, minus the named cancellations, equals the count the exchange lists after.

If any part is missing, or the sum is off by one share, the change stays uncleared and the run aborts as before (A12, 12). The rule is for every company.

**This combines documents. It is a reading, not one sentence in a document.** No single document has to say that the count per holder did not change.

## Known case

The acquirer of DALMIABHA, Odisha Cement Limited: OCLINDIA, INE00R701017, Rs 10, became DALBHARAT, INE00R701025, Rs 2, trading from 22 January 2019.

| Part | Figure | Document |
|---|---|---|
| a | both ISINs; 22 January 2019 | NSE/CML/39699 p. 2; NSE/CML/39972 pp. 1 and 2 |
| b | 56,900,220 before and after the face-value step | SEBI scheme p. 20, §13.3.1 |
| c | 42,479,273 shares of Dalmia Cement (Bharat) Limited, in the table "Promoter and Promoter Group" | NSE/CML/39699, shareholding pattern p. 3; NSE/CML/39972 p. 3 |
| d | 56,900,220 - 42,479,273 = 14,420,947 | NSE/CML/39699 p. 2; NSE/CML/39972 p. 2 |

The shareholding patterns attached to the two circulars show 14,289,698 public shares before and 14,289,698 after.

## Record format

`terms/isin_links.jsonl` is unchanged. Where point 3 is met, `count_unchanged` gives the sum and names every document it rests on.

## Readings

Where there was a choice, the one that aborts was taken.

- **2.** "Cash record" is a record of kind `cash`. A swap with cash is a swap (A12, answer 4). "Cancellation" includes a reduction with no new shares and no cash (A6, answer 2; A12, answer 4). A name that keeps trading stays under A12 point 13.
- **2, sensitivity.** It sells at the last close, before either record (A2 §1), so it has nothing to decide. The run has already stopped for the main figures.
- **3, transition.** It runs from the last count the exchange lists under the old ISIN to the first count it lists under the new one. An issue that the exchange admits separately and later is not part of it. In the known case 178,306,606 shares were allotted on 9 January 2019, the day of the reduction, and admitted from 25 January with the numbers 14,420,948 onward (NSE/CML/40037). The 14,420,947 do not include them.
- **3, date.** The date of the change is the first session on which the exchange lists the new ISIN, not the record date or the date of the court order.
- **3, a scheme as evidence.** A scheme says what shall happen. It can support part b, but the counts of parts c and d need documents of what the exchange listed.
- **3, named group entities.** The document must name the holder, show it as promoter, promoter group or group company, and show that it held the cancelled number of shares. Without all of that it counts as a public holder.
- **3, equity only.** Preference shares cancelled in the same scheme are not part of the count.

Where this file conflicts with the protocol or Amendments 1 to 12, this file applies.
