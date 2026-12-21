# Amendment 3 to the point-in-time 12-1 momentum protocol

Written 2026-12-22 (IST), before any #17 data download or run. Evidence, at `origin/main` commit `5bd2515`: the #17 snapshot directory `data_snapshots/nse500-pit-2013-2022/` is absent, and so are `research/momentum/pit/result.json`, `RESULT.md` and `ABORT.md`.

## Reason and scope

Building the data layer (PR #37) showed cases that [Amendment 2](MOMENTUM_12_1_PIT_AMENDMENT_2.md) ("A2") does not decide. The code stopped on them as `AMBIGUOUS_RULE`. This amendment decides them. The signal, top fifth, weights, costs, bootstrap settings, pass bar and predictions are unchanged. Where this file conflicts with the protocol, Amendment 1 or A2, this file applies. "Abort" and the scope of per-security aborts are as in A2, except where §10 says otherwise.

## 1. Weekend special sessions

Adds to A2 §§3 and 5.

- A weekend special session is not a session for signals, ADV, ranking, execution or valuation.
- Its official bhavcopy is loaded only so that the next `PREVCLOSE` check can compare against the latest official close, weekend included.
- `P` stays the last weekday-session raw close.
- If `PREVCLOSE` does not match `P` and no weekend file explains it, the existing abort applies.

## 2. No trade since an event

Adds to the A2 §3 cross-check.

- The `PREVCLOSE` check accepts either the unadjusted last raw close or the same close adjusted for the intervening events, within 0.5%.
- Which one matched is logged.
- Factors still use `P` as defined in A2.

## 3. Several cash dividends on one ex-date

Adds to A2 §3.

- Distinct dividends are summed: `f = 1 − (D1 + D2 + ...) / P`. The sum must be below `P`.
- Rows with the same type and amount are duplicates and count once.
- Same type, different amounts and no dated revision: abort.

## 4. Demerger with another event

Adds to the A2 §3 demerger row and replaces A2 §3 "Same-day events" for this case.

- It applies to another event on the demerger's ex-date, or before the delayed open.
- `OPEN / P` covers the full price effect of all of them, and the holding multiplier is its inverse.
- No separate price factor is applied for the others.
- Their share-basis factor is still applied to the ADV share conversion.
- Each case is listed.

## 5. Close without open before a delayed open

Adds to A2 §3 "Demerger and scheme open". A valid close but no valid open before the delayed open: abort.

## 6. Three or more same-day events

Narrows A2 §3 "Same-day events". For three or more events on one ex-date that include a split or bonus, the documented order and the share basis of every dividend are required, else abort. Demergers follow §4.

## 7. Ex-date on a non-session

Adds to A2 §3. Use the next session.

## 8. Row selection

Replaces A2 §2 "use EQ, else BE, else BZ". A2's "Two rows in the same series on one date: abort" stays.

- Use the first valid row in the order EQ, BE, BZ.
- Two ISINs of one security in the same series on one date: abort.
- Two securities sharing a symbol on one date: abort.

## 9. Two predecessors, one successor

Adds to A2 §6. Neither history carries over.

## 10. Unmatched action rows

Replaces A2 §3 "Unmatched or ambiguous: abort."

- Abort only if the row's symbol (through `symbolchange.csv`) or company name matches a security on any monthly list or in the frozen list.
- Otherwise log the row and continue. Report the count of logged rows and list them.
- Company names match exactly after normalising case, punctuation and Ltd/Limited.

## 11. Moved ex-dates

Adds to A2 §3 "Duplicate or revised records". Two records for one security with the same type and the same terms, with ex-dates within 60 calendar days:

- a dated official revision: keep only the revised record;
- official evidence that they are separate events: keep both;
- neither: abort.

## 12. Action coverage

Replaces the check behind A2 §3 "Coverage". Action inputs must cover 1 April 2012 through 31 March 2023 by date, not only by year.

## Readings recorded from the first build

- "Listed" (protocol §3) is the first to the last observed close. It is used only as a coverage check.
- A change notice matches if it is effective after the previous list and no later than the current one.
- An ISIN link needs a sourced capital-event record.
- A held name with an unreviewed price gap over 40% aborts.

## Readings where the decisions above do not say

Each is fixed here, before data. Where there was a choice, the one that aborts was taken unless the text of a decision or the arithmetic settles it.

- §1 and §2: with a weekend close `W` for the security after its last weekday close, `PREVCLOSE` may match `P`, the last raw close, or `W`, each as A2 §3 allows (`W` also against the documented factor, and also adjusted for events after the weekend). The unadjusted last raw close is accepted only at a ratio of 1, not at the day's factor.
- §3: with several dividends on one ex-date, each needs a stated type (interim, final, special). An unstated type cannot be told apart from a duplicate: abort.
- §4: an event dated on the delayed-open day is also covered, because that open already includes it. A2 §3's direction cross-check stays in force, on the combined share-basis factor at the open used. A companion event that A2 §3 does not support (a distribution in kind, partly paid rights or an unlisted kind) still aborts, as does a share-basis event with missing terms.
- §6: events are counted before dividends are summed, so two dividends and a split are three events. A "pre" dividend ordered after the split or bonus, or a "post" one ordered before it, is conflicting evidence: abort.
- §9: "neither history" means the successor starts a new security.
- §10: a matched row aborts whether or not the security is in A2's per-security scope, because the decision sets its own test (on any monthly list or the frozen list), which is wider than that scope. An unmatched row with an ex-date before 1 April 2012 or after 31 March 2023 is logged whatever it names, because no price in the window can take its factor. The frozen list holds symbols only, so it is matched by symbol. A PDF list row has no delimiter between company name and industry; the industry is stripped using the industries seen after "Ltd" in the same file, and a row that still cannot be split is matched by name prefix.
- §11: "same terms" compares the share ratio, the rights issue price and the cash amount, not how the source wrote them, and ignores the report-only special-session field; an unstated dividend type matches any type. A revision counts only if it was announced before both ex-dates; a record that claims to revise another without that evidence aborts. A record that a dated official revision says it replaces is dropped even if its terms also changed. Evidence of both a revision and separate events for one pair: abort.
