# Amendment 8 to the point-in-time 12-1 momentum protocol

Written 2026-12-24 (IST). Per the owner, the raw #17 price files had already been downloaded when this was written; no price, factor, signal, return or IR had been computed from them; neither runner phase had been run on them. No result file for #17 is in the repository.

**Decision** (widened 2026-12-25 (IST), before the code that applies it, after a fuzz run found a case the first wording missed, in the same state of the data as above). At an execution, every factor of a held name must be decided. If, in either arm, a cash reduction or a scheme row took effect on or before the execution, the name has no valid observation after its date up to that execution, and the 5 sessions of Amendment 5 §1 have not all passed, the run aborts (`EFFECTIVE_ON_EXECUTION`). Phase 1 detects and lists it. A date that takes effect on the execution day itself is part of this. If the 5 sessions have passed without a trade, the factor is decided: it does not apply. No later session is read to decide it. The same applies wherever `holder_asof()` still read past the execution date, except the terminal mark, which Amendment 6 allows.

**Reading.** A date takes effect on the first session on or after it. The 5 sessions are the 5 after that one, and they have all passed once the execution is on the fifth or later. "Held into" includes shares delivered at that open. A trade on the effective session itself decides nothing. A name bought at that execution is not held into it.

## Second decision: factors on a claim's acquirer

Written 2026-12-24 (IST), before the code that applies it, in the same state of the data as above.

**Decision.** A claim on new shares (a swap, or a capital reduction with cash, where the acquirer is the company itself) is valued and its shares are counted with the same acquirer factors. Some factors exist only if the acquirer kept trading (a cash reduction or a scheme row). Such a factor, dated after the claim's effective date and up to the valuing close (for the value) or the share-availability date (for the share count), must be confirmed by trading known at the execution that books the claim, or for the share count at the execution that delivers the shares. If it is not, the run aborts (`EFFECTIVE_ON_EXECUTION`) for a case in scope. Phase 1 lists every case. The claim is never valued or counted without the factor.

**Reading.** "Confirmed" is Amendment 5 §1 seen at that execution: a valid observation on at least one of the 5 sessions after the factor's date, up to that execution's session. It does not matter whether those 5 sessions have ended, whether the acquirer trades again later, or whether the factor would have changed the count. At the terminal mark later sessions may be read (Amendment 6), so a claim booked or counted there is judged on all sessions, and so is a company's own new shares valued at its first close after the mark. A company's own reduction is not one of these factors for its own claim.

**Part of this fault was already on `main`.** With an acquirer that did not keep trading after its own cash reduction, `main` valued the claim at the post-reduction close without the factor and the run completed (synthetic case: 3,582,000 where the factor gives 1,791,000). The other part, a factor judged as of the valuing close, came from the review fixes and was never merged.

Signal, top fifth, weights, costs, statistics, pass bar and predictions are unchanged. Where this file conflicts with the protocol or Amendments 1 to 7, this file applies.
