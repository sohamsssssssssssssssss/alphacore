# Amendment 5 to the point-in-time 12-1 momentum protocol

Written 2026-12-22 (IST), before any #17 price data download or run. Evidence, at `origin/main` commit `1450081` and in the local checkout: the #17 snapshot directory `data_snapshots/nse500-pit-2013-2022/` is absent, and so are `research/momentum/pit/result.json`, `RESULT.md` and `ABORT.md`.

## Reason and scope

A text-only pass of the code's `purpose_kinds` over the committed official exports (`data_snapshots/pit-universe/raw/corporate-actions/nse-2013.csv` to `nse-2023.csv`), for the 844 symbols in the six saved index lists, found:

- 136 equity rows it cannot read: typos (Annaul, Divdend, Dividned, Divided), "(Book Closure Dates Revised)", "Fv Splt Frm Rs 10 To Rs 2", E-Voting, plain "Scheme Of Arrangement" (22), and real events with no rule: bonus debentures, bonus preference shares, distribution of another company's shares, CCD offers, partly paid rights.
- About 7,500 dividend, split, bonus and rights rows whose terms must be typed by hand; about 7,495 have terms in a regular pattern.
- Rows it reads wrongly without saying so: "Annual General MeetingDividend - ..." reads as no effect, so the dividend is dropped, and "... Per Share Special Dividend ..." with no separator reads as one dividend.

No price, factor, return or performance number was computed from any real file.

The signal, top fifth, weights, costs, bootstrap settings, pass bar and predictions are unchanged. Where this file conflicts with the protocol or Amendments 1 to 4, this file applies. "A2", "A3" and "A4" are those amendments. "Abort" and the scope of per-security aborts are as in A2.

## Decisions

1. **Value distribution.** This extends the A2 §3 demerger row, with the same limitation, the same 5-session delayed open and the same report. `f = OPEN(ex-date) / P` also applies to:
   - a scheme of arrangement or amalgamation row on a name that keeps trading, unless an official document shows it changes nothing (`f = 1`) or gives exact share terms;
   - bonus debentures, bonus preference shares, distribution of another company's shares, and any other distribution in kind;
   - partly paid rights, and rights to convertible or other securities;
   - a capital reduction with cash on a name that keeps trading.

   If `OPEN / P` is below 0.5 or above 2 and the effect on the share count is undocumented: abort. These rows replace the matching A2 abort rows.
2. **Name-month with no valid observation.** A source starting inside that month is enough if there is no valid observation from its start to the month's end.
3. **Swap.** Where the substitute acquirer close (A4 §8b) falls on or after an execution day, at that open the name is still carried at its last valid close. The swap value applies from the day of the substitute close.
4. **Terms read from `PURPOSE`.** The official export row is itself a source (file hash and row). Read deterministically: dividend rupees per share, split or consolidation face values, bonus ratio, rights ratio and price or premium (premium plus face value). In a per-share dividend, a number without a currency sign is rupees (this replaces the A2 currency-unit rule). A percentage dividend still needs the face value on the ex-date. No amount in the text: a documented record is needed, else abort if in scope.
5. **Override.** A typed, sourced record for a row overrides the text reading. Both are logged.
6. **Review flags** in phase 1, each needing a sourced confirmation if in scope: a dividend above 20% of `P`; a split or bonus ratio above 20; two readings of one row that disagree.
7. **Reading table.** A committed file maps an exact `PURPOSE` string to corrected text, for spelling and formatting only. It may not add or change an amount, ratio or event type that the original text does not show. It is fixed before any price is loaded and its hash goes in the run record. General normalisation is preferred (strip "(... Revised)", collapse spaces, known spellings), and the table covers the rest.
8. **No effect:** E-voting, annual closure, and record-date or registrar changes.

## Readings where the decisions above do not say

Each is fixed here, before data. Where there was a choice, the one that aborts was taken unless the text of a decision or the arithmetic settles it.

- §1, bound: the 0.5 and 2 limits apply to the cases listed in §1. A demerger under the A2 §3 row is unchanged.
- §1, "keeps trading": a valid observation on at least one of the 5 sessions after the ex-date session (the effective date, for a reduction). A trade on the ex-date alone is not enough: A4 §9 values a frozen reduction from that close. (Corrected on 2026-12-22, before any price data: the first wording also counted the ex-date, which left A4 §9 no case.) For a scheme row on a name that does not, a cash, swap, cancellation or reduction record effective within 60 days governs and the row is not read; without one, the delayed-open rule aborts. A capital reduction with cash on a name that does not keep trading stays under A4 §9.
- §1, share count: it is documented when a sourced record gives old and new shares. The share-basis factor for the ADV conversion is then old / new, else 1.
- §1: partly paid rights and distributions in kind on a demerger's ex-date are covered by its `OPEN / P` (A3 §4) and no longer abort.
- §4, rights: a premium or "at par" price needs the face value from a dated document (A2 §3). The export's `FACE VALUE` column is not used.
- §4: a text is read only if every word and number in it is accounted for. Malformed numbers ("0..30", "0 .70") are not repaired. A dividend "pursuant to scheme" has two possible types and needs a typed record.
- §4, dividend types: the types are interim, final and special (A3 §3); ordinals do not make a new type. Two dividends of one type in one row need a typed record. A row with an unstated type and another dividend aborts, as in A3 §3. "Including special dividend of ..." is part of the amount already stated.
- §5: a typed record replaces the text reading of the same security, ex-date and type. A typed record that quotes the row's `PURPOSE` replaces that row's whole reading, whatever its type. Without the quote, a type the text does not name stays a mismatch (A4).
- §6, "two readings": the text reading and a typed record for the same row that disagree. The typed record applies, its source is the confirmation, and the disagreement is listed.
- §6: the dividend test uses the sum of the text-read dividends on that ex-date. The ratio is new shares per held share for a bonus, and the larger of `f` and `1/f` for a split. A confirmation is a sourced record naming the security, ex-date and flag.
- A3 §11 (moved ex-dates) applies to text-read records.

## Decisions added on review

Added 2026-12-22 (IST), before any #17 price data download or run, after the audit of the rules above left 186 rows needing a typed record and 10 unreadable. The #17 snapshot directory `data_snapshots/nse500-pit-2013-2022/` is still absent. Signal, costs, statistics, pass bar and predictions are unchanged.

The "keeps trading" reading under §1, as corrected, is confirmed.

These decisions replace the matching "Readings" above: that a premium or "at par" price needs a face value from a dated document and the export's `FACE VALUE` column is not used; that malformed numbers are not repaired; and, under dividend types, that a row with an unstated type and another dividend aborts. They also replace the A2 §3 and A3 §6 abort for the case in decision 11.

### Evidence on the `FACE VALUE` column

Over the committed exports `nse-2013.csv` to `nse-2023.csv`, `FACE VALUE` on the 323 split rows with readable terms equals the new value in 289, the old value in 2 and another value in 32. Over `nse-2013.csv` to `nse-2026.csv` the counts are 484 rows: 443, 4 and 37. Of 2,852 rows dated before a later split of the same symbol, 2,846 show the value after the last such split. So the column is the value at export time, not on the ex-date.

The exports for 2024, 2025 and 2026 were already committed, retrieved 2026-12-21; nothing was downloaded for this section.

### Decisions

9. **Face value on the ex-date.** The face value on date `d` is the "from" value of the security's first split or consolidation row after `d`. If there is none up to the export's retrieval date, it is the `FACE VALUE` column. Check: following the split chain forward must end at the column value, else a document is needed. This applies to rights at a premium or at par and to percentage dividends.
10. **Dividend with no stated type next to another dividend.** In the same row: a separate payment; sum them. In different rows on one ex-date with different amounts: separate payments; sum them. In different rows with the same amount: document needed. A row with no amount is ignored if another row for the same security and date states the amount for that type; it is logged.
11. **Same-day cash dividend with a split, consolidation or bonus, no documented order.** The dividend is per pre-event share and is applied first. Phase 1 computes the factor under both bases; if they differ by more than 2%, a document is needed. Every case is listed with both values.
12. "Anniversary", "jubilee", "one-time" and similar dividends count as special. "Interest Dividend" is a dividend with no stated type.
13. The reading table may repair a malformed number only where one reading is possible: a doubled decimal point ("62..50", "0..30") or a stray space before it ("0 .70"). Also "9purpose Revised)", and "Agm/Spl Div- Rs.5/- Div-7.5/-" as special 5 plus dividend 7.5.
14. A document is still needed where there is no amount anywhere, for a "Per Share" amount with no event named, for "pursuant to scheme", and for anything the rules above do not cover.

### Readings of the added decisions

Where there was a choice, the one that aborts was taken unless the text of a decision or the arithmetic settles it.

- §9, chain: it is built over every split or consolidation row of the security in all exports, matched through symbol changes or by the exact company name, including rows after 31 March 2023. Rows dated after the retrieval date of the row's export are ignored. Each "to" must equal the next "from", and the last must equal the column value.
- §9, a document is also needed when: the security has a split on `d` itself; on or after `d` it has a capital reduction row, an unreadable row, or a row naming a split or consolidation without both values; two different splits share a date; the retrieval date is not recorded or the exports do not cover `d` through it; the column is blank; or a stated par value differs from the derived face value.
- §10: two rows are two rows, even with an identical `PURPOSE`: two identical rows with no stated type need a document. The same row appearing in two export files is one row. (Corrected on 2026-12-22, before any price data: the first wording counted identical `PURPOSE` strings as one row, which was not the reading that aborts.) Two dividends of one stated type in one row, or of one stated type with different amounts, still need a document (A3 §3). "That type" means exactly the same type, "unstated" included.
- §11: the two factors are `(1 − D/P) × g` (dividend per pre-event share) and `g − D/P` (per post-event share), with `D` the sum of that day's cash dividends. They differ by more than 2% when their difference divided by the smaller is above 0.02. A post-event factor of 0 or less is such a difference. The rule covers one split, consolidation or bonus. Two share events with a dividend, a bonus with a split, and a dividend with rights still need a documented order. A documented order or basis still governs.
- §12: "similar" covers only anniversary (including "anniversary celebration"), jubilee and one-time. A dividend that is both, such as "Silver Jubilee Third Interim", counts as special.
- §13: the repairs are exact entries in the reading table, not general normalisation.
- A3 §11 sees each payment of a summed dividend, with its own type and amount, not the day's total.

## Final decisions on action rows

Added 2026-12-23 (IST), before any #17 price data download or run. The #17 snapshot directory `data_snapshots/nse500-pit-2013-2022/` is still absent. Signal, costs, statistics, pass bar and predictions are unchanged.

These decisions replace: A3 §11 for two rows of the official export (decision 15); decision 10's "same amount: document needed" and the reading that two identical rows with no stated type need a document (decision 19); the reading under decision 11 that a bonus with a split, and a dividend with rights, need a documented order (decisions 16 and 17); and the last case A4 left unsettled.

### Evidence on repeated rows

Over the committed exports `nse-2013.csv` to `nse-2026.csv`, series EQ, BE and BZ: none of the 512 bonus, 486 split or consolidation and 306 rights readings has another row of the same security, type and terms within 60 days. The split count is two above the 484 first quoted because two more spellings are read now, and the rights count is below the 312 first quoted; 9 rights-worded rows are not read as rights, and none of them is within 60 days of a rights row. Of 166 rows marked with revised dates, 4 have a same-amount row within 60 days, each an interim next to an annual-meeting dividend. No same-amount dividend pair within 60 days shares a record date or a book-closure start. Such events do not truly repeat that fast, so NSE replaces a row when a date moves instead of keeping the old one.

### Decisions

15. **Repeated terms within 60 days.** Two export rows with different ex-dates are two events; both count. A3 §11 still applies between a typed record and an export row, and between typed records. Every such pair is listed in phase 1.
16. **Bonus and split or consolidation on one day, no documented order:** the factors are multiplied. A bonus `a:b` multiplies the share count by `(a+b)/b`; a split from face `O` to `N` multiplies it by `O/N`. Multiplication commutes, so `f = g = b/(a+b) × N/O` in either order. Bonus 1:1 with a split from 10 to 2: `f = g = 1/2 × 1/5 = 0.1`; one share at 1000 becomes 10 at 100.
17. **Dividend and rights on one day, no documented order:** the dividend is applied first, on the pre-rights share: `f = (1 − D/P) × r(P − D)`, with `r(q)` the rights factor at price `q`. The other order is `r(P) − D/P`. Phase 1 computes both; if they differ by more than 2% of the smaller, or either is zero or less, a document is needed. Every case is listed with both values.
18. **Capital reduction and consolidation in one row:** if one step's "to" value equals the other step's "from" value, that chain is the order (10 to 3.30, then 3.30 to 10). The reduction leaves the share count unchanged only if the text gives a face-value cut and nothing else; the consolidation changes it. Here `f = g = 1 × 10/3.30`.
19. **Two rows on one ex-date with the same amount, at least one with no type:** counted once, as one payment listed twice. If the amount exceeds 2% of `P`, a document is needed. Every case is listed.
20. **Still needing a document:** no amount or a zero amount, a "Per Share" amount with no event named, "pursuant to scheme", and anything not covered above.

**The last unsettled case** (a capital reduction with cash, no trade in the 5 sessions after it, resuming later without having been replaced): A4 §9 applies from the effective date; the resumed shares are the new shares delivered under that claim. If the terms do not allow that, abort with a normal reason.

### Readings of these decisions

Where there was a choice, the one that aborts was taken unless the text of a decision or the arithmetic settles it.

- §16 covers exactly one bonus and one split or consolidation. With a dividend as well, a documented order is still needed.
- §17 covers cash dividends and one fully paid rights issue. A rights row without a price still needs a document. A documented order or basis still governs.
- §18 applies within one row, to one reduction and one consolidation. The reduction's `f` is 1, so the order does not change the result even when the values link both ways. A reduction on its own is unchanged.
- §19 covers two rows with one payment each. Three or more rows, a row with several payments, or two different stated types at that amount still need a document. The stated type, if any, is kept.
- Last case: the claim is booked from the shares held at the effective date, and only later events apply to the new shares. It is booked in the 12-month sensitivity too, which never sees the name dark at an execution. It aborts when terms or dates are missing, when there is no close on the effective date, when the share date is after the first resumed trade, or when the effective date is an execution day. A reduction effective after the terminal mark, on a name that trades again, is valued by the first close after the mark.
