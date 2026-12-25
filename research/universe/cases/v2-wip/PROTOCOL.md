# Case documents: rules for every agent
ROOT = ~/alphacore-wt/case-docs. Work and write only inside ROOT. Never touch ~/alphacore-wt/pit-archive, ~/Downloads/alphacore, any git worktree; no git, no tests, no runner.

## Blinding
Read only: this file, your own batch file in batches/, tools/, sources/, and your own output file. NEVER open input/, batches/lead_urls.json, another agent's out/ files, PROGRESS.md, the AlphaCore GitHub repo, or any memory/claude-mem search. You must form your values from the documents alone.

## Hard rules
- Facts from documents only. NO price, return or volume data (no bhavcopy, quote or chart pages). Terms such as an exit price or cash per share stated in a document are fine.
- No judgement on how a case is treated in any test, no guess, no arithmetic to create a value. Not found = "not found", with the places searched.
- Official sources only: nseindia and its archives, bseindia, sebi, mca, NCLT/NCLAT/IBBI/BIFR/High Courts, RBI, the company's or acquirer's OWN site. A news site may only lead you to an official document; never cite it. No login, paywall, CAPTCHA, mirror or aggregator.
- Network: ONLY `python3 -I tools/fetch.py URL [--company "Name"]` (run from ROOT). No curl, wget, python requests, WebFetch or browser. WebSearch (load it with ToolSearch) is allowed only to discover official URLs; what a search snippet says is never a fact. It caches: the same URL costs nothing twice. If it says REFUSED, stop using that host and report it. Do not work around it.
- Run Python with -I.

## Tools
- tools/fetch.py URL -> JSON with `file`, `sha256`, `retrieved_utc`. A 404 is cached too: check `status`.
- tools/venv/bin/python -I tools/doc.py sources/FILE [--pages 2-4] [--grep REGEX] -> text by page (PDF, zip, HTML; OCR for scans, slow: OCR only the pages you need with --pages).
- python3 -I tools/ca.py 'SYMBOL' [from_year to_year] -> NSE corporate actions (ex-date, record date, face value, source url). Search old AND new symbols of BOTH companies.
- NSE announcements: https://www.nseindia.com/api/corporate-announcements?index=equities&symbol=SYM&from_date=DD-MM-YYYY&to_date=DD-MM-YYYY  (attachments are on nsearchives). sources/MANIFEST.jsonl lists everything already cached.

## Value formats
dates YYYY-MM-DD; numbers as plain numbers; trading_resumed yes/no; event_type one of dividend, dividend+rights, none_declared, compulsory_delisting, voluntary_delisting, liquidation, insolvency_resolution, merger, capital_reduction, suspension, rename, no_cessation, other; holder_outcome one of cash, swap, shares_and_cash, cancelled, continues, none_documented; dividend_type interim, final, unstated (only if the document's words say so); scheme_effect other_company_shares, other.
A field that cannot apply to this case (e.g. cash_per_share in a pure share swap): value "not applicable". Applies but no official document states it: value "not found".

## Reading scans
OCR text can misread digits. For any number, ratio or date taken from a page marked [OCR], look at the page: tools/venv/bin/python -I tools/doc.py sources/FILE --png N, then Read the PNG path it prints.
A manifest record with "suspect": true is probably an error page, not the document. Percent-encode & in symbols inside URLs (M%26M).

## Output: one JSON object per line, one line per case, APPENDED as soon as that case is done
{"id":..., "facts": {FIELD: {"value":..., "url":..., "page": "label", "quote": "exact text copied from doc.py output"}},
 "terms_documents": [{"date": "YYYY-MM-DD (date printed on the document)", "document": "which", "url","page","quote"}],   // EVERY official document you saw that states the ratio or cash
 "terms_dated": {"value": "earliest date in terms_documents", "document","url","page","quote"},   // "not found", or "not applicable" if the case has neither ratio nor cash
 "basis": {"value": "what an official source says about the face value / share count the ratio or cash is stated on", "url","page","quote"},  // else "not found"
 "events": [{"date","event","url","page","quote"}],   // every documented event for this company: suspension, insolvency admission, liquidation order, delisting order, scheme sanction, etc. Record all, even if two seem to conflict
 "share_events": [{"company", "symbol", "type": "split|bonus|consolidation|rights|reduction|demerger|scheme", "ex_date", "url", "page", "quote"}],
 "share_events_window": "FROM..TO, symbols searched",
 "missing": "one line: what is still missing or disputed ('' if nothing)", "searched": [places]}
facts must hold EVERY field in fields_to_find, always including effective_date, record_date, allotment_date, listing_date, cash_payment_date (value "not found" / "not applicable" where needed). acquirer = legal name only; acquirer_symbol = its exchange symbol.
page = the page label doc.py prints. For "not found"/"not applicable" omit url/page/quote. For a corporate-actions row the quote is the PURPOSE text and page 1.
share_events: every split, bonus, consolidation, rights issue, capital reduction, demerger or scheme of BOTH companies (the case company and the acquirer / resulting company) with ex-date from 12 months before terms_dated to 12 months after the effective date (if one of those is unknown, use the date you do have and say so in share_events_window). Not dividends, not AGMs.
An empty ca.py result means "none in the NSE export", not "none": for unlisted, BSE-only or renamed acquirers also check scheme documents and BSE/company announcements, and name what you searched in share_events_window.

## Conventions (all batches)
- Face values come from a document of the relevant date, never from the FACE VALUE column of ca.py (it is not point-in-time).
- A dividend counts as "cash" for terms_documents / terms_dated. Several terms with different dates: terms_dated is the earliest; list all in terms_documents.
- record_date: if a document gives only a book closure, record_date is "not found" and the closure dates go in `missing`.
- effective_date: the date a document states the change took effect for the shares (for delisting: the delisting date; a liquidation or insolvency order date goes in `events`).
- cash_payment_date: an announced payment date counts; the quote must show what it is.
- dividend_type "unstated": no document calls it interim or final. dividend_share_basis: the document's own statement of which shares the dividend is paid on.
- Buybacks and bond conversions are not share_events (mention one in `missing` if it matters to a share count statement).
- A scanned page can carry a garbled hidden text layer with no [OCR] mark: if the text looks wrong or the page looks scanned, use --png.
- sha256 and retrieval time are added later by tools/validate.py from the manifest; do not type them.
- A BSE page that returns only a JavaScript shell is no data; direct BSE file links work.
- Helper scripts and temporary files go in tmp/<your batch>/ inside ROOT, never in a shared scratchpad or anywhere outside ROOT.
- Some zips hold a JPG/PNG notice: doc.py OCRs it (label "name.jpg#1"). To look at it: unzip that file into tmp/<batch>/ and Read it.
- announced_date = date printed on the earliest official document announcing the event named in event_type (not a later procedural step).
- shares_available_date = date the new shares were admitted to dealings (a depository credit date goes in `missing`).
- event_type: if official documents support both a delisting and a liquidation/insolvency label and none ranks them, record the label of the exchange notice, put both in `events` and say so in `missing`; a referee marks it DISPUTED.

## Conventions added before the consistency pass
- last_trade_date: the last trading day before the suspension/delisting took effect, only when a document states it ("closing hours of trading on X" counts). Never derived from suspended_date. If a weekly trade-for-trade window followed, its last day goes in a separate field trade_for_trade_end.
- holder_outcome: "continues" only if a document says holders keep their shares; if no document says what holders got, "none_documented".
