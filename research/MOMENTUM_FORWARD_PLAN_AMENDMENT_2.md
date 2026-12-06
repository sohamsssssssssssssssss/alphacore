# Forward plan, amendment 2

Written 2026-12-06, before the December 2026 log. Applies from the December 2026 log and mark onward. The November 2026 log and mark stay as recorded.

## A. Impact units
The forward test uses the corrected impact from MOMENTUM_12_1_ERRATUM_1.md, so it stays identical to the backtest it tests. The November mark's stored costs are not rewritten. The report shows November's costs as recorded and, beside them, the costs restated with corrected units, labelled as such.

## B. Share units across marks
Each mark fetches auto-adjusted bars (momentum_forward.py:86-88), so a split or dividend adjustment between marks changes the price basis while stored quantities do not (found by review). From December on, at each mark, every held quantity is first restated into the current fetch's basis using an anchor price stored by the previous mark: q_new = q_old x (stored anchor price) / (price of the same field on the same session in the current fetch). The anchor is the stored execution-session open if one exists; otherwise the stored close in `state.inputs` with its `close_date` (this is the anchor for the November holdings, whose mark did not store opens). This keeps the adjusted-price (total-return) convention of the backtest. From December on, each mark also stores the execution-session open it used for every name it holds after the mark. If no anchor is stored for a held name, or the anchor's session is missing for that name in the current fetch, the mark refuses and writes nothing.

## C. Lateness
A period is late only if the receipt committed on origin/main has `published_at_utc` at or after 09:15 IST on the execution session, or no receipt exists on origin/main after a successful fetch of origin/main. The receipt is read from origin/main, never from the working tree. A network, git or GitHub API failure while checking is not lateness: the mark refuses and writes nothing, and can be retried.

## D. Failed downloads at mark
A name whose fetch raised an error is not "no open". If any held or target name failed to download, the mark refuses and writes nothing. Only a successful fetch with no bar on the execution session counts as a missing open under Amendment 3.

## E. Mark preconditions
Mark requires what log requires: on main, up to date with origin/main, no tracked changes, and no untracked files under backend/ or research/momentum/. It records the commit it ran at.

## F. Interrupted writes
If `state.json.tmp` or a partial month file exists, log and mark refuse with a message naming the file. Nothing is deleted automatically.

## G. Calendar rollover
The next-year holiday check applies to every date the execution-session search reaches, not only to as-of + 1 day.

## Unchanged
Strategy, universe, sizing, deadlines, the no-back-filling rule, the reporting embargo until after the November 2028 rebalance, and the registered forward prediction.
