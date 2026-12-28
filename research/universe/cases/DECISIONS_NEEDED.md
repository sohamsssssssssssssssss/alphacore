# Test #17: choices the rules do not settle

This historical list covers PR #62. See the [current review](REVIEW.md) for the later changes.

Prepared 26 December 2026. No prices were read and nothing was run. Nothing here has been decided: each case below is in the PR #62 version of `not_converted.csv` (or, for category 9, has a record that may stop the run).

**What "no record" costs.** The converter writes all of a company's records or none, so an open case also loses its suspension record. In a run, a name in scope with no record either aborts or is carried to the terminal mark (Amendment 2 section 1, "Terminal mark" and "Evidence"). Which names are in scope is not known and was not looked at.

## 1. Exit offers: which day is the "offer payment date"?

**Question.** A holder is assumed to tender in a voluntary delisting. The documents give a payment date for offers made during the bidding, and a later exit window for holders who did not bid. Which date makes the cash usable?

**Rule.** Amendment 2 section 1: "documented exit price, assuming the holding is tendered, from the delisting date", usable from the "offer payment date".

**Options.** (a) The book-building offer's payment date, before delisting; usable from the delisting date. (b) The first exit-window payment date the documents state. (c) Leave open.

**Companies.** ESSAROIL, FKONCO, HEXAWARE, POLARIS.

**Recommendation.** (a). The rule names the *offer* payment date and assumes the holding is tendered, which means tendered in the offer. **Against:** the value starts at the delisting date, and a holder who is assumed to tender only then could not have been paid on a date already past; (a) gives the portfolio cash earlier than such a holder had it. POLARIS has no calendar date for the window at all, so (b) leaves it open.

## 2. An extra payment announced after the exit

**Question.** Holders who had already exited were later promised Rs 75.48 a share more. Is it part of the exit price?

**Rule.** Amendment 2 section 1: "documented exit price". Amendment 4 decision 10: "Documented consideration counts if the legal effective date is on or before 31 March 2023 and its terms are documented. Proceeds may arrive later."

**Options.** (a) Exit price only. (b) Add it, payable when documented. (c) Leave open.

**Companies.** ESSAROIL.

**Recommendation.** (a): it was not the exit price on the delisting date, and a record holds one amount and one date. **Against:** it is a documented payment to the same holders for the same shares, and decision 10 says proceeds may arrive later.

## 3. A resolution plan cancels the shares: on what date?

**Question.** The documents show the plan approval and, later, the delisting. None states the day the shares were legally cancelled. Which date does the zero start from?

**Rule.** Amendment 2 section 1: "Equity cancelled without consideration: 0 from the legal effective date"; "Compulsory delisting: the delisting label sets no value"; "Conflicting or insufficient official evidence about an event, its terms or its dates aborts."

**Options.** (a) Leave open. (b) The delisting or withdrawal date. (c) The plan approval order date.

**Companies.** AMTEKAUTO, CASTEXTECH, DHFL, KWALITY, SINTEX, UTTAMSTL. KWALITY's order also cancels the shares for a consideration "if any", which is neither a documented nil nor an amount.

**Recommendation.** (b) as a stated rule, only where an exchange notice ties the withdrawal to the approved plan: from that day the holding cannot be sold. **Against:** it dates a legal fact from a listing event, which the rules refuse to do for value; for KWALITY the order is about two months earlier than the date held. KSK and LAKSHVILAS have documents that date the cancellation and have records.

## 4. A merger that pays two things

**Question.** Holders got the acquirer's equity and also a second security. A swap record holds only the acquirer's shares and cash.

**Rule.** Amendment 2 section 1: "swap ratio × acquirer as-traded close". Amendment 5 section 1 covers a distribution on a name that *keeps* trading; nothing covers a second security from a company that stops.

**Options.** (a) Leave open. (b) Record the equity swap only, dropping the second security. (c) Value the second security (needs a new record type and a change to the loader).

**Companies.** ADVANTA (3 UPL preference shares), CAIRN (4 redeemable preference shares), GEOMETRIC (3D PLM preference or equity shares), MAXINDIA (1 Advaita share for 5).

**Recommendation.** (a) for all four, fixed before the blind check and not revisited once it shows which names matter. **Against:** (b) would let the test run and misstates only the second security; leaving them open can stop the whole test.

## 5. Cash paid by a capital reduction, with no usable date

**Question.** The holder got new shares and cash. The documents give the share date but not a settled date for the cash.

**Rule.** Amendment 2 section 1: "documented new shares per old share and any documented cash", usable from the "proceeds-availability date for cash".

**Options.** (a) Leave open. (b) Use the payment date a document states for CASTROL (10 March 2014) as its availability date. (c) Use the share date.

**Companies.** CASTROL, SUPPETRO.

**Recommendation.** (b) for CASTROL, if Sam accepts that a stated payment date is an availability date; SUPPETRO stays open. **Against:** the readers treated "payment date" and "availability date" as different fields and did not find the second.

## 6. A legal date the documents do not give

**Question.** An effective date, or the day new shares could be used, is not in any official document found. What then?

**Rule.** Amendment 2 section 1: "insufficient official evidence about an event, its terms or its dates aborts." This is settled for a name in scope; the choice is only whether to search further.

**Options.** (a) Leave open (the run aborts if the name is in scope). (b) Search again only for names the phase 1 check lists. (c) Use the record, suspension or listing date.

**Companies.** BRFL (effective date disputed; later stop), GITANJALI (later stop), MONSANTO (share date), OPTOCIRCUI (later stop), SUJANATOW (effective date of a 1:10 consolidation), VARUNSHIP (effective).

**"Later stop".** These traded weekly after their suspension. The loader treats a suspension as over once the shares trade, so the final stop needs its own dated record. The exchange's sheet gives only a "last day of trading"; the next session is an inference. For 11 other such companies a notice states the date and both records are written. JBFIND's later stop falls after 31 March 2023, so it does not count.

**Recommendation.** (b). **Against:** phase 1 then tells whoever searches which names matter. (c) is a nearby date and is not proposed.

## 7. A dividend row with no amount that the documents place elsewhere

**Question.** The export has a dividend row without an amount. For one company the documents say none was declared; for the other they give a later ex-date than the row, and the export has a second row on that date.

**Rule.** Amendment 5 section 20: a row with no amount needs a document. Section 15: two export rows with different dates both count.

**Options.** (a) Leave open. (b) Type the row as a no-effect record (GRINFRA) or as covered by the second row (MOIL). (c) Type MOIL's amount on the row's own date, which would count Rs 3 twice.

**Companies.** GRINFRA, MOIL.

**Recommendation.** (b), written as a rule: the documents settle both. **Against:** the loader has no plain "this row is nothing" record that was tested here, and a typed record beside an export row can trigger `MOVED_EX_DATE`.

## 8. The company kept trading, but its share count or holding changed and no export row says so

**Question.** The documents show a demerger or face-value reduction. The exchange export has no row for it, so prices would not be adjusted.

**Rule.** Amendment 2 section 1: "Capital reduction: documented new shares per old share". Amendment 5 section 1: a distribution on a name that keeps trading is valued from export rows or typed records.

**Options.** (a) Leave open. (b) Write typed action records from the documents. (c) Write only the suspension record.

**Companies.** ALOKTEXT (no legal effective date either), FUTUREVENT, TUBEINVEST.

**Recommendation.** (b) for FUTUREVENT and TUBEINVEST after Sam confirms which date is the ex-date; ALOKTEXT stays open. **Against:** the documents give record dates, not ex-dates, and choosing one is exactly the nearby date the rules forbid.

## 9. The terms are restated after a share event: which document dates them?

**Question.** A company that was to be replaced, or the acquirer, changed its share count while the deal was pending. Later documents state the same final ratio.

**Rule.** Amendment 9 section 9: an event after "the date of the document that states the terms and before the effective date" puts the ratio in doubt; the record then needs "a sourced confirmation that its terms are on the effective-date basis."

**Options.** (a) `terms_dated` is the earliest document stating the recorded ratio; no confirmation (current). (b) Use a later document that restates the same ratio as `terms_dated`. (c) Name that later document in `basis_confirmed`, if its words say the basis.

**Companies.** ABIRLANUVO (Grasim split dated 6 October 2016, same day as the terms document), DISHMAN (1:1 bonus, May 2016).

A second, smaller form: INOXLEISUR and MINDTREE have several documents with the same ratio and no share event between them. The converter and the hand-written check picked different ones. The exchange export shows no share event of either side between those dates.

**Recommendation.** (c) only if a document says in words that the ratio is on the post-event shares; otherwise (a), and accept the abort. **Against:** the ratios are evidently final, and (a) may stop the test over them.

## 10. A payment stated only as a total

**Question.** The documents give one total for all public holders and a range of payment days, not an amount per share. Does dividing the total by the share count give a documented amount?

**Rule.** Amendment 2 section 1: "documented payout from its legal effective date", and "Conflicting or insufficient official evidence about an event, its terms or its dates aborts." Amendment 4 decision 10 counts consideration only if effective on or before 31 March 2023.

**Options.** (a) Leave open. (b) Treat as after the window (the date held, 21 February 2025, is the delisting date) and write only the suspension. (c) Divide the total by the shares it was stated against (Rs 0.14 crore over 54,19,33,497 shares).

**Companies.** JPINFRATEC.

**Recommendation.** (a). The plan was approved on 7 March 2023, inside the window, so (b) could be wrong, and (c) is a number no document states. **Against:** the amount is a small fraction of a rupee, so (c) could not move a result by much and (a) can stop the run.

## Settled by the rules, but likely to stop the run: swaps that traded on after the effective date

**Rule.** Amendment 7: a sourced swap record "on a name that keeps trading aborts the run if the name is in scope"; keeping trading is "any valid observation after the effective date and no later than the terminal mark."

**What the documents show.** For these swaps, effective inside the window, the stated last trading day is later than the effective date. No prices were read.

With a record: ABIRLANUVO, CAPF, DALMIABHA, DISHMAN, GDL, GSKCONS, GUJRATGAS, INGVYSYABK, JSWISPAT, RANBAXY, TATASTLBSL, TECHNO, WYETH.

Open, and the same would apply: ADVANTA, CAIRN, GEOMETRIC, MAXINDIA, MONSANTO.

This is the registered rule, so nothing is proposed. It is here because it covers many of the mergers: if the run or the blind check reaches one of them, the run stops. Which of them are in scope was not looked at.

## For information: acquirers not yet listed on the effective date

The loader looks for the acquirer on the effective date, and Amendment 4 decision 8(b) allows "its first valid close within the next 5 sessions, else abort". The documents show DCAL (DISHMAN) listing on 21 September 2017 for an effective date of 17 March 2017. They also give share-listing dates well after the effective date for DALBHARAT (DALMIABHA), GATEWAY (GDL), GUJGASLTD (GUJRATGAS), MAXHEALTH (MAXINDIA) and TECHNOE (TECHNO), without saying whether the acquirer's shares already traded. No change is proposed.

## Settled by the rules, not asked

| Point | Rule |
|---|---|
| Delisting or liquidation label with no documented payment: the choice of label changes nothing | A2 §1: "the delisting label sets no value. Only a documented payment to holders counts" |
| A valuer's "fair value" (GEODESIC, KEMROCK, MANPASAND, ORBITCORP, SHRENUJ) is not a payment | A2 §1: "an announced or valuer price alone does not" |
| Shares of a demerged company received by a holder who keeps the old shares | A5 §1 |
| Dividend and rights on one day | A5 §17 |
| Two export rows with different dates both count (BEL) | A5 §15 |
| A cancellation under a plan approved after 31 March 2023 does not count: only the suspension is written (JMTAUTOLTD, PUNJLLOYD, RELCAPITAL, ROLTA, SREINFRA) | A4 decision 10 |
| A later stop after 31 March 2023 needs no date (JBFIND) | A4 decision 10 |

## Disputed or missing fields: which change a record

| Field | Changes the record? |
|---|---|
| `announced_date`, `event_type`, `last_trade_date`, `record_date`, `allotment_date`, `basis`, `acquirer` (name), `trading_resumed`, `listing_date` | No. The loader does not read them (`announced` is optional, and A9 §9 says it "is not used" for the share basis) |
| `cash_per_share`, `cash_available_date` | Only where a payment is documented or claimed. Liquidation and delisting cases with none get a suspension record only |
| `terms_dated` (COREEDUTEC, COX&KINGS, DRDATSONS, ELDERPHARM, FRETAIL, GAMMONIND, SHILPI, SHREEASHTA) | No. These have no terms to date |
| `effective_date` | No for KGL, MERCATOR, NITINFIRE (suspension only). Yes for category 6. No for PUNJLLOYD (plan approved February 2026) |
| `shares_available_date`, `swap_new_shares`, `acquirer_symbol` | Yes (categories 6 and 8) |
