# Amendment 1 to the point-in-time 12-1 momentum protocol

Written 2026-12-22 (IST), before any #17 data download or run. The #17 snapshot specified in [protocol §2](MOMENTUM_12_1_PIT_PROTOCOL.md#2-data), `data_snapshots/nse500-pit-2013-2022/`, is absent, as are the #17 result files specified in [§10](MOMENTUM_12_1_PIT_PROTOCOL.md#10-reporting), `research/momentum/pit/result.json` and `research/momentum/pit/RESULT.md`. The existing [price coverage sample](universe/PRICE_COVERAGE.md) is feasibility research.

## Reason

The original same-window comparison changes membership, price source and cessation treatment together. Its IR difference cannot isolate the effect of survivorship in the membership lists.

## Replacement comparison

This replaces decision 8 and its accompanying comparison paragraph in [§10](MOMENTUM_12_1_PIT_PROTOCOL.md#10-reporting). The comparison is descriptive only and never decides the outcome.

Compare the primary point-in-time run with a run using the [frozen #14 universe](../data_snapshots/nse500-2026-11/universe.txt) in place of monthly point-in-time Nifty 500 membership. Membership is the only change. Use the same April 2013 through February 2022 rebalance window and terminal mark, calendar, NSE bhavcopy prices adjusted using only NSE corporate-action files, cessation rules 4a and 4b, costs and gates. Use the same checksummed price and action inputs for securities shared by the two runs.

Report monthly active IR and its 95% confidence interval for both rows and the IR difference (frozen universe minus point-in-time universe). If an arm aborts or the gates yield different realized holding periods, report the reason and any available realized dates and metrics. Report the difference only for matched holding periods. Show a third row labeled “#14 original Yahoo result, same window” with that result restricted to the same window. Keep the Yahoo row out of the membership-only difference.

## Unchanged

All other #17 rules remain in force, including the primary metric, cessation rules and sensitivity, predictions, falsification wording and strict positive lower-confidence-bound bar.
