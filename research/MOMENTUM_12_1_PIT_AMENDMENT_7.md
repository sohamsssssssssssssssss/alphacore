# Amendment 7 to the point-in-time 12-1 momentum protocol

Written 2026-12-23 (IST), before any #17 price data download or run. Evidence, at `origin/main` commit `e848a5d` and in the local checkout: the #17 snapshot directory `data_snapshots/nse500-pit-2013-2022/` is absent, and so are `research/momentum/pit/result.json`, `RESULT.md` and `ABORT.md`. The bhavcopy files under `data_snapshots/pit-universe/raw/` are feasibility samples; nothing was computed from them.

## Decision

A sourced **swap** record on a name that keeps trading aborts the run if the name is in scope, like a cash or cancellation record (Amendment 6, answer 2).

- "Keeps trading" is Amendment 6, reading 2: any valid observation after the effective date and no later than the terminal mark.
- Scope is that of Amendment 2.
- It applies to every record of kind `swap`, whatever acquirer it names. A `reduction` record with new shares or cash is not a swap record and is read as before (Amendment 5 §1, Amendment 6, answer 9).

This replaces the first bullet of Amendment 6, "Cases the answers do not settle". Signal, top fifth, weights, costs, statistics, pass bar and predictions are unchanged. Where this file conflicts with the protocol or Amendments 1 to 6, this file applies.
