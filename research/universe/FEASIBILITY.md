# Point-in-time Nifty 500 universe: feasibility check

Date: 2026-12-11. Scope: what official data exists for Nifty 500 membership month by
month, 2010–2026. No backtest and no strategy code. Raw files:
[`data_snapshots/pit-universe/raw/`](../../data_snapshots/pit-universe/raw/) with
URL, retrieval time (UTC) and sha256 in
[`MANIFEST.json`](../../data_snapshots/pit-universe/MANIFEST.json). Every HEAD probe and
failed request is in [`PROBES.json`](../../data_snapshots/pit-universe/PROBES.json). The
numbers below come from [`check_sample.py`](check_sample.py) (pypdf 7.0.1).

## Access note (decide before any bulk download)

Plain `curl` gets no response from either host: niftyindices.com times out, and
nsearchives.nseindia.com closes the HTTP/2 stream. With the single header
`User-Agent: Mozilla/5.0` both serve the files directly. No login, cookie,
mirror or cache was used. `robots.txt` on niftyindices.com allows all paths used
here. **If you count the UA filter as "the site blocks downloads", every
niftyindices.com and nsearchives result below is void and those sources stop.**

## Sources

| Source | What it is | URL pattern | Range found | Nifty 500? | Format |
|---|---|---|---|---|---|
| Monthly constituent zips (NSE Indices) | One zip per month, one file per index with symbol, name, industry, close, mcap, weight | `https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_data<Mon><YYYY>.zip` | Apr 2013 – Nov 2026 (164 zips). Jan 2010 – Mar 2013 and Dec 2026 return an HTML page, not a file | **Yes, Apr 2013 – Mar 2022** (opened: Apr 2013, May 2013, Aug 2017, Sep 2017, Feb 2022, Mar 2022). **No from Apr 2022** (opened: Apr 2022 = 4 indices, Nov 2026 = 7 indices, all F&O-related) | Apr 2013: CSV dated 18-04-2013. From May 2013: PDF, month-end date |
| Press releases (NSE Indices / IISL) | Index changes: semi-annual reviews and interim replacements (demergers, mergers, F&O exits) | `https://www.niftyindices.com/Press_Release/ind_prs<DDMMYYYY>.pdf`, listed on `https://www.niftyindices.com/press-release` (1,541 links, 1998–2026; saved as `raw/press-release.html`) | Listing 1998 – Dec 2026 | Yes, Nifty 500 sections with symbols in the 2012, 2013, 2017 and 2026 samples. **The Aug 2010 review has no CNX 500 section** | PDF; tables of company name + symbol (2010 tables: name only) |
| NSE symbol-change file | Official old → new symbol with effective date | `https://nsearchives.nseindia.com/content/equities/symbolchange.csv` | 1,090 rows | n/a (all NSE symbols) | CSV |
| Current Nifty 500 list | Today's constituents | `https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv` | Today only | Yes | CSV. Saved only as an end-point check; never used to fill a gap |

Nothing official covering 2010–2012 *lists* was found. For those years there are only
press releases.

## Coverage table

FULL = an official monthly Nifty 500 list exists for every month of the year.
PARTIAL = lists for some months only, or change notices only. MISSING = neither.
"Notices" counts listing titles naming CNX/Nifty 500, plus generic index-change
titles whose contents were not opened. Only the sampled notices were read.

| Year | Source(s) | Monthly list | Change notices | Status | Notes |
|---|---|---|---|---|---|
| 2010 | press releases | N | Y (2 titled CNX 500, 9 generic) | PARTIAL (notices only) | Sampled Aug 2010 review has **no** CNX 500 section; unknown whether CNX 500 reviews were published at all |
| 2011 | press releases | N | Y (8 / 8) | PARTIAL (notices only) | Not sampled. One title is mis-dated (23 Mar 2011 "w.e.f. March 25, 2010") |
| 2012 | press releases | N | Y (2 / 6) | PARTIAL (notices only) | Sep 2012 review has an S&P CNX 500 section with symbols (15 out, 15 in). 2 Mar 2012 CNX 500 notice is a **broken link** |
| 2013 | zips + press releases | Apr–Dec Y, Jan–Mar N | Y (6 / 9) | PARTIAL | Apr file dated 18 Apr 2013 |
| 2014 | zips + press releases | Y | Y (3 / 5) | FULL | Zips exist (HEAD); Nifty 500 file not opened for this year |
| 2015 | zips + press releases | Y | Y (2 / 7) | FULL | as 2014 |
| 2016 | zips + press releases | Y | Y (0 / 5) | FULL | as 2014 |
| 2017 | zips + press releases | Y | Y (0 / 13) | FULL | Aug and Sep opened; consistency check below |
| 2018 | zips + press releases | Y | Y (0 / 10) | FULL | as 2014 |
| 2019 | zips + press releases | Y | Y (0 / 9) | FULL | as 2014 |
| 2020 | zips + press releases | Y | Y (0 / 11) | FULL | as 2014 |
| 2021 | zips + press releases | Y | Y (0 / 8) | FULL | as 2014 |
| 2022 | zips + press releases | Jan–Mar Y, Apr–Dec N | Y (0 / 12) | PARTIAL | Feb and Mar opened. **No notice found for the 31 Mar 2022 Nifty 500 review** |
| 2023 | press releases | N | Y (0 / 11) | PARTIAL (notices only) | Zips exist but hold no Nifty 500 |
| 2024 | press releases | N | Y (0 / 18) | PARTIAL (notices only) | as 2023 |
| 2025 | press releases | N | Y (0 / 13) | PARTIAL (notices only) | as 2023 |
| 2026 | press releases | N | Y (0 / 9) | PARTIAL (notices only) | Feb 2026 review has a Nifty 500 section with symbols (31 out, 31 in). Dec 2026 zip not yet published |

"FULL" for 2014–2021 rests on the zip existing (HEAD 200, `application/x-zip-compressed`)
and on the Nifty 500 file being present in every opened sample. It becomes certain only
when all 108 zips (about 329 MB) are downloaded and opened.

## Sample consistency check (raw numbers)

**Aug 2017 list + notices → Sep 2017 list.**
- Start: Aug 2017 list, as of 31 Aug 2017, 501 symbols.
- Changes applied:
  - `ind_prs28082017.pdf`, the semi-annual review effective 29 Sep 2017: Nifty 500 section, 25 out and 25 in.
  - `ind_prs29082017.pdf`: RELCAPITAL out, MFSL in, moved forward to 5 Sep 2017.
  - The two notices overlap (both contain RELCAPITAL → MFSL), so the combined change is 25 out and 25 in.
- Sanity checks: every excluded symbol was in the Aug list (0 exceptions), and no included symbol was already in it (0 exceptions).
- Result:
  - Predicted 501, actual 501, **500 match**.
  - The one mismatch: predicted `RDEL`, actual `RNAVAL`. The official symbol-change file has `Reliance Naval and Engineering Limited,RDEL,RNAVAL,18-SEP-2017`. That is a rename with no index notice.
  - After applying it, **501 of 501 match**.

**Apr 2013 (18 Apr) → May 2013 (31 May):** 500 common, 0 out, 0 in. By listing titles, there is no
CNX 500 change taking effect between 18 and 30 Apr 2013 (the April notices take effect
8 and 17 Apr). So the 18 Apr file can stand as the April month-end list.

**Feb 2022 → Mar 2022 (could not be checked):** 468 common, 33 out, 33 in. One of the
pairs is a rename (`CADILAHC` → `ZYDUSLIFE`, 07-MAR-2022 in the symbol-change file);
the rest is the semi-annual review. The notice for that review was not found:
- It isn't among the listing's Feb–Mar 2022 titles.
- `ind_prs08032022.pdf` ("Replacements in indices w.e.f. March 31, 2022") covers only
  thematic, SME and strategy indices.
- 19 dated URLs for 14–28 Feb and 1/2/4/7 Mar 2022 were probed. They return either
  nothing or unrelated releases that are already listed.

So the official listing is not complete.

## Problems found

- **Index renames:** S&P CNX 500 → CNX 500 (2013, after the S&P licence ended) → Nifty 500
  (2015 rebrand). File names change with them: `cnx500_…` vs `NIFTY_500_…`. Headers vary
  too: "Nifty 500" (Aug 2017) vs "NIFTY 500" (Sep 2017).
- **Format changes:** the Apr 2013 file is a CSV dated mid-month; from May 2013 it is a PDF
  with a month-end date. The PDFs need text extraction, and pypdf merges the mcap and
  weight columns (the symbol column parses cleanly).
- **501 rows:** from at least 2017 the list holds 500 companies plus a second share class
  (TATAMTRDVR). 2013 has exactly 500.
- **Symbol changes without an index notice:** RDEL → RNAVAL (2017), CADILAHC → ZYDUSLIFE (2022).
  Any rebuild from notices must also apply `symbolchange.csv`.
- **Demergers and corporate actions** cause interim replacements with their own dates.
  Examples: Orient Paper demerger, 7 Mar 2013 (`ind_prs05032013.pdf`); Reliance Capital
  replacement moved forward to 5 Sep 2017. Mergers fall under a separate methodology
  notice (Nov 2022). None of these were read beyond the samples.
- **Gaps and errors in the listing itself:**
  - The listed 2 Mar 2012 CNX 500 notice returns an HTML page (broken link).
  - The 31 Mar 2022 Nifty 500 review notice is missing.
  - Title or date errors: "w.e.f. March 25, 2010" on a 2011 release; "February 28, 2028" on
    a Feb 2025 release; two 2023 files shown as "Mar 2022".
- **2010–2012 notice quality:** the 2010 tables give company names only, without symbols.
  Text extraction of the 2012 PDF drops words ("The following companies" without
  "excluded"/"included"). The CNX 500 section of the 2012 review does parse.
- **Delistings (not tested):** a point-in-time list removes survivorship from the
  *universe*, but names that later delisted also need price history. The existing price
  snapshot comes from Yahoo by today's ticker, so whether it covers dropped or delisted
  names is untested. Without those prices the bias remains.
- **Not probed:**
  - nseindia.com itself (press releases, circulars)
  - the niftyindices Impact Cost and investible-weight-factor archives, which might
    hold full lists after Mar 2022 (an unchecked lead)
  - any other niftyindices report

## Recommendation

**Earliest start month with official monthly lists only: April 2013** (list dated
18 Apr 2013, unchanged at 31 May 2013). The unbroken official window runs **Apr 2013 –
Mar 2022: 108 month-ends**, against the 200 months the registered momentum test used.

- **Before Apr 2013:** don't use it. Only change notices exist, and they would have to be
  applied backwards from the 18 Apr 2013 list with no official list to check against.
  Also, one 2012 notice is a broken link and the 2010 review has no CNX 500 section. Mark
  Jan 2010 – Mar 2013 as MISSING for list purposes.
- **After Mar 2022:** possible but unproven. Rebuild forward from the 31 Mar 2022 list
  using every Nifty 500 notice plus `symbolchange.csv`, then compare with the official
  current list (saved here as a check only). Because the Mar 2022 notice is already
  missing, the rebuild counts only if it lands exactly on the current list. Any month it
  can't reproduce stays MISSING.

Next steps, which need your approval:
1. Bulk-download the 108 zips (Apr 2013 – Mar 2022) and open every Nifty 500 file.
2. Run the same consistency check at every semi-annual review in the window.
3. Attempt the forward rebuild after Mar 2022.
