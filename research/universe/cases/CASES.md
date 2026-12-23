# Case documents for registry #17

Official-source terms only; no prices. Full quotes, sources and both readings are in `cases.json`.
`RESOLVED` = the two readings differed and were settled against the document (see `resolutions` in `cases.json`).
`UNCHECKED` = found by one subagent, not yet checked by a second.

## List 1: Unclear action rows (8 of 8 recorded)

| Case | Status | Terms (finder's reading, adjudications applied) | Missing / disputed |
|---|---|---|---|
| L1-JSWENERGY-2017-06-30 | DISPUTED | event_type=dividend; dividend_type=unstated; dividend_per_share=0.5; dividend_percent=5; face_value=10; ex_date=2017-06-30 | dividend_type: UNSTATED vs FINAL |
| L1-LAKSHVILAS-2014-07-25 | DISPUTED | event_type=dividend+rights; dividend_type=unstated; dividend_per_share=1; dividend_percent=10; rights_new=5; rights_held=6; rights_issue_price=50; rights_premium=40; face_value=10; record_date=2014-07-28; ex_date=2014-07-25 | dividend_share_basis, dividend_type: UNSTATED vs FINAL, dividend_percent: 10 vs None |
| L1-SINTEX-2016-08-08 | DISPUTED | event_type=dividend+rights; dividend_type=unstated; dividend_per_share=0.7; dividend_percent=70; face_value=1; rights_new=26; rights_held=151; rights_issue_price=65; rights_premium=64; record_date=2016-08-09; ex_date=2016-08-08 | dividend_share_basis, dividend_type: UNSTATED vs FINAL |
| L1-MOIL-2022-02-17 | DISPUTED | event_type=dividend; dividend_type=interim; dividend_per_share=3; face_value=10; record_date=2022-02-26; ex_date=2022-02-24 | ex_date: 2022-02-24 vs 2022-02-17 |
| L1-VEDL-2022-03-09 | CONFIRMED | event_type=dividend; dividend_type=interim; dividend_per_share=13; dividend_percent=1300; face_value=1; record_date=2022-03-10; ex_date=2022-03-09 |  |
| L1-VIPIND-2022-03-08 | CONFIRMED | event_type=dividend; dividend_type=interim; dividend_per_share=2.5; face_value=2; record_date=2022-03-09; ex_date=2022-03-08 |  |
| L1-GRINFRA-2022-11-17 | DISPUTED | event_type=none_declared; record_date=2022-11-18; ex_date=2022-11-17 | dividend_per_share, face_value: None vs 5 |
| L1-NFL-2017-09-19 | CONFIRMED | event_type=dividend; dividend_type=final; dividend_per_share=0.85; dividend_percent=8.5; face_value=10; ex_date=2017-09-19 |  |

## List 2: Stopped trading (110 of 110 recorded)

| Case | Status | Terms (finder's reading, adjudications applied) | Missing / disputed |
|---|---|---|---|
| L2-KSOILS | CONFIRMED | event_type=compulsory_delisting; announced_date=2016-12-07; effective_date=2018-05-22; holder_outcome=none_documented; trading_resumed=no; suspended_date=2013-06-21; last_trade_date=2013-06-20 |  |
| L2-FKONCO | CONFIRMED | suspended_date=2014-01-03; last_trade_date=2014-01-02; event_type=voluntary_delisting; trading_resumed=no; cash_per_share=135; holder_outcome=cash; cash_available_date=2013-11-07; announced_date=2013-04-17; effective_date=2014-01-10 |  |
| L2-SHREEASHTA | DISPUTED | event_type=compulsory_delisting; announced_date=2018-02-02; effective_date=2018-07-02; holder_outcome=none_documented; trading_resumed=no; suspended_date=2014-06-20; last_trade_date=2014-06-19 | event_type: COMPULSORY_DELISTING vs LIQUIDATION |
| L2-TULIP | DISPUTED | event_type=compulsory_delisting; announced_date=2018-02-28; effective_date=2018-05-30; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date, event_type: COMPULSORY_DELISTING vs LIQUIDATION |
| L2-DHFL | UNCHECKED | suspended_date=2021-06-14; event_type=insolvency_resolution; trading_resumed=no; announced_date=2021-06-08; holder_outcome=cancelled; effective_date=2021-09-29 | last_trade_date |
| L2-LAKSHVILAS | UNCHECKED | suspended_date=2020-11-26; last_trade_date=2020-11-25; event_type=merger; trading_resumed=no; holder_outcome=cancelled; effective_date=2020-11-27; acquirer=DBS Bank India Limited; announced_date=2020-11-25 |  |
| L2-FRETAIL | UNCHECKED | event_type=liquidation; suspended_date=2024-08-02; holder_outcome=continues | last_trade_date, trading_resumed |
| L2-AMTEKAUTO | UNCHECKED | event_type=insolvency_resolution; suspended_date=2021-08-11; announced_date=2018-07-25; effective_date=2021-09-27; trading_resumed=no | holder_outcome, last_trade_date |
| L2-DRDATSONS | DISPUTED | event_type=compulsory_delisting; announced_date=2018-02-02; effective_date=2018-07-02; holder_outcome=none_documented; trading_resumed=no; suspended_date=2015-05-22; last_trade_date=2015-05-21 | event_type: COMPULSORY_DELISTING vs LIQUIDATION |
| L2-ESSAROIL | DISPUTED | suspended_date=2016-02-10; last_trade_date=2016-02-09; event_type=voluntary_delisting; trading_resumed=no; cash_per_share=262.8; holder_outcome=cash; cash_available_date=2016-01-05; announced_date=2014-06-23; effective_date=2016-02-17; additional_cash_per_share=75.48 | old_face_value: None vs 10 |
| L2-INNOIND | DISPUTED | event_type=compulsory_delisting; announced_date=2018-02-28; effective_date=2018-07-02; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date, event_type: COMPULSORY_DELISTING vs LIQUIDATION |
| L2-JMTAUTOLTD | UNCHECKED | event_type=insolvency_resolution; suspended_date=2023-08-22; effective_date=2023-12-18; trading_resumed=no; holder_outcome=cancelled; announced_date=2023-08-22 | last_trade_date |
| L2-NITINFIRE | UNCHECKED | event_type=liquidation; suspended_date=2022-02-11; announced_date=2022-02-09; holder_outcome=none_documented; trading_resumed=no | last_trade_date |
| L2-PUNJLLOYD | UNCHECKED | event_type=liquidation; suspended_date=2022-10-07; announced_date=2022-05-31; holder_outcome=none_documented; trading_resumed=no | last_trade_date |
| L2-RELCAPITAL | UNCHECKED | suspended_date=2024-03-01; event_type=insolvency_resolution; trading_resumed=no; holder_outcome=cancelled; effective_date=2025-02-13; announced_date=2024-02-29 | last_trade_date |
| L2-ROLTA | UNCHECKED | event_type=insolvency_resolution; suspended_date=2025-12-17; effective_date=2026-01-19; trading_resumed=no; announced_date=2025-12-31; holder_outcome=cancelled; record_date=2026-01-17 | last_trade_date |
| L2-UBHOLDINGS | DISPUTED | event_type=compulsory_delisting; announced_date=2018-05-22; effective_date=2018-09-11; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date, event_type: COMPULSORY_DELISTING vs LIQUIDATION |
| L2-UJJIVAN | DISPUTED | suspended_date=2024-05-03; last_trade_date=2024-05-02; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=116; swap_old_shares=10; acquirer=UJJIVANSFB; effective_date=2024-04-30; record_date=2024-05-03; announced_date=2022-10-14; acquirer_face_value=10 | shares_available_date, old_face_value: None vs 10 |
| L2-ABGSHIP | DISPUTED | suspended_date=2019-05-16; last_trade_date=2019-05-15; event_type=liquidation; trading_resumed=no; holder_outcome=none_documented; effective_date=2020-03-02; announced_date=2019-04-30 | announced_date: 2019-04-30 vs 2019-12-02 |
| L2-ABIRLANUVO | DISPUTED | suspended_date=2017-07-05; last_trade_date=2017-07-04; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=15; swap_old_shares=10; acquirer=GRASIM; effective_date=2017-07-01; record_date=2017-07-06; announced_date=2015-05-04; acquirer_face_value=2; old_face_value=10 | shares_available_date, announced_date: 2015-05-04 vs 2016-08-11 |
| L2-ADVANTA | UNCHECKED | event_type=merger; holder_outcome=swap; swap_new_shares=1; swap_old_shares=1; acquirer=UPL; acquirer_face_value=2; old_face_value=2; effective_date=2016-07-20; record_date=2016-08-02; announced_date=2015-11-23 | last_trade_date, shares_available_date, suspended_date, trading_resumed |
| L2-ALBK | DISPUTED | suspended_date=2020-03-20; last_trade_date=2020-03-19; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=115; swap_old_shares=1000; acquirer=INDIANB; record_date=2020-03-23; announced_date=2020-03-05; old_face_value=10 | shares_available_date, effective_date: None vs 2020-04-01, announced_date: 2020-03-05 vs 2019-08-31, acquirer_face_value: None vs 10 |
| L2-ALOKTEXT | UNCHECKED | suspended_date=2020-01-31; last_trade_date=2020-01-30; event_type=capital_reduction; trading_resumed=yes; holder_outcome=continues; old_face_value=10; record_date=2020-02-03; announced_date=2020-01-23; resumed_date=2020-02-19 |  |
| L2-ANDHRABANK | NOT FOUND | suspended_date=2020-03-20; last_trade_date=2020-03-19; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=325; swap_old_shares=1000; acquirer=UNIONBANK; effective_date=2020-04-01; record_date=2020-03-23; announced_date=2019-08-31; acquirer_face_value=10; old_face_value=10 | shares_available_date |
| L2-BHARATFIN | DISPUTED | suspended_date=2019-07-03; last_trade_date=2019-07-02; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=639; swap_old_shares=1000; acquirer=INDUSINDBK; effective_date=2019-07-04; record_date=2019-07-04; announced_date=2017-02-02; old_face_value=10 | shares_available_date, announced_date: 2017-02-02 vs 2017-10-14 |
| L2-BRFL | UNCHECKED | event_type=suspension; suspended_date=2022-05-23; last_trade_date=2022-12-12 | holder_outcome, trading_resumed |
| L2-CAIRN | DISPUTED | suspended_date=2017-04-26; last_trade_date=2017-04-25; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=1; swap_old_shares=1; acquirer=VEDL; effective_date=2017-04-11; record_date=2017-04-27; announced_date=2015-06-09; acquirer_face_value=1 | shares_available_date, announced_date: 2015-06-09 vs 2015-06-15 |
| L2-CAPF | DISPUTED | suspended_date=2018-12-28; last_trade_date=2018-12-27; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=139; swap_old_shares=10; acquirer=IDFCFIRSTB; effective_date=2018-12-18; record_date=2018-12-31; announced_date=2018-01-11; acquirer_face_value=10; old_face_value=10 | shares_available_date, announced_date: 2018-01-11 vs 2018-01-13 |
| L2-CASTEXTECH | UNCHECKED | suspended_date=2021-12-07; event_type=insolvency_resolution; trading_resumed=no; effective_date=2021-12-07; holder_outcome=none_documented; announced_date=2020-03-17 | last_trade_date |
| L2-CASTROL | UNCHECKED | suspended_date=2014-02-28; last_trade_date=2014-02-26; event_type=capital_reduction; trading_resumed=yes; old_face_value=10; cash_per_share=5; record_date=2014-03-03; holder_outcome=shares_and_cash; announced_date=2014-01-24; effective_date=2014-01-20; resumed_date=2014-03-14 | cash_available_date |
| L2-CMC | NOT FOUND | suspended_date=2015-09-30; last_trade_date=2015-09-29; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=79; swap_old_shares=100; acquirer=TCS; record_date=2015-10-01; announced_date=2014-10-16; acquirer_face_value=1; old_face_value=10 | effective_date, shares_available_date |
| L2-COFFEEDAY | UNCHECKED | suspended_date=2020-02-03; event_type=suspension; trading_resumed=yes; resumed_date=2021-04-26; holder_outcome=continues | last_trade_date |
| L2-COREEDUTEC | DISPUTED | event_type=compulsory_delisting; announced_date=2018-02-28; effective_date=2018-07-02; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date, event_type: COMPULSORY_DELISTING vs LIQUIDATION |
| L2-CORPBANK | DISPUTED | suspended_date=2020-03-20; last_trade_date=2020-03-19; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=330; swap_old_shares=1000; acquirer=UNIONBANK; effective_date=2020-04-01; record_date=2020-03-23; announced_date=2019-11-23; acquirer_face_value=10; old_face_value=2 | shares_available_date, announced_date: 2019-11-23 vs 2019-08-31 |
| L2-COX&KINGS | UNCHECKED | holder_outcome=none_documented; event_type=compulsory_delisting; effective_date=2023-02-23; trading_resumed=no; announced_date=2023-02-22 | last_trade_date, suspended_date |
| L2-DALMIABHA | DISPUTED | suspended_date=2018-11-29; last_trade_date=2018-11-28; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=2; swap_old_shares=1; acquirer=DALBHARAT; record_date=2018-11-30; announced_date=2018-01-29; shares_available_date=2019-01-22; acquirer_face_value=2; old_face_value=2 | effective_date: None vs 2018-10-30, announced_date: 2018-01-29 vs None |
| L2-DENABANK | DISPUTED | suspended_date=2019-03-08; last_trade_date=2019-03-07; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=110; swap_old_shares=1000; acquirer=BANKBARODA; effective_date=2019-04-01; record_date=2019-03-11; announced_date=2018-12-21; acquirer_face_value=2; old_face_value=10 | shares_available_date, announced_date: 2018-12-21 vs 2019-01-02 |
| L2-DISHMAN | DISPUTED | suspended_date=2017-05-30; last_trade_date=2017-05-29; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=1; swap_old_shares=1; acquirer=DCAL; record_date=2017-05-31; announced_date=2016-07-12; shares_available_date=2017-09-21 | effective_date: None vs 2017-03-17, announced_date: 2016-07-12 vs None |
| L2-ELDERPHARM | DISPUTED | event_type=compulsory_delisting; announced_date=2018-02-28; effective_date=2018-05-30; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date, event_type: COMPULSORY_DELISTING vs LIQUIDATION |
| L2-EQUITAS | DISPUTED | suspended_date=2023-02-03; last_trade_date=2023-02-02; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=231; swap_old_shares=100; acquirer=EQUITASBNK; effective_date=2023-02-02; record_date=2023-02-03; announced_date=2022-03-21; acquirer_face_value=10 | shares_available_date, announced_date: 2022-03-21 vs None |
| L2-ERAINFRA | NOT FOUND | event_type=compulsory_delisting; announced_date=2018-02-28; effective_date=2018-08-08; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date |
| L2-FUTUREVENT | UNCHECKED | suspended_date=2013-06-21; last_trade_date=2013-06-20; event_type=capital_reduction; old_face_value=10; holder_outcome=continues; record_date=2013-06-24; announced_date=2013-05-15 | effective_date, resumed_date, trading_resumed |
| L2-GAMMONIND | DISPUTED | event_type=compulsory_delisting; announced_date=2018-11-01; effective_date=2024-05-10; holder_outcome=none_documented | last_trade_date, suspended_date, trading_resumed: None vs NO |
| L2-GDL | NOT FOUND | suspended_date=2022-01-05; last_trade_date=2022-01-04; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=4; swap_old_shares=1; acquirer=GATEWAY; record_date=2022-01-06; announced_date=2020-09-28; shares_available_date=2022-03-22; acquirer_face_value=10; old_face_value=10 | effective_date |
| L2-GEODESIC | DISPUTED | event_type=compulsory_delisting; announced_date=2018-02-02; effective_date=2018-09-11; holder_outcome=none_documented; trading_resumed=no; suspended_date=2013-12-10; last_trade_date=2013-12-09 | event_type: COMPULSORY_DELISTING vs LIQUIDATION |
| L2-GEOMETRIC | DISPUTED | suspended_date=2017-03-14; last_trade_date=2017-03-10; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=10; swap_old_shares=43; acquirer=HCLTECH; effective_date=2017-03-02; record_date=2017-03-15; announced_date=2016-04-04; acquirer_face_value=2; old_face_value=2 | shares_available_date, announced_date: 2016-04-04 vs 2016-04-01 |
| L2-GITANJALI | UNCHECKED | event_type=suspension; suspended_date=2018-09-10; last_trade_date=2019-04-01; announced_date=2019-06-18; holder_outcome=none_documented; trading_resumed=no |  |
| L2-GRUH | DISPUTED | suspended_date=2019-10-16; last_trade_date=2019-10-15; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=568; swap_old_shares=1000; acquirer=BANDHANBNK; effective_date=2019-10-17; record_date=2019-10-17; announced_date=2018-12-21; old_face_value=2 | shares_available_date, announced_date: 2018-12-21 vs 2019-01-07, old_face_value: 2 vs None, acquirer_face_value: None vs 10 |
| L2-GSKCONS | DISPUTED | suspended_date=2020-04-16; last_trade_date=2020-04-15; event_type=merger; trading_resumed=no; holder_outcome=swap; swap_new_shares=4.39; swap_old_shares=1; acquirer=HINDUNILVR; effective_date=2020-04-01; record_date=2020-04-17; announced_date=2018-12-03; acquirer_face_value=1; old_face_value=10 | shares_available_date, swap_new_shares: 4.39 vs 439, swap_old_shares: 1 vs 100 |
| L2-GTOFFSHORE | DISPUTED | event_type=compulsory_delisting; announced_date=2018-02-02; effective_date=2018-07-02; holder_outcome=none_documented; trading_resumed=no; suspended_date=2017-07-19; last_trade_date=2017-07-18 | event_type: COMPULSORY_DELISTING vs LIQUIDATION |
| L2-GUJNRECOKE | UNCHECKED | event_type=liquidation; announced_date=2018-11-01; suspended_date=2018-02-12; effective_date=2021-09-24; holder_outcome=none_documented; trading_resumed=no | last_trade_date |
| L2-GUJRATGAS | UNCHECKED | event_type=merger; suspended_date=2015-05-27; last_trade_date=2015-05-26; announced_date=2014-02-24; effective_date=2015-05-14; holder_outcome=swap; swap_new_shares=1; swap_old_shares=1; acquirer=GUJGASLTD; old_face_value=2; acquirer_face_value=10; record_date=2015-05-28; shares_available_date=2015-09-15; trading_resumed=no |  |
| L2-GVKPIL | UNCHECKED | event_type=no_cessation; holder_outcome=continues |  |
| L2-HDIL | UNCHECKED | event_type=no_cessation; holder_outcome=continues |  |
| L2-HEXAWARE | UNCHECKED | event_type=voluntary_delisting; suspended_date=2020-11-02; last_trade_date=2020-10-30; effective_date=2020-11-09; holder_outcome=cash; cash_per_share=475; acquirer=HT Global Holdings B.V.; cash_available_date=2020-09-30; trading_resumed=no | announced_date |
| L2-INGVYSYABK | UNCHECKED | event_type=merger; suspended_date=2015-04-16; last_trade_date=2015-04-15; announced_date=2014-11-20; effective_date=2015-04-01; holder_outcome=swap; swap_new_shares=725; swap_old_shares=1000; acquirer=KOTAKBANK; old_face_value=10; acquirer_face_value=5; record_date=2015-04-17; trading_resumed=no | shares_available_date |
| L2-INOXLEISUR | UNCHECKED | event_type=merger; suspended_date=2023-02-17; last_trade_date=2023-02-16; announced_date=2022-03-27; effective_date=2023-02-06; holder_outcome=swap; swap_new_shares=3; swap_old_shares=10; acquirer=PVR; old_face_value=10; acquirer_face_value=10; record_date=2023-02-17; trading_resumed=no | shares_available_date |
| L2-IVRCLINFRA | UNCHECKED | event_type=liquidation; suspended_date=2019-09-03; announced_date=2019-07-29; holder_outcome=none_documented; trading_resumed=no | last_trade_date |
| L2-JPINFRATEC | UNCHECKED | event_type=insolvency_resolution; suspended_date=2023-03-08; holder_outcome=cash; record_date=2024-06-21; trading_resumed=no | announced_date, cash_available_date, cash_per_share, effective_date, last_trade_date |
| L2-JSLHISAR | UNCHECKED | event_type=merger; suspended_date=2023-03-09; last_trade_date=2023-03-08; announced_date=2020-12-29; effective_date=2023-03-02; holder_outcome=swap; swap_new_shares=195; swap_old_shares=100; acquirer=JSL; record_date=2023-03-09; trading_resumed=no | acquirer_face_value, old_face_value, shares_available_date |
| L2-JSWISPAT | UNCHECKED | event_type=merger; suspended_date=2013-06-11; last_trade_date=2013-06-10; announced_date=2012-09-01; effective_date=2013-06-01; holder_outcome=swap; swap_new_shares=1; swap_old_shares=72; acquirer=JSWSTEEL; old_face_value=10; acquirer_face_value=10; record_date=2013-06-12; trading_resumed=no | shares_available_date |
| L2-JYOTISTRUC | UNCHECKED | event_type=no_cessation; holder_outcome=continues |  |
| L2-KEMROCK | UNCHECKED | event_type=compulsory_delisting; announced_date=2018-02-28; effective_date=2018-05-30; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date |
| L2-KGL | UNCHECKED | event_type=suspension; holder_outcome=none_documented; trading_resumed=no | announced_date, last_trade_date, suspended_date |
| L2-KSK | UNCHECKED | event_type=insolvency_resolution; announced_date=2021-06-22; effective_date=2021-04-28; holder_outcome=cancelled; old_face_value=10; trading_resumed=no | last_trade_date, suspended_date |
| L2-KWALITY | UNCHECKED | event_type=liquidation; announced_date=2021-01-12; effective_date=2022-02-28; holder_outcome=cancelled; trading_resumed=no | last_trade_date, suspended_date |
| L2-LITL | UNCHECKED | event_type=liquidation; announced_date=2018-08-29; effective_date=2019-10-17; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date |
| L2-MANDHANA | UNCHECKED | event_type=capital_reduction; suspended_date=2019-02-14; last_trade_date=2019-02-13; announced_date=2018-12-04; holder_outcome=continues; swap_new_shares=1; swap_old_shares=10; record_date=2019-02-15; trading_resumed=no | effective_date |
| L2-MANPASAND | UNCHECKED | event_type=suspension; holder_outcome=none_documented; trading_resumed=no | announced_date, last_trade_date, suspended_date |
| L2-MAXINDIA | UNCHECKED | event_type=merger; suspended_date=2020-06-12; last_trade_date=2020-06-11; announced_date=2018-12-24; effective_date=2020-06-01; holder_outcome=swap; swap_new_shares=99; swap_old_shares=100; acquirer=MAXHEALTH; old_face_value=2; acquirer_face_value=10; record_date=2020-06-15; trading_resumed=no | shares_available_date |
| L2-MERCATOR | UNCHECKED | event_type=liquidation; announced_date=2023-03-08; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date |
| L2-MINDTREE | UNCHECKED | event_type=merger; suspended_date=2022-11-23; last_trade_date=2022-11-22; announced_date=2022-05-06; effective_date=2022-11-14; holder_outcome=swap; swap_new_shares=73; swap_old_shares=100; acquirer=LTI; old_face_value=10; acquirer_face_value=1; record_date=2022-11-24; trading_resumed=no | shares_available_date |
| L2-MONNETISPA | UNCHECKED | event_type=capital_reduction; suspended_date=2018-08-29; last_trade_date=2018-08-28; announced_date=2018-07-19; holder_outcome=continues; old_face_value=10; record_date=2018-08-30; trading_resumed=yes | effective_date, resumed_date, swap_new_shares, swap_old_shares |
| L2-MONSANTO | UNCHECKED | event_type=merger; suspended_date=2019-09-27; last_trade_date=2019-09-26; announced_date=2018-11-14; effective_date=2019-09-16; holder_outcome=swap; swap_new_shares=2; swap_old_shares=3; acquirer=BAYERCROP; old_face_value=10; acquirer_face_value=10; record_date=2019-09-30; trading_resumed=no | shares_available_date |
| L2-ONELIFECAP | UNCHECKED | event_type=no_cessation; holder_outcome=continues |  |
| L2-OPTOCIRCUI | UNCHECKED | event_type=suspension; suspended_date=2021-11-12; holder_outcome=continues | announced_date, effective_date, last_trade_date, resumed_date, trading_resumed |
| L2-ORBITCORP | UNCHECKED | event_type=compulsory_delisting; announced_date=2018-05-22; effective_date=2018-08-08; holder_outcome=none_documented; trading_resumed=no; suspended_date=2018-02-06; last_trade_date=2018-02-05 |  |
| L2-ORCHIDPHAR | UNCHECKED | event_type=insolvency_resolution; suspended_date=2019-07-25; last_trade_date=2019-07-24; record_date=2019-07-27; holder_outcome=continues; swap_new_shares=408164; swap_old_shares=88964327; old_face_value=10; shares_available_date=2020-11-02; trading_resumed=yes; resumed_date=2020-11-02; announced_date=2019-07-01 | effective_date |
| L2-ORIENTBANK | UNCHECKED | event_type=merger; suspended_date=2020-03-23; last_trade_date=2020-03-20; announced_date=2019-08-30; effective_date=2020-04-01; holder_outcome=swap; swap_new_shares=1150; swap_old_shares=1000; acquirer=PNB; old_face_value=10; acquirer_face_value=2; record_date=2020-03-25; shares_available_date=2020-04-15; trading_resumed=no |  |
| L2-POLARIS | UNCHECKED | event_type=voluntary_delisting; suspended_date=2018-07-25; effective_date=2018-08-01; holder_outcome=cash; cash_per_share=480; acquirer=Virtusa Consulting Services Private Limited; cash_available_date=2018-02-14; trading_resumed=no | announced_date, last_trade_date |
| L2-PSL | UNCHECKED | event_type=liquidation; suspended_date=2020-10-13; last_trade_date=2020-10-12; effective_date=2023-04-21; holder_outcome=none_documented; trading_resumed=no; announced_date=2020-10-06 |  |
| L2-RANBAXY | UNCHECKED | announced_date=2014-04-07; effective_date=2015-03-24; record_date=2015-04-07; holder_outcome=swap; swap_new_shares=8; swap_old_shares=10; acquirer=SUNPHARMA; old_face_value=5; acquirer_face_value=1; suspended_date=2015-04-06; last_trade_date=2015-04-01; event_type=merger; trading_resumed=no | shares_available_date |
| L2-RCOM | UNCHECKED | event_type=no_cessation; holder_outcome=continues |  |
| L2-REIAGROLTD | UNCHECKED | event_type=liquidation; announced_date=2017-09-25; suspended_date=2017-10-04; last_trade_date=2017-10-03; effective_date=2018-09-11; holder_outcome=none_documented; trading_resumed=no |  |
| L2-RUCHISOYA | UNCHECKED | event_type=insolvency_resolution; suspended_date=2019-11-14; last_trade_date=2019-11-13; record_date=2019-11-16; holder_outcome=continues; swap_new_shares=3341007; swap_old_shares=334100722; old_face_value=2; shares_available_date=2020-01-24; trading_resumed=yes; resumed_date=2020-01-24 | announced_date, effective_date |
| L2-SBBJ | UNCHECKED | event_type=merger; suspended_date=2017-03-16; last_trade_date=2017-03-15; announced_date=2016-05-17; effective_date=2017-04-01; holder_outcome=swap; swap_new_shares=28; swap_old_shares=10; acquirer=SBIN; old_face_value=10; acquirer_face_value=1; record_date=2017-03-17; trading_resumed=no | shares_available_date |
| L2-SBT | UNCHECKED | event_type=merger; suspended_date=2017-03-16; last_trade_date=2017-03-15; announced_date=2016-05-17; effective_date=2017-04-01; holder_outcome=swap; swap_new_shares=22; swap_old_shares=10; acquirer=SBIN; old_face_value=10; acquirer_face_value=1; record_date=2017-03-17; trading_resumed=no | shares_available_date |
| L2-SECURKLOUD | UNCHECKED | event_type=suspension; suspended_date=2019-11-04; holder_outcome=continues; trading_resumed=yes; resumed_date=2020-09-07 | announced_date, effective_date, last_trade_date |
| L2-SHASUNPHAR | UNCHECKED | event_type=merger; announced_date=2014-09-29; effective_date=2015-11-19; record_date=2015-11-19; holder_outcome=swap; swap_new_shares=5; swap_old_shares=16; acquirer=STAR; old_face_value=2; acquirer_face_value=10 | last_trade_date, shares_available_date, suspended_date, trading_resumed |
| L2-SHILPI | UNCHECKED | event_type=liquidation; announced_date=2019-05-02; suspended_date=2019-05-16; last_trade_date=2019-05-15; effective_date=2020-03-02; holder_outcome=none_documented; trading_resumed=no |  |
| L2-SHRENUJ | UNCHECKED | event_type=compulsory_delisting; announced_date=2018-05-22; effective_date=2018-08-08; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date |
| L2-SHRIRAMCIT | UNCHECKED | announced_date=2021-12-13; record_date=2022-11-30; holder_outcome=swap; swap_new_shares=155; swap_old_shares=100; acquirer=SHRIRAMFIN; old_face_value=10; acquirer_face_value=10; suspended_date=2022-11-29; last_trade_date=2022-11-28; event_type=merger; trading_resumed=no | effective_date, shares_available_date |
| L2-SINTEX | UNCHECKED | event_type=insolvency_resolution; suspended_date=2022-03-22; holder_outcome=cancelled; effective_date=2023-03-10; trading_resumed=yes; resumed_date=2022-12-12; announced_date=2023-02-10 | last_trade_date |
| L2-SKUMARSYNF | UNCHECKED | event_type=liquidation; announced_date=2018-02-02; effective_date=2021-02-24; holder_outcome=none_documented; trading_resumed=no | last_trade_date, suspended_date |
| L2-SREINFRA | UNCHECKED | event_type=no_cessation; holder_outcome=continues; suspended_date=2023-08-14; trading_resumed=no |  |
| L2-SUJANATOW | UNCHECKED | event_type=other; suspended_date=2013-08-07; last_trade_date=2013-08-06; record_date=2013-08-10; holder_outcome=continues; swap_new_shares=1; swap_old_shares=10; old_face_value=1; trading_resumed=yes; resumed_date=2013-09-11 | announced_date, effective_date |
| L2-SUPPETRO | UNCHECKED | event_type=capital_reduction; holder_outcome=shares_and_cash; cash_per_share=6; record_date=2022-04-08; old_face_value=10; acquirer_face_value=4; swap_new_shares=1; swap_old_shares=1; trading_resumed=yes; resumed_date=2022-05-24 | announced_date, cash_available_date, effective_date, last_trade_date, suspended_date |
| L2-SUPREMEINF | UNCHECKED | event_type=suspension; suspended_date=2021-01-18; holder_outcome=continues; trading_resumed=yes; resumed_date=2021-11-02 | announced_date, effective_date, last_trade_date |
| L2-SYNDIBANK | UNCHECKED | event_type=merger; suspended_date=2020-03-20; last_trade_date=2020-03-19; announced_date=2019-08-30; effective_date=2020-04-01; holder_outcome=swap; swap_new_shares=158; swap_old_shares=1000; acquirer=CANBK; old_face_value=10; acquirer_face_value=10; record_date=2020-03-23; trading_resumed=no | shares_available_date |
| L2-TATASTLBSL | UNCHECKED | effective_date=2021-11-11; record_date=2021-11-16; holder_outcome=swap; swap_new_shares=1; swap_old_shares=15; acquirer=TATASTEEL; old_face_value=2; acquirer_face_value=10; suspended_date=2021-11-15; last_trade_date=2021-11-12; event_type=merger; trading_resumed=no | announced_date, shares_available_date |
| L2-TECHNO | UNCHECKED | announced_date=2017-07-06; effective_date=2018-07-24; record_date=2018-08-09; holder_outcome=swap; swap_new_shares=1; swap_old_shares=1; acquirer=TECHNOE; old_face_value=2; acquirer_face_value=2; suspended_date=2018-08-08; last_trade_date=2018-08-07; event_type=merger; trading_resumed=no | shares_available_date |
| L2-TUBEINVEST | UNCHECKED | event_type=capital_reduction; suspended_date=2017-08-24; last_trade_date=2017-08-23; effective_date=2017-08-01; record_date=2017-08-28; holder_outcome=continues; swap_new_shares=1; swap_old_shares=1; old_face_value=2; acquirer=TIINDIA; acquirer_face_value=1; trading_resumed=yes; resumed_date=2017-09-25 | announced_date, shares_available_date |
| L2-UNITEDBNK | UNCHECKED | event_type=merger; suspended_date=2020-03-23; last_trade_date=2020-03-20; announced_date=2019-08-31; effective_date=2020-04-01; holder_outcome=swap; swap_new_shares=121; swap_old_shares=1000; acquirer=PNB; old_face_value=10; acquirer_face_value=2; record_date=2020-03-25; shares_available_date=2020-04-15; trading_resumed=no |  |
| L2-UTTAMSTL | UNCHECKED | event_type=insolvency_resolution; suspended_date=2022-10-17; holder_outcome=cancelled; effective_date=2022-12-08; trading_resumed=no; announced_date=2022-10-14 | last_trade_date |
| L2-VARUNSHIP | UNCHECKED | event_type=other; suspended_date=2015-07-30; last_trade_date=2015-07-29; record_date=2015-07-31; holder_outcome=continues; acquirer=Varun Resources Limited; Varun Global Limited; announced_date=2012-12-14 | effective_date, shares_available_date, swap_new_shares, swap_old_shares, trading_resumed |
| L2-VIDEOIND | UNCHECKED | event_type=suspension; suspended_date=2021-06-16; holder_outcome=none_documented; record_date=2021-06-18; trading_resumed=no; announced_date=2021-06-08 | effective_date, last_trade_date |
| L2-VIJAYABANK | UNCHECKED | event_type=merger; suspended_date=2019-03-08; last_trade_date=2019-03-07; announced_date=2018-09-26; effective_date=2019-04-01; holder_outcome=swap; swap_new_shares=402; swap_old_shares=1000; acquirer=BANKBARODA; old_face_value=10; acquirer_face_value=2; record_date=2019-03-11; shares_available_date=2019-04-08; trading_resumed=no |  |
| L2-WABCOINDIA | UNCHECKED | event_type=rename; holder_outcome=continues; effective_date=2022-04-01 |  |
| L2-WYETH | UNCHECKED | announced_date=2013-11-25; effective_date=2014-12-01; record_date=2014-12-11; holder_outcome=swap; swap_new_shares=7; swap_old_shares=10; acquirer=PFIZER; old_face_value=10; acquirer_face_value=10; suspended_date=2014-12-10; last_trade_date=2014-12-09; event_type=merger; trading_resumed=no | shares_available_date |
| L2-JBFIND | UNCHECKED | event_type=suspension; suspended_date=2023-03-13; last_trade_date=2023-10-03; announced_date=2023-02-08; holder_outcome=continues; trading_resumed=no | effective_date |

## List 3: Schemes (28 of 28 recorded)

| Case | Status | Terms (finder's reading, adjudications applied) | Missing / disputed |
|---|---|---|---|
| L3-WIPRO-2013-04-09 | UNCHECKED | scheme_effect=other; what_holder_got=Option per 5 WIPRO shares (Rs.2): 1 unlisted resulting-company share (Rs.10), or (residents) 1 7% redeemable preference share (Rs.50), or exchange into WIPRO shares from promoters at 1 per 1.65 resulting shares; default is the exchange. WIPRO shares retained.; entity=Azim Premji Custodial Services (to be renamed Wipro Enterprises), unlisted; new_shares=1; old_shares=5; record_date=2013-04-11; effective_date=2013-03-31; ex_date=2013-04-09 |  |
| L3-CENTURYPLY-2013-07-18 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Star Ferro and Cement share (Re.1) for every 1 share held; entity=Star Ferro and Cement Limited; new_shares=1; old_shares=1; record_date=2013-07-19; ex_date=2013-07-18 | effective_date |
| L3-MARICO-2013-11-01 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Marico Kaya Enterprises share (Rs.10) for every 50 Marico shares (Re.1); the row also carries a first interim dividend; entity=Marico Kaya Enterprises Limited; new_shares=1; old_shares=50; record_date=2013-11-05; ex_date=2013-11-01 | effective_date |
| L3-WELCORP-2014-02-18 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Welspun Enterprises share (Rs.10) for every 20 shares (Rs.5); entity=Welspun Enterprises Limited; new_shares=1; old_shares=20; record_date=2014-02-20; effective_date=2014-01-24; ex_date=2014-02-18 |  |
| L3-BALKRISIND-2015-03-24 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Nirvikara Paper Mills share (Rs.10) for every 9 shares held; entity=Nirvikara Paper Mills Limited; new_shares=1; old_shares=9; record_date=2015-03-25; effective_date=2015-02-10; ex_date=2015-03-24 |  |
| L3-ARVIND-2015-05-28 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Arvind Infrastructure share (Rs.10) for every 10 shares (Rs.10); entity=Arvind Infrastructure Limited; new_shares=1; old_shares=10; record_date=2015-05-29; ex_date=2015-05-28 | effective_date |
| L3-ADANIENT-2015-06-03 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=Three legs: 14,123 APSEZ shares per 10,000 AEL; 18,596 Adani Power shares per 10,000 AEL; 1 Adani Transmission share per 1 AEL. AEL shares retained.; entity=Adani Ports and SEZ; Adani Power; Adani Transmission; record_date=2015-06-04; effective_date=2015-05-22; ex_date=2015-06-03 | new_shares, old_shares |
| L3-MASTEK-2015-06-12 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=Shares of Minefields Computers Limited in ratio 1:1; entity=Minefields Computers Limited; new_shares=1; old_shares=1; record_date=2015-06-15; ex_date=2015-06-12 | effective_date |
| L3-JSL-2015-11-19 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Jindal Stainless (Hisar) share (Rs.2) for every 1 share held; entity=Jindal Stainless (Hisar) Limited; new_shares=1; old_shares=1; record_date=2015-11-21; ex_date=2015-11-19 | effective_date |
| L3-ABIRLANUVO-2016-01-20 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=26 Pantaloons Fashion & Retail shares (Rs.10) for every 5 shares (Rs.10); entity=Pantaloons Fashion & Retail Limited; new_shares=26; old_shares=5; record_date=2016-01-21; ex_date=2016-01-20 | effective_date |
| L3-MFSL-2016-01-27 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=Two legs: 1 new Max India (Resulting Co 1) share (Rs.2) per 1 share held, and 1 Max Ventures and Industries share (Rs.10) per 5 shares (Rs.2). Listed company (later Max Financial Services) retained.; entity=Max India (new, ex-Taurus Ventures); Max Ventures and Industries (ex-Capricorn Ventures); record_date=2016-01-28; effective_date=2016-01-15; ex_date=2016-01-27 | new_shares, old_shares |
| L3-CGPOWER-2016-03-15 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=Crompton Greaves Consumer Electricals shares 1:1; entity=Crompton Greaves Consumer Electricals Limited; new_shares=1; old_shares=1; record_date=2016-03-16; effective_date=2016-01-01; ex_date=2016-03-15 |  |
| L3-STLTECH-2016-06-15 | UNCHECKED | scheme_effect=other; what_holder_got=Per 5 shares (Rs.2): residents choose 1 SPTL equity share or 1 redeemable preference share (Rs.2 at Rs.110.30 premium, with voluntary exit option); non-residents other than FIIs get 1 SPTL equity share. SPTL equity is unlisted. Listed shares retained.; entity=Sterlite Power Transmission Limited; new_shares=1; old_shares=5; record_date=2016-06-16; effective_date=2016-05-23; ex_date=2016-06-15 |  |
| L3-JINDALSAW-2016-08-25 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=50 JITF Infralogistics shares (Rs.2) for every 622 shares (Rs.2); entity=JITF Infralogistics Limited; new_shares=50; old_shares=622; record_date=2016-08-27; effective_date=2016-08-05; ex_date=2016-08-25 |  |
| L3-SINTEX-2017-05-25 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=Sintex Plastics Technology shares (Re.1): 1 per 2 held for the Custom Moulding Undertaking plus 1 per 2 for the Prefab Undertaking, 2 per 2 in total; entity=Sintex Plastics Technology Limited; new_shares=2; old_shares=2; record_date=2017-05-26; ex_date=2017-05-25 | effective_date |
| L3-GRASIM-2017-07-19 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=7 Aditya Birla Capital shares (Rs.10) for every 5 shares (Rs.2); entity=Aditya Birla Capital Limited; new_shares=7; old_shares=5; record_date=2017-07-20; ex_date=2017-07-19 | effective_date |
| L3-RELCAPITAL-2017-09-05 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=Reliance Home Finance shares 1:1; entity=Reliance Home Finance Limited; new_shares=1; old_shares=1; record_date=2017-09-06; ex_date=2017-09-05 | effective_date |
| L3-IIFL-2017-10-17 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 5Paisa Capital share (Rs.10) for every 25 shares (Rs.2); entity=5Paisa Capital Limited; new_shares=1; old_shares=25; record_date=2017-10-18; effective_date=2017-09-30; ex_date=2017-10-17 |  |
| L3-FRETAIL-2017-11-29 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Praxis Home Retail share (Rs.5) for every 20 shares (Rs.2); entity=Praxis Home Retail Limited; new_shares=1; old_shares=20; record_date=2017-11-30; effective_date=2017-11-20; ex_date=2017-11-29 |  |
| L3-GAYAPROJ-2018-01-30 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Gayatri Highways share for each share held (ratio stated on Rs.10 basis; shares since split to Rs.2); entity=Gayatri Highways Limited (formerly Gayatri Domicile Private Limited); new_shares=1; old_shares=1; record_date=2018-01-31; effective_date=2017-11-23; ex_date=2018-01-30 |  |
| L3-SUNDARMFIN-2018-02-01 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Sundaram Finance Holdings share (Rs.5) for every 1 share held; entity=Sundaram Finance Holdings Limited; new_shares=1; old_shares=1; record_date=2018-02-02; ex_date=2018-02-01 | effective_date |
| L3-ADANIENT-2018-04-05 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=761 Adani Green Energy shares (Rs.10) for every 1000 AEL shares (Re.1); entity=Adani Green Energy Limited; new_shares=761; old_shares=1000; record_date=2018-04-06; ex_date=2018-04-05 | effective_date |
| L3-STAR-2018-04-06 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Solara Active Pharma share (Rs.10) for every 6 Strides shares (Rs.10); entity=Solara Active Pharma Sciences Limited; new_shares=1; old_shares=6; record_date=2018-04-09; effective_date=2018-03-31; ex_date=2018-04-06 |  |
| L3-VIYASH-2018-04-06 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Solara Active Pharma share (Rs.10) for every 25 SeQuent shares (Rs.2); entity=Solara Active Pharma Sciences Limited; new_shares=1; old_shares=25; record_date=2018-04-09; effective_date=2018-03-31; ex_date=2018-04-06 |  |
| L3-ADANIENT-2018-09-06 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 Adani Gas share (Re.1) for every 1 AEL share; entity=Adani Gas Limited; new_shares=1; old_shares=1; record_date=2018-09-07; ex_date=2018-09-06 | effective_date |
| L3-CESC-2018-10-30 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=Two legs per 10 CESC shares: 6 RP-SG Retail shares (Rs.5) and 2 RP-SG Business Process Services shares (Rs.10); entity=RP-SG Retail Limited; RP-SG Business Process Services Limited; record_date=2018-10-31; ex_date=2018-10-30 | effective_date, new_shares, old_shares |
| L3-BSOFT-2019-01-24 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=1 KPIT Engineering share for every 1 share held (ratio 1:1); entity=KPIT Engineering Limited; new_shares=1; old_shares=1; record_date=2019-01-25; effective_date=2019-01-15; ex_date=2019-01-24 |  |
| L3-IIFL-2019-05-30 | UNCHECKED | scheme_effect=other_company_shares; what_holder_got=Two legs: 1 IIFL Securities (ISL) share per 1 share held, and 1 IIFL Wealth (IWML) share per 7 shares held. Listed company (IIFL Finance) retained.; entity=IIFL Securities Limited; IIFL Wealth Management Limited; record_date=2019-05-31; effective_date=2019-05-13; ex_date=2019-05-30 | new_shares, old_shares |

## Open items

- L1-JSWENERGY-2017-06-30: DISPUTED
- L1-LAKSHVILAS-2014-07-25: DISPUTED; missing dividend_share_basis
- L1-SINTEX-2016-08-08: DISPUTED; missing dividend_share_basis
- L1-MOIL-2022-02-17: DISPUTED
- L1-GRINFRA-2022-11-17: DISPUTED; missing dividend_per_share
- L2-SHREEASHTA: DISPUTED
- L2-TULIP: DISPUTED; missing last_trade_date, suspended_date
- L2-DHFL: UNCHECKED; missing last_trade_date
- L2-LAKSHVILAS: UNCHECKED
- L2-FRETAIL: UNCHECKED; missing last_trade_date, trading_resumed
- L2-AMTEKAUTO: UNCHECKED; missing holder_outcome, last_trade_date
- L2-DRDATSONS: DISPUTED
- L2-ESSAROIL: DISPUTED
- L2-INNOIND: DISPUTED; missing last_trade_date, suspended_date
- L2-JMTAUTOLTD: UNCHECKED; missing last_trade_date
- L2-NITINFIRE: UNCHECKED; missing last_trade_date
- L2-PUNJLLOYD: UNCHECKED; missing last_trade_date
- L2-RELCAPITAL: UNCHECKED; missing last_trade_date
- L2-ROLTA: UNCHECKED; missing last_trade_date
- L2-UBHOLDINGS: DISPUTED; missing last_trade_date, suspended_date
- L2-UJJIVAN: DISPUTED; missing shares_available_date
- L2-ABGSHIP: DISPUTED
- L2-ABIRLANUVO: DISPUTED; missing shares_available_date
- L2-ADVANTA: UNCHECKED; missing last_trade_date, shares_available_date, suspended_date, trading_resumed
- L2-ALBK: DISPUTED; missing shares_available_date
- L2-ALOKTEXT: UNCHECKED
- L2-ANDHRABANK: NOT FOUND; missing shares_available_date
- L2-BHARATFIN: DISPUTED; missing shares_available_date
- L2-BRFL: UNCHECKED; missing holder_outcome, trading_resumed
- L2-CAIRN: DISPUTED; missing shares_available_date
- L2-CAPF: DISPUTED; missing shares_available_date
- L2-CASTEXTECH: UNCHECKED; missing last_trade_date
- L2-CASTROL: UNCHECKED; missing cash_available_date
- L2-CMC: NOT FOUND; missing effective_date, shares_available_date
- L2-COFFEEDAY: UNCHECKED; missing last_trade_date
- L2-COREEDUTEC: DISPUTED; missing last_trade_date, suspended_date
- L2-CORPBANK: DISPUTED; missing shares_available_date
- L2-COX&KINGS: UNCHECKED; missing last_trade_date, suspended_date
- L2-DALMIABHA: DISPUTED
- L2-DENABANK: DISPUTED; missing shares_available_date
- L2-DISHMAN: DISPUTED
- L2-ELDERPHARM: DISPUTED; missing last_trade_date, suspended_date
- L2-EQUITAS: DISPUTED; missing shares_available_date
- L2-ERAINFRA: NOT FOUND; missing last_trade_date, suspended_date
- L2-FUTUREVENT: UNCHECKED; missing effective_date, resumed_date, trading_resumed
- L2-GAMMONIND: DISPUTED; missing last_trade_date, suspended_date
- L2-GDL: NOT FOUND; missing effective_date
- L2-GEODESIC: DISPUTED
- L2-GEOMETRIC: DISPUTED; missing shares_available_date
- L2-GITANJALI: UNCHECKED
- L2-GRUH: DISPUTED; missing shares_available_date
- L2-GSKCONS: DISPUTED; missing shares_available_date
- L2-GTOFFSHORE: DISPUTED
- L2-GUJNRECOKE: UNCHECKED; missing last_trade_date
- L2-GUJRATGAS: UNCHECKED
- L2-GVKPIL: UNCHECKED
- L2-HDIL: UNCHECKED
- L2-HEXAWARE: UNCHECKED; missing announced_date
- L2-INGVYSYABK: UNCHECKED; missing shares_available_date
- L2-INOXLEISUR: UNCHECKED; missing shares_available_date
- L2-IVRCLINFRA: UNCHECKED; missing last_trade_date
- L2-JPINFRATEC: UNCHECKED; missing announced_date, cash_available_date, cash_per_share, effective_date, last_trade_date
- L2-JSLHISAR: UNCHECKED; missing acquirer_face_value, old_face_value, shares_available_date
- L2-JSWISPAT: UNCHECKED; missing shares_available_date
- L2-JYOTISTRUC: UNCHECKED
- L2-KEMROCK: UNCHECKED; missing last_trade_date, suspended_date
- L2-KGL: UNCHECKED; missing announced_date, last_trade_date, suspended_date
- L2-KSK: UNCHECKED; missing last_trade_date, suspended_date
- L2-KWALITY: UNCHECKED; missing last_trade_date, suspended_date
- L2-LITL: UNCHECKED; missing last_trade_date, suspended_date
- L2-MANDHANA: UNCHECKED; missing effective_date
- L2-MANPASAND: UNCHECKED; missing announced_date, last_trade_date, suspended_date
- L2-MAXINDIA: UNCHECKED; missing shares_available_date
- L2-MERCATOR: UNCHECKED; missing last_trade_date, suspended_date
- L2-MINDTREE: UNCHECKED; missing shares_available_date
- L2-MONNETISPA: UNCHECKED; missing effective_date, resumed_date, swap_new_shares, swap_old_shares
- L2-MONSANTO: UNCHECKED; missing shares_available_date
- L2-ONELIFECAP: UNCHECKED
- L2-OPTOCIRCUI: UNCHECKED; missing announced_date, effective_date, last_trade_date, resumed_date, trading_resumed
- L2-ORBITCORP: UNCHECKED
- L2-ORCHIDPHAR: UNCHECKED; missing effective_date
- L2-ORIENTBANK: UNCHECKED
- L2-POLARIS: UNCHECKED; missing announced_date, last_trade_date
- L2-PSL: UNCHECKED
- L2-RANBAXY: UNCHECKED; missing shares_available_date
- L2-RCOM: UNCHECKED
- L2-REIAGROLTD: UNCHECKED
- L2-RUCHISOYA: UNCHECKED; missing announced_date, effective_date
- L2-SBBJ: UNCHECKED; missing shares_available_date
- L2-SBT: UNCHECKED; missing shares_available_date
- L2-SECURKLOUD: UNCHECKED; missing announced_date, effective_date, last_trade_date
- L2-SHASUNPHAR: UNCHECKED; missing last_trade_date, shares_available_date, suspended_date, trading_resumed
- L2-SHILPI: UNCHECKED
- L2-SHRENUJ: UNCHECKED; missing last_trade_date, suspended_date
- L2-SHRIRAMCIT: UNCHECKED; missing effective_date, shares_available_date
- L2-SINTEX: UNCHECKED; missing last_trade_date
- L2-SKUMARSYNF: UNCHECKED; missing last_trade_date, suspended_date
- L2-SREINFRA: UNCHECKED
- L2-SUJANATOW: UNCHECKED; missing announced_date, effective_date
- L2-SUPPETRO: UNCHECKED; missing announced_date, cash_available_date, effective_date, last_trade_date, suspended_date
- L2-SUPREMEINF: UNCHECKED; missing announced_date, effective_date, last_trade_date
- L2-SYNDIBANK: UNCHECKED; missing shares_available_date
- L2-TATASTLBSL: UNCHECKED; missing announced_date, shares_available_date
- L2-TECHNO: UNCHECKED; missing shares_available_date
- L2-TUBEINVEST: UNCHECKED; missing announced_date, shares_available_date
- L2-UNITEDBNK: UNCHECKED
- L2-UTTAMSTL: UNCHECKED; missing last_trade_date
- L2-VARUNSHIP: UNCHECKED; missing effective_date, shares_available_date, swap_new_shares, swap_old_shares, trading_resumed
- L2-VIDEOIND: UNCHECKED; missing effective_date, last_trade_date
- L2-VIJAYABANK: UNCHECKED
- L2-WABCOINDIA: UNCHECKED
- L2-WYETH: UNCHECKED; missing shares_available_date
- L2-JBFIND: UNCHECKED; missing effective_date
- L3-WIPRO-2013-04-09: UNCHECKED
- L3-CENTURYPLY-2013-07-18: UNCHECKED; missing effective_date
- L3-MARICO-2013-11-01: UNCHECKED; missing effective_date
- L3-WELCORP-2014-02-18: UNCHECKED
- L3-BALKRISIND-2015-03-24: UNCHECKED
- L3-ARVIND-2015-05-28: UNCHECKED; missing effective_date
- L3-ADANIENT-2015-06-03: UNCHECKED; missing new_shares, old_shares
- L3-MASTEK-2015-06-12: UNCHECKED; missing effective_date
- L3-JSL-2015-11-19: UNCHECKED; missing effective_date
- L3-ABIRLANUVO-2016-01-20: UNCHECKED; missing effective_date
- L3-MFSL-2016-01-27: UNCHECKED; missing new_shares, old_shares
- L3-CGPOWER-2016-03-15: UNCHECKED
- L3-STLTECH-2016-06-15: UNCHECKED
- L3-JINDALSAW-2016-08-25: UNCHECKED
- L3-SINTEX-2017-05-25: UNCHECKED; missing effective_date
- L3-GRASIM-2017-07-19: UNCHECKED; missing effective_date
- L3-RELCAPITAL-2017-09-05: UNCHECKED; missing effective_date
- L3-IIFL-2017-10-17: UNCHECKED
- L3-FRETAIL-2017-11-29: UNCHECKED
- L3-GAYAPROJ-2018-01-30: UNCHECKED
- L3-SUNDARMFIN-2018-02-01: UNCHECKED; missing effective_date
- L3-ADANIENT-2018-04-05: UNCHECKED; missing effective_date
- L3-STAR-2018-04-06: UNCHECKED
- L3-VIYASH-2018-04-06: UNCHECKED
- L3-ADANIENT-2018-09-06: UNCHECKED; missing effective_date
- L3-CESC-2018-10-30: UNCHECKED; missing effective_date, new_shares, old_shares
- L3-BSOFT-2019-01-24: UNCHECKED
- L3-IIFL-2019-05-30: UNCHECKED; missing new_shares, old_shares

## Facts the rules may not cover

- L1-MOIL-2022-02-17: The 17-Feb-2022 row (record date 19-Feb-2022) carries a record date the company withdrew on 3-Feb-2022 ("inadvertently intimated the 19.02.2022"). NSE also lists a second row, ex 24-Feb-2022 / record 26-Feb-2022, Rs 3, for the same interim dividend. One dividend, two export rows.
- L1-MOIL-2022-02-17: Listed ex-date 2022-02-17 belongs to a record date (19.02.2022) the company withdrew; a second row dated 2022-02-24 carries the same Rs 3 interim dividend.
- L1-GRINFRA-2022-11-17: The NSE export has an "Interim Dividend" row (ex 17-Nov-2022, record 18-Nov-2022) but the board deferred the declaration on 10-Nov-2022; no dividend was declared for that record date in the filings searched.
- L1-GRINFRA-2022-11-17: Exchange action row exists for a dividend the board deferred and did not declare.
- L2-KSOILS: Delisted 2018-05-22, delisting withdrawn w.e.f. 2025-05-05, then NCLT capital reduction/extinguishment (record date 2025-07-15). Suspended throughout from 2013-06-21.
- L2-FKONCO: Delisting offer: tendering holders paid before suspension; holders still holding at delisting could tender at the same price for one year (payment date depends on when they tendered).
- L2-FRETAIL: CIRP during the window, liquidation suspension 2024-08-02 after it.
- L2-AMTEKAUTO: Insolvency delisting with no located statement of consideration for old equity.
- L2-ESSAROIL: Delisting offer: tendering holders paid before suspension; holders still holding at delisting could tender at the same price for one year (payment date depends on when they tendered). Plus a later differential payment of 75.48 per share (2017) to those who had tendered.
- L2-ESSAROIL: A further INR 75.48 per tendered share was paid about 20 months after delisting under a SEBI order.
- L2-JMTAUTOLTD: Cancellation after the valuation window.
- L2-RELCAPITAL: Cancellation for NIL announced and effective after the valuation window (2024-2025).
- L2-ROLTA: Extinguishment after the valuation window (2026).
- L2-UJJIVAN: Merger suspension and swap after the valuation window.
- L2-ABIRLANUVO: Composite scheme: after the swap into Grasim a second step (demerger to Aditya Birla Capital) applies to the new Grasim shares.
- L2-ADVANTA: Consideration includes preference shares besides UPL equity.
- L2-BRFL: SOP suspension: suspended 2022-05-23, last day of trading 2022-12-12 (inside the holding valuation window); no delisting, no payment.
- L2-CAIRN: Consideration includes 4 redeemable preference shares per share besides 1 Vedanta equity share.
- L2-CAIRN: Consideration includes preference shares (4 per old share) besides equity; company says it will arrange a cash exit at par for them.
- L2-COX&KINGS: Delisted 2023-02-23 inside the valuation window with no located suspension date or payment.
- L2-ERAINFRA: Delisted 2018-08-08; delisting withdrawn w.e.f. 2025-12-04 and status changed to suspended.
- L2-FUTUREVENT: Capital reduction combined with a demerger (1 FLFL per 31 shares); resumption date not located.
- L2-GAMMONIND: Delisting after the window, later withdrawn by SAT order.
- L2-GEOMETRIC: Consideration includes an unlisted 3DPLM instrument compulsorily purchased by Dassault besides HCL shares.
- L2-GITANJALI: SOP suspension: suspended 2018-09-10 but the NSE workbook gives last day of trading 2019-04-01 (restricted trading after suspension).
- L2-JPINFRATEC: Suspended 2023-03-08, inside the valuation window; the only payment to holders is an aggregate exit price (Rs 0.14 crore for 54,19,33,497 shares) with record date 2024-06-21, after the window.
- L2-KWALITY: Old equity cancelled for a consideration "equivalent to the amount to be received by the shareholders under Section 53 of the IBC, if any"; no amount is stated.
- L2-MANDHANA: Capital reduction 10:1 with trading suspended from 2019-02-14 and no resumption found by 2023-03-31; a second reduction followed (record date 2021-06-05).
- L2-MAXINDIA: One old share gives two different listed securities (99/100 Max Healthcare and 1/5 new Max India); the single swap fields hold only the Max Healthcare leg.
- L2-MONNETISPA: Capital reduction without payout followed by consolidation (Rs 10 -> Rs 3.30 -> Rs 10 face) with trading suspended from 2018-08-29 and resumption date not found.
- L2-SINTEX: Suspended, then resumed under a tribunal order, then delisted on 2023-03-10 with share capital to be reduced to zero; the final last trading date before delisting is not stated.
- L2-VARUNSHIP: Held stock suspended for a demerger from 2015-07-30 with no resumption found; entitlement ratio for the two resulting companies not found.
- L2-VIDEOIND: Suspended from 2021-06-16; the plan that would have cancelled the shares for no consideration was stayed and then reopened by NCLAT; no delisting, payment or resumption documented by 2023-03-31.
- L2-JBFIND: Suspended from 2023-03-13 (inside the window), but NSE's workbook gives the last day of trading as 2023-10-03.
- L3-WIPRO-2013-04-09: Demerger with a holder option (unlisted share, preference share, or extra shares of the listed company from promoters) and a default that delivers more of the listed company.
- L3-STLTECH-2016-06-15: Demerger with a holder option between an unlisted equity share and a redeemable preference share with an exit option.
- L3-GAYAPROJ-2018-01-30: Demerger ratio stated on pre-split Rs.10 shares ("at present" split into Rs.2); per-current-share basis is not restated.
