# Amendment 8 to the point-in-time 12-1 momentum protocol

Written 2026-12-24 (IST). Per the owner, the raw #17 price files had already been downloaded when this was written; no price, factor, signal, return or IR had been computed from them; neither runner phase had been run on them. No result file for #17 is in the repository.

**Decision.** If, in either arm, a name is held by the basket or benchmark into an execution on the effective date of a cash reduction or of a scheme row, and later trades would be needed to decide whether its factor applies, the run aborts (`EFFECTIVE_ON_EXECUTION`). Phase 1 detects and lists it. No later session is read to decide it. The same applies wherever `holder_asof()` still read past the execution date, except the terminal mark, which Amendment 6 allows.

**Reading.** "On the effective date" is the first session on or after it; "held into" includes shares delivered at that open; the name trading that day does not matter. A name bought at that execution is not held into it.

Signal, top fifth, weights, costs, statistics, pass bar and predictions are unchanged. Where this file conflicts with the protocol or Amendments 1 to 7, this file applies.
