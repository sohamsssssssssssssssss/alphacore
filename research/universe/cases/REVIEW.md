# Offline review of the 147 cases

## 30 December 2026 draft

| Result | 29 December baseline | Current draft |
|---|---:|---:|
| Record | 83 | 96 |
| None needed | 35 | 35 |
| Open | 29 | 16 |
| Total | 147 | 147 |

[Current open cases](not_converted.csv) lists the converter's reasons. [Company evidence](FACTS_REVIEW.md) and the [NSE page list](NSE_PAGES.md) document outstanding checks, including for companies with a draft record.

The converter is unchanged. The case input SHA-256 is `60564b14a2697c45fe48b8f32403e4c9428a7c7795e121b473a56577547d0393`.

## 29 December 2026 baseline

The draft uses converter 731d9b2 with cases 7647370. No market files or real run.
[PR #62 comparison](pr62_comparison.csv) gives each case, the rule or missing evidence and the records withheld.
The baseline reasons are in the 29 December comparison.

| Result | PR #62 | Amendment 12 |
|---|---:|---:|
| Record | 84 | 83 |
| None needed | 35 | 35 |
| Open | 28 | 29 |
| Blocked | 0 | 0 |

All 28 previously open cases remain open. A10 §6 now writes each unresolved case to open_cases.jsonl.
DALMIABHA is the only case that moved from a record to open.

Under A2 §§1–2, a verified suspension supports carrying a frozen holding. If no payment to holders is documented, the terminal rule applies. A10 §6 still covers missing facts about known events.
All 32 affected companies retain their [42 suspension records](suspension_evidence.csv), identical to PR #62. Ten have two episodes. Each cited file matched its SHA-256. The saved text matched 41 quotes, including SHILPI on 16 May 2019. The TULIP notice on page 1 confirms 9 September 2014 by image. In worksheet 3, KGL cell E6 uses shared string 159 (13-Apr-21) and FRETAIL E21 contains serial 45506 (2 August 2024, after the window). These records establish no payout, swap or cancellation.

Of the 83 retained cases, four add exact A12 §8 words to six actions. JSWENERGY quotes the zero in the export but the document gives 0.50. NFL names the whole unreadable row. LAKSHVILAS and SINTEX separate the dividend from the rights. DISHMAN and GDL add first listing dates and sources for DCAL and GATEWAY from the NSE equity list. The records for the other 77 cases agree. All 35 cases requiring no record agree.

## Evidence

[Corrections](quote_fixes.csv) traces the 28 misses in [the original review](quote_review.csv). The latter and [the original missing-quote list](populated_facts_without_quotes.csv) preserve the earlier findings.
Nineteen terms dates and POLARIS's announcement date have their own same-file page and quotation. PUNJLLOYD page 8 dates the order. BHARATFIN page 1 says 8,96,17,781. VIDEOIND worksheet 4 cell F6 points to shared string 205. Its text and spreadsheet date still disagree.
JSWENERGY's dividend evidence replaces the generic AGM quotation. NFL gave only a deadline. SHILPI's column is liquidation. The general heading, dissemination-board text and delisting notice did not independently prove compulsory delisting, holder consideration or non-resumption. Those four unsupported citations were withdrawn.

[Search history](search_log.csv) transcribes prior finder and checker logs from case-docs/out for the 27 unquoted outcomes and DALMIABHA. Of the 27, 20 have suspension records under A2 §§1–2 and six need no record under A2 §1 (rename or no cessation). OPTOCIRCUI was already open in PR #62 because weekly trading resumed and the later stop date is missing.
DALMIABHA's saved SEBI scheme (371a07285a06768f.pdf, p. 20 §13.3.1) states 5,69,00,220 shares both before and after the face value falls from Rs 10 to Rs 2. The NSE letter (f826a8116cfc248e.pdf, p. 1) dates implementation to 30 October 2018. Neither quotation separately dates the reduction. The combined claim remains unresolved.

## Image audit

[Audit ledger](image_audit.csv) links all 920 original paths to their saved pages. All 920 SHA-256 checks passed. Commits f325720 through f877f52 and quote_review.csv record image transcriptions alongside values already in the dataset. They do not establish the exact viewer, OCR method, or order of viewing and recording for each page. Original blinding is unknown. In particular, 14 JSON and six CSV entries have no native page image.

Using Python Random(2026) on the original review in file order, choose one image-labelled row apiece from ZIP, PDF, JSON and DAT in that order, then sample 56 from the remaining rows without replacement. The draw gave 45 ZIP, 11 PDF, three JSON and one CSV. The sampling unit was a citation. Compare the current quotation at that path, since the original_quote column predates corrections.

PyMuPDF rendered the 56 cited document pages in grayscale at 180 dpi. Tesseract wrote whole-page readings without receiving the stored quote or value. The four structured sources were snapshotted first, then decoded and compared directly. A second check rendered the suspension announcements and equity-list row at 150 dpi for OCR. The blind step was automated. The later visual checks were unblinded.
The quoted figures agreed. Seven OCR discrepancies were resolved from images. SUNDARMFIN, GRASIM, JSWENERGY and ORIENTBANK had ordinal suffix errors. NFL had currency sign errors. JSWISPAT had broken line order and a comma for a dot in 18.06.2013. VARUNSHIP had a bracket misread as a parenthesis. The ledger identifies the exact paths. No incorrect figure triggered a full reread.

A matching quotation alone cannot establish every assertion attached to it. For review, LITL and SBT document a delisting or trading stop, which alone cannot prove trading never resumed. JSWENERGY's payment deadline does not establish an actual payment date. These fields are unused in the draft. The WIPRO quotation gives the option ratios but does not by itself prove eligibility or the default. No decision on those additional claims was assumed.
