# Price coverage after Nifty 500 exits

Snapshot taken 21 December 2026. Feasibility only.

## Exit set and measurement

- The adjacent April and May 2013 lists in [PR #32's sample](FEASIBILITY.md) show zero exits. The [September 2017 review](https://www.niftyindices.com/Press_Release/ind_prs28082017.pdf) gives 25 exits effective September 29, with RELCAPITAL brought forward to September 5 by a [separate notice](https://www.niftyindices.com/Press_Release/ind_prs29082017.pdf). The August and September lists reconcile after applying RDEL → RNAVAL.
- The [February 24, 2022 review notice](https://www.niftyindices.com/Press_Release/ind_prs24022022_1.pdf) gives 32 exits effective March 31. It is a separate PDF with the `_1` suffix that PR #32 missed. The 32 additions and 32 removals reconcile with the monthly lists after applying CADILAHC → ZYDUSLIFE.
- Ten additional former members from the sampled lists have an index exclusion date and a subsequent date in the [NSE delisted-company workbook](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/List%20of%20delisted%20Companies.xlsx), tab `delisted`. Their index exit sources are the [June 2013 change](https://www.niftyindices.com/Press_Release/ind_prs14062013.pdf), [revised November 2013 change](https://www.niftyindices.com/Press_Release/ind_prs13112013.pdf), [March 2014 review](https://www.niftyindices.com/Press_Release/ind_prs27022014.pdf) and [June 2020 review](https://www.niftyindices.com/Press_Release/ind_prs10062020.pdf). Other review periods fall outside this sample.
- Each window covers the **13 calendar months after the exit month**, starting with the next full month. NSE coverage requires a positive close and traded quantity for the security in the first-session bhavcopy, using fully paid series EQ, BE or BZ. Yahoo coverage requires any positive adjusted daily close that month. “Either” is the union of those two month-level indicators. It can include a Yahoo price on a different day.
- The Yahoo request was the public `symbol.NS` daily chart without cookies. Its `adjclose` field is the close exposed by `yfinance(auto_adjust=True)`. Official symbol changes determine the dated NSE lookup and let the Yahoo probe check a current alias. NSE comparisons use the dated RUCHISOYA symbol. The comparison also tests the same issuer via PATANJALI.NS, whose backward-adjusted prices span a recapitalization. JCHAC → BOSCH-HCIL and TIDEWATER → VEEDOL took effect after their sample windows. DRDATSONS already replaced AANJANEYA by its March 2014 exit. [NSE symbol changes](https://nsearchives.nseindia.com/content/equities/symbolchange.csv) and [NSE circular CML52890](https://nsearchives.nseindia.com/content/circulars/CML52890.pdf).
- Close agreement is `abs(Yahoo adjusted close / NSE close − 1) ≤ 1%` on the **same NSE session date** in IST. The quoted Yahoo close is also saved for diagnosis because Yahoo can already split-adjust that field. No prices were adjusted or filled by this audit.
- **Last NSE** is the last positive-volume bhavcopy observation **within the 13 sampled sessions**. An exact final trade date cannot be inferred between sampled sessions. Exchange delisting dates are listed separately wherever established.

The [name-month ledger](../../data_snapshots/pit-universe/PRICE_COVERAGE.csv) contains every sampled date, symbol and series, ISIN, observed close, comparison and MISSING marker. [MANIFEST.json](../../data_snapshots/pit-universe/MANIFEST.json) records the direct download URLs, UTC retrieval times and SHA-256 values. [PRICE_PROBES.jsonl](../../data_snapshots/pit-universe/PRICE_PROBES.jsonl) records price audit requests, including failures.

## Coverage totals

| Source | Covered name-months | Coverage |
|---|---:|---:|
| Yahoo adjusted daily bar | 650 / 871 | **74.63%** |
| NSE first-session bhavcopy | 823 / 871 | **94.49%** |
| Either source | 825 / 871 | **94.72%** |

On 648 shared sample dates, 117 closes agreed within 1% and 531 differed. Forty-six name-months had MISSING prices from both sources.

## Results by name

The ten additional delisting cases are marked †. The agreement fraction is within-1% closes divided by shared session dates. A blank in the delisting column means this audit did not establish a date.

| Symbol at exit | Exit date | Yahoo months / 13 | NSE months / 13 | Last NSE | Agreement | NSE delisting | Close differences |
|---|---|---:|---:|---|---:|---|---|
| KSOILS † | 2013-06-21 | 0/13 | 0/13 | MISSING | — | 2018-05-22, compulsory |  |
| FKONCO † | 2013-11-18 | 0/13 | 2/13 | 2014-01-01 | — | 2014-01-10, voluntary |  |
| DRDATSONS † | 2014-03-28 | 0/13 | 13/13 | 2015-04-01 | — | 2018-07-02, liquidation |  |
| ESSAROIL † | 2014-03-28 | 0/13 | 13/13 | 2015-04-01 | — | 2016-02-17, voluntary |  |
| INNOIND † | 2014-03-28 | 0/13 | 13/13 | 2015-04-01 | — | 2018-07-02, liquidation |  |
| SHREEASHTA † | 2014-03-28 | 0/13 | 3/13 | 2014-06-02 | — | 2018-07-02, liquidation |  |
| TULIP † | 2014-03-28 | 0/13 | 10/13 | 2015-03-02 | — | 2018-05-30, liquidation |  |
| UBHOLDINGS † | 2014-03-28 | 0/13 | 13/13 | 2015-04-01 | — | 2018-09-11, liquidation |  |
| RELCAPITAL | 2017-09-05 | 0/13 | 13/13 | 2018-10-01 | — | 2025-02-13, voluntary after insolvency resolution |  |
| AMTEKAUTO | 2017-09-29 | 0/13 | 13/13 | 2018-10-01 | — | 2021-09-27, voluntary |  |
| ANANTRAJ | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | 2020-10-06 demerger. Quoted-price gap consistent with this event; vendor factor unverified. |
| ASAHIINDIA | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| FDC | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| FMGOETZE | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| GRINDWELL | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| HMVL | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| HONAUT | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| JMTAUTOLTD | 2017-09-29 | 0/13 | 13/13 | 2018-10-01 | — | 2023-12-18, voluntary |  |
| KNRCON | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | 2021-02-03 1:1 bonus. Yahoo also reports dividends. |
| NITINFIRE | 2017-09-29 | 0/13 | 13/13 | 2018-10-01 | — |  |  |
| ORISSAMINE | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 13/13 |  |  |
| PUNJLLOYD | 2017-09-29 | 0/13 | 13/13 | 2018-10-01 | — |  |  |
| RATNAMANI | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | 2022-06-30 1:2 bonus. Yahoo also reports dividends. |
| RELAXO | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | 2019-06-26 1:1 bonus. Yahoo also reports dividends. |
| RIIL | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| ROLTA | 2017-09-29 | 0/13 | 13/13 | 2018-10-01 | — |  |  |
| RUCHISOYA | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | 2019 100-to-1 capital consolidation and 2025-09-11 2:1 bonus, plus dividends. See below. |
| STCINDIA | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 13/13 |  |  |
| TIDEWATER | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | 2021-07-26 ₹5-to-₹2 split and 1:1 bonus, plus dividends. |
| TRITURBINE | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| VSTIND | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | 2024-09-06 10:1 bonus. Yahoo also reports dividends. |
| WONDERLA | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| ZYDUSWELL | 2017-09-29 | 13/13 | 13/13 | 2018-10-01 | 0/13 |  | 2025-09-18 ₹10-to-₹2 split. Yahoo also reports dividends. |
| DHFL † | 2020-06-26 | 0/13 | 12/13 | 2021-06-01 | — | 2021-09-29, voluntary after insolvency resolution |  |
| LAKSHVILAS † | 2020-06-26 | 0/13 | 5/13 | 2020-11-02 | — | 2020-12-18, gazette after amalgamation |  |
| ALEMBICLTD | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| ASHOKA | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 13/13 |  |  |
| BAJAJCON | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| BHARATRAS | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | 2025-12-12 ₹10-to-₹5 split and 1:1 bonus. Yahoo also reports dividends. |
| CGCL | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 2/13 |  | Quoted gap ends after 2023-02-17 rights ex-date. NSE also lists a split and bonus on 2024-03-05. Vendor factor unverified. |
| DCBBANK | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| DHANUKA | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| FRETAIL | 2022-03-31 | 13/13 | 11/13 | 2023-04-03 | 11/11 |  |  |
| GILLETTE | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| GREAVESCOT | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| HEIDELBERG | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| INGERRAND | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| IOLCP | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | 2025-03-11 ₹10-to-₹2 split. Yahoo also reports dividends. |
| JCHAC | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| JINDALSAW | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | 2024-10-09 ₹2-to-₹1 split. Yahoo also reports dividends. |
| JKTYRE | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| KSB | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | 2024-07-25 ₹10-to-₹2 split. Yahoo also reports dividends. |
| KSCL | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| LAOPALA | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| LEMONTREE | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 13/13 |  |  |
| MIDHANI | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| MINDACORP | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| NFL | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| NILKAMAL | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| SCHNEIDER | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 13/13 |  |  |
| SHARDACROP | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| SPANDANA | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 13/13 |  |  |
| STARCEMENT | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| TASTYBITE | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 13/13 |  |  |
| UJJIVAN | 2022-03-31 | 0/13 | 13/13 | 2023-04-03 | — |  |  |
| UJJIVANSFB | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 0/13 |  | Cash dividends in the NSE export and Yahoo events. Quoted close agrees on the differing days. |
| VALIANTORG | 2022-03-31 | 13/13 | 13/13 | 2023-04-03 | 13/13 |  |  |

The [official action extract](../../data_snapshots/pit-universe/PRICE_ACTIONS.csv) points to the raw annual NSE CSVs and gives effective dates and purposes for the named securities. For example, on 2022-04-01 JINDALSAW's NSE close was ₹93.25 while Yahoo's quoted close was ₹46.625 before its dividend adjustment. The NSE export records the ₹2-to-₹1 subdivision on 2024-10-09. For RUCHISOYA, Yahoo's original ticker returned 404. PATANJALI.NS returned historical closes with a quoted-to-NSE ratio of about 33.33 across all 13 shared days. Yahoo reports a 1:100 consolidation and a later 3:1 split-equivalent event, consistent in scale with the issuer's 2019 capital consolidation and NSE's 2025 2:1 bonus. Yahoo's consolidation timestamp differs from the issuer's effective date of December 17, 2019. [Ruchi Soya FY2019–20 annual report](https://www.patanjalifoods.com/wp-content/uploads/2025/04/Annual-Report-2019-20.pdf#page=142).

## Every coverage gap

Yahoo returned HTTP 404 with “No data found, symbol may be delisted” for all 13 months for the 17 names with Yahoo gaps below. That message establishes Yahoo availability for this audit. The exchange records establish delisting or merger where documented.

| Symbol(s) | Yahoo MISSING | NSE MISSING | Evidence |
|---|---|---|---|
| KSOILS | All 13 | All 13 | NSE Indices records a trading suspension effective 2013-06-21 for listing non-compliance. |
| FKONCO | All 13 | 2014-02 to 2014-12 | Voluntary delisting on 2014-01-10. |
| SHREEASHTA | All 13 | 2014-07 to 2015-04 | No row after the June sample. The workbook records liquidation and delisting in 2018. The exact earlier trading cessation is unverified. |
| TULIP | All 13 | 2014-10, 2015-01, 2015-04 | No eligible row on those dates. An NSE press release confirms withdrawal or suspension by June 2015, and the workbook records liquidation. The two earlier missing days have no verified individual cause. |
| DHFL | All 13 | 2021-07 | No trade row after the June insolvency plan approval. Formal delisting followed on 2021-09-29. |
| LAKSHVILAS | All 13 | 2020-12 to 2021-07 | Amalgamation with DBS Bank India in November 2020 and formal delisting in December. |
| DRDATSONS, ESSAROIL, INNOIND, UBHOLDINGS | All 13 each | — | Later NSE delistings. The sample contains all 13 NSE closes for each. Yahoo also returned 404 for former symbol AANJANEYA. |
| AMTEKAUTO, JMTAUTOLTD, RELCAPITAL | All 13 each | — | Later NSE delistings, with all 13 NSE closes present. [NSE RELCAPITAL circular](https://nsearchives.nseindia.com/content/circulars/CML66543.pdf). |
| NITINFIRE, PUNJLLOYD, ROLTA | All 13 each | — | Yahoo 404. All 13 NSE closes present. The precise reason for Yahoo unavailability is unverified. |
| UJJIVAN | All 13 | — | Yahoo 404. NSE has all 13 closes. The company dissolved following its later merger into Ujjivan Small Finance Bank. UJJIVANSFB was audited as its own exit. [NSE-filed amalgamation notice](https://nsearchives.nseindia.com/corporate/UJJIVAN_30042024014035_10_UFSL_INC_28_Intimation_30042024.pdf). |
| FRETAIL | — | 2022-12, 2023-02 | Both first-session files exist and omit the security. Yahoo shows a close with zero volume on both dates. The company was in insolvency proceedings. [NSE-filed CIRP update](https://nsearchives.nseindia.com/corporate/FRETAIL_28022023143528_update.pdf). |

The six names with coverage missing from both sources account for 46 name-months. The two additional NSE misses are FRETAIL. Supporting event records include the [Tulip suspension press release](https://nsearchives.nseindia.com/content/press/08072015.htm), [DHFL resolution filing](https://nsearchives.nseindia.com/corporate/DHFL_01072021233408_1974_1st_Meeting_of_the_Monitoring_Committee01072021.pdf) and [Lakshmi Vilas Bank amalgamation filing](https://nsearchives.nseindia.com/content/debt/WDM/Debt_26112020233117_LettertoSE26112020.pdf).

## NSE archive formats and source failures

| File | Direct archive path on `https://nsearchives.nseindia.com` | Verified |
|---|---|---|
| Legacy capital market bhavcopy | `/content/historical/EQUITIES/YYYY/MON/cmDDMONYYYYbhav.csv.zip` | 61 required first-session files from July 2013 to April 2023 and a format probe on 2013-04-01. ZIP contains a CSV with `SYMBOL,SERIES,CLOSE,TOTTRDQTY,TIMESTAMP,ISIN`. Same schema across the sampled years. |
| Security-wise price and delivery | `/products/content/sec_bhavdata_full_DDMMYYYY.csv` | Overlapping probe on 2022-04-01. Unzipped CSV with `CLOSE_PRICE`, `TTL_TRD_QNTY` and delivery fields, without the legacy bhavcopy's ISIN field. |
| CM UDiFF Common Bhavcopy Final | `/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip` | Format probe on 2024-07-08, outside the price audit window. ZIP contains `TradDt,TckrSymb,SctySrs,ISIN,ClsPric,TtlTradgVol`. NSE's reports index dates the legacy discontinuation to July 8, 2024. [NSE All Reports](https://www.nseindia.com/all-reports). |
| Legacy Capital Market daily report | `/archives/equities/bhavcopy/pr/PRDDMMYY.zip` | 2017-10-03. The sample contains `Bc031017.csv` with symbol, series, record date, ex-date and purpose. The archive README also describes the older `bcDDMMYY.dbf` variant. |

The legacy archive was tested on sampled dates in 2013–2015, 2017–2018 and 2020–2023. Daily continuity, including 2016 and 2019, was outside this sample. Legacy 404s on 2014-05-01, 2017-10-02 and 2018-05-01 were exchange holidays, and the next session file worked for each. The standalone July 2024 circular probes `MSD62424.pdf` and `INVG62424.pdf` returned 404. The NSE reports index and direct UDiFF file established the change. [2014 calendar circular](https://nsearchives.nseindia.com/content/circulars/CMTR25326.pdf), [2017 calendar circular](https://nsearchives.nseindia.com/content/circulars/CMTR33746.pdf), [2018 calendar circular](https://nsearchives.nseindia.com/content/circulars/CMTR36475.pdf).

The `www.nseindia.com` corporate-action API redirected to `www.nseindia.in`. The first redirected-host probe returned a JSON array, which the initial payload check rejected. The same official endpoint with `csv=true` returned all 14 requested annual exports. Yahoo also returned 404 for RUCHISOYA, TIDEWATER and JCHAC under their old symbols. The documented same-issuer symbols recovered their historical responses. All source probes and accepted files are linked above.

## Recommendation

**Bhavcopy plus an NSE corporate-action file is insufficient to price every point-in-time name from April 2013 to March 2022.** The archive materially improves coverage and is the appropriate source for as-traded closes. It still omits trades during suspensions and after delistings, and a day with no trade gives no executable exit price. The 46 missing observations in this audit are concentrated in six names.

Use the [NSE Corporate Actions CSV export](https://www.nseindia.in/companies-listing/corporate-filings-actions) for dated dividends, splits, bonuses and related actions. For historical work, the exchange's `BcDDMMYY.csv` files and listing circulars provide additional dated evidence. Raw bhavcopy closes carry no total-return adjustment. A future backtest would also need verified security identity across ticker and ISIN changes, validated daily archive completeness, and event-specific treatment of merger consideration, fractional entitlements, suspensions, liquidation or cancelled equity. An action file can supply the terms of an event. It cannot supply a trade where none occurred.

To regenerate the name-month ledger from the saved files, run `python3.11 -B research/universe/check_price_coverage.py` with `pypdf` installed.
