# Amendment 4 to the point-in-time 12-1 momentum protocol

Written 2026-12-22 (IST), before any #17 data download or run. Evidence, at `origin/main` commit `7b092fa` and in the local checkout: the #17 snapshot directory `data_snapshots/nse500-pit-2013-2022/` is absent, and so are `research/momentum/pit/result.json`, `RESULT.md` and `ABORT.md`.

## Reason and scope

Building the simulator (PR #43) showed cases that the protocol and Amendments 1 to 3 do not decide. The code stopped on them as `UNSETTLED_RULE`. This amendment decides them. The signal, top fifth, weights, costs, bootstrap settings, pass bar and predictions are unchanged. Where this file conflicts with the protocol or Amendments 1 to 3, this file applies. "A2" is Amendment 2, "A3" is Amendment 3. "Abort" and the scope of per-security aborts are as in A2.

The section numbers follow the numbering of the open rules in PR #43.

## Decisions

1. **Sensitivity run, name first dark at the terminal mark.** It is valued at its last valid close, with no sell cost, because the terminal mark is not a trade. The primary run keeps the A2 §1 terminal rule.
2. **Frozen value plus unusable consideration above 99.5% of equity:** abort.
3. **Sensitivity run:** a name already sold needs no suspension source.
4. **Source dating.** The source may be published later, but must document a suspension or cessation in effect at the second carried execution. This is evidence checking only and never affects a trade.
5. **Missed open with trading around it:** priced as a carry at that execution. The two-execution source requirement applies only if there is no valid observation between the two executions.
6. **The terminal mark** is not a scheduled execution.
7. **A held name-month** includes its opening execution session and excludes its closing one.
8. **Swap.**
   - (a) Effective on an execution day: at that open the name is still carried at its last valid close; the swap value applies from that day's close.
   - (b) Acquirer without a valid close on the effective date: use its first valid close within the next 5 sessions, else abort.
   - (c) Acquirer share-basis change before delivery: multiply the number of claimed shares by `1/f`. The claim's value stays fixed until delivery. Other acquirer events in that gap are not credited; they are listed.
9. **Shares plus cash** are two separate claims, shares by the A2 §1 swap row and cash by its cash row.
10. **Documented consideration counts** if the legal effective date is on or before 31 March 2023 and its terms are documented. Proceeds may arrive later.
11. **Target with no open:** dropped, and the budget is split across the tradable targets. Non-targets are sold even if no target is tradable; the cash stays idle and the invested gate decides.
12. **Contributions, per arm:** the annualised mean monthly net return of the basket, of the benchmark, and their difference.

## Changes to choices made in the first build

- **Capital reductions within 60 days** are not merged into one event. A3 §11 applies: a dated revision, evidence of separate events, or abort. This covers two reductions whose ratios differ.
- **Export rows** match typed records by security, date and type, not by count. A type mismatch, or a `PURPOSE` text whose type cannot be read, is listed in phase 1 and aborts if in scope.
- **No-effect records** dropped because another record exists that day are still dropped, and each one is logged.

## Readings where the decisions above do not say

Each is fixed here, before data.

- §2: "frozen value" includes every holding carried at that open, a missed open (§5) included.
- §4: a suspension or cessation is in effect at an execution if a sourced record starts on or before that session and the security has no valid observation from that start through that session.
- §5: the sessions "between" two executions run from the first execution session up to but excluding the second, the same span as a name-month (§7). A close on the first execution day therefore counts.
- §8a: nothing of the old holding is replaced at that open, so a cash component is not claimed there either. It is claimed with the shares from the next point of valuation. The terminal mark keeps A2 §1 terminal rule 1.
- §8b: the 5 sessions are those strictly after the effective date. With a substitute close, an acquirer share-basis change between the effective date and that close multiplies the claimed shares before they are valued.
- §8c: a share-basis change is the share-basis factor of the resolved event. An event is listed as not credited if its price factor differs from its share-basis factor.
- §9: for a capital reduction with cash, the delivered security is the company's own new shares (swap ratio = new shares per old share), valued as in §8b from its own closes. It needs a share-availability date. It is not an end of trading. Another reduction record for the same security within 60 days of it (a typed capital-reduction action, a ledger reduction without cash, or a second one with cash) is conflicting evidence: a reduction that pays cash is not A2 §3's "no other distribution", and its share change would be counted twice.
- §12: annualised mean = 12 × the arithmetic mean of the monthly net returns.
- **Export types.** A `PURPOSE` is read part by part. Meetings, interest payments, book closures and buy-backs change no holding and are read as a no-effect record; a meeting named together with an event needs no record of its own. A text that names a scheme of arrangement or amalgamation without saying "demerger", and any part not recognised, cannot be read.

## Cases these decisions do not settle

The code still stops on these with `UNSETTLED_RULE`. None is chosen here.

- A held name has no valid observation in a name-month, no second carried execution follows (it trades at the next execution, is replaced by then, or the month ends at the terminal mark), and the only source starts inside that month.
- A swap whose effective date precedes an execution day, with the acquirer's substitute close (§8b) on or after that day: at that open the value is not yet known. Decision 8a covers only a swap effective on the execution day itself.
- A capital reduction with cash on a held name that trades at or after the execution following its effective date without having been replaced: how the holder's cash and new shares are booked is not stated.
