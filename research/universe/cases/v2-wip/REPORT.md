# Case documents: report (2026-12-25)
- Cases done: 147 of 147. Each: finder, blind checker, referee, then consistency pass; second search for not-found fields; audit.
- Status (original cases.json fields only), before -> after: CONFIRMED 35 -> 67, RESOLVED 27 -> 28, DISPUTED 34 -> 21, NOT FOUND 51 -> 31.
- terms_dated: found 100, not applicable 39, not found 8 (COREEDUTEC, COX&KINGS, DRDATSONS, ELDERPHARM, FRETAIL-L2, GAMMONIND, SHILPI, SHREEASHTA).
- Share-count events (split, bonus, rights, consolidation) between terms_dated and delivery, not counting the case's own cancellation: ABIRLANUVO-L2 and GRASIM-2017 (Grasim split 2016-10-06); DISHMAN (bonus 2016-05-02); GAYAPROJ (Gayatri Projects split 2017-02-10, Gayatri Highways split 2017-12-12); RELCAPITAL-2017 (Reliance Home rights 2017-09-04);
  SINTEX-2017 (Sintex Plastics split 2017-05-12); STLTECH (Sterlite Power split 2015-07-07); SUNDARMFIN (Holdings split 2018-01-18). Other companies' schemes in the window: ADANIENT 2018-09 (demerger 2018-04-05), CGPOWER (2015-03-25), STLTECH (Elitecore 2016-05-20), RELCAPITAL-2017 (2017-04-21).
- Full list with dates in cases_v2.jsonl / summary.json (events_between, placed_between). 41 events still have no date (OPEN.md). Arvind Infrastructure consolidation and Adani Gas split (2018-09-09, legible only on the page image) are not recorded.
- Values changed from cases.json: 290 (CHANGES.md). Added after the audit and not audited: weekly-window end dates, second-company share fields, 5 disputed acquirer fields, the event dates above.
- Sites that refused: none. 3602 logged requests, shortest gap on one site 3.05 s.
- Audit: 316 facts reopened (276 changed + 40 random). 13 errors, all among changed values; 0 in the random 40. 115 weak (quote alone does not show the whole value).
- The 13: 8 corrected, 1 overruled by the delisting/liquidation rule, 4 left open (POLARIS cash_available_date; SINTEX suspended_date, resumed_date, trading_resumed: two suspension episodes).
- Not done: corrections made after the audit were not re-audited; 17 changes have no quote to reopen; hunter values rest on one reading; the 4 open audit errors.
- Rules I chose (please check, they change values): terms_dated = earliest; announced_date = first official announcement, proposals do not count (exceptions: KGL and KSK use the tribunal order date; COFFEEDAY uses a conditional suspension circular); bank "may consider" letters = proposals; delisting vs liquidation = DISPUTED;
  holder_outcome "continues" only if a document says so (10 cases became none_documented: GVKPIL, HDIL, JYOTISTRUC, ONELIFECAP, RCOM, COFFEEDAY, SECURKLOUD, SUPREMEINF, WABCOINDIA, OPTOCIRCUI; reversible as a block); weekly-window end moved to trade_for_trade_end.
- ADANIENT 2018-04 and 2018-09 effective_date are appointed dates. Quotes that only an eye check can confirm: INNOIND old_face_value, MONSANTO allotment_date, IIFL-2019 terms_dated.
- Blinding slips: two agents opened other agents' output files (B15 referee: line format; auditor A3: UBHOLDINGS entries); some agents saw run-status headlines from a memory hook. No case values from cases.json were shown.
- GitHub: this work is on the public WIP branch wip/case-docs-v2. No PR, no merge.
