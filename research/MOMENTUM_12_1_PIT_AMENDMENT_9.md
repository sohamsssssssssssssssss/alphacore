# Amendment 9 to the point-in-time 12-1 momentum protocol

Written 2026-12-24 (IST), after the raw #17 price files had been downloaded and before any performance figure existed. Per the owner, no price, factor, signal, return or IR had been computed from the files. Neither runner phase had been run on real data. No result file for #17 is in the repository.

The reason: the phase 1 record hides returns but shows which names each arm held, so rules for the cases it lists could be shaped by that, even unknowingly.

## 1. Blind check phase

Phase 1 writes two files.

- **Sealed record.** The full record. Phase 2 uses it. Nobody reads it before the run. Its sha256 is published.
- **CASES.** For people. One row per case: symbol, date, event, reason, and the document that is missing. It has no arm column, no count per arm, no overlap and no number of portfolios affected. It lists every problem that aborts, alphabetically by symbol.

What a row does reveal (corrected 2026-12-24, after an outside review and before the run): some reasons arise only for a name that the benchmark of one arm held, or for the acquirer of such a name. A listed name can therefore show that it was eligible and could be bought, and the public membership lists can show in which arm. CASES never shows that the momentum basket held or ranked a name: which cases are found does not depend on the signal.

The reason and the missing document are one fixed sentence each per abort reason, never the raw detail of the problem. The date comes from the data (a record's effective or suspension date, an action's ex-date, the first session of a spell without trading, the day of a price that does not agree, or a rank date), not the execution at which the code met the case.

For a case about an input file, CASES also shows the file's path inside the archive. A file that only one arm reads (the monthly lists and the change notices) gets no path, only the sentence. For a program error, CASES also shows the exception type and the repository file and line where it was raised: no message, value, symbol or traceback. This applies also where the loader reports a program error as an unreadable input.

The console prints only pass or fail, the number of cases, the two paths and the sha256. A phase 1 run that stops on an unexpected error prints no more than that. The error goes into the sealed record.

The sealed record is a plain file. It is sealed by rule; its hash shows only that it was not changed. Phase 2's `ABORT.md` is a published diagnostic and gives full detail.

## 2. How cases are decided

Cases are decided by event category, applied the same way to both arms and to every case of that category, listed or not. Each decision records the category, the evidence and its source, the alternatives rejected and why, who decided, and the UTC time, in `research/momentum/pit/DECISIONS.md`. A case that cannot be settled stops the experiment.

## 3. Attempts

Every phase 1 attempt is kept in `research/momentum/pit/ATTEMPTS.md`: number, UTC time, commit, input hash, sealed hash and case count. The runner appends the line, also for an attempt that fails or stops. A line is never edited afterwards.

## 4. Declaration

`research/momentum/pit/RUN_DECLARATION.md` is filled in and merged before the run. Phase 2 refuses without it, or if the sha256 of the sealed record is not the one it declares.

Merging the declaration moves `HEAD` past the commit that was checked. Phase 2 therefore runs at `origin/main` with a clean tree, where the checked commit is an ancestor of `HEAD` and the only paths that differ from it are `research/momentum/pit/RUN_DECLARATION.md`, `ATTEMPTS.md`, `DECISIONS.md` and files under `research/momentum/forward/`. "The identical commit" below means this.

Everything else that is to be merged, including the registration of #18, goes in before the check that counts. Anything merged later outside the listed paths means a new check.

## 5. Outcomes, fixed now

| Outcome | Condition | What follows |
|---|---|---|
| PASS | the unrounded lower 95% bound is above 0 | Stays a post hoc candidate. The forward test continues unchanged. No money is allocated. |
| FAIL | the interval includes 0 | Candidate status is withdrawn under #17. The uncertainty is reported. The forward test continues unchanged. |
| WHOLLY NEGATIVE | the whole interval is below 0 | Formally the same fail. The stronger adverse evidence is stated. |
| ABORT or invalid data | | Diagnostics are published, with no verdict. Another attempt needs a dated amendment first. |

No other parameters, seed, market or window is tried in response. Every completed outcome is published.

## 6. One run

If the process dies before any result file exists, it may be repeated on the identical commit, inputs and config, after the interruption is logged in `ATTEMPTS.md` and merged; the owner then removes the `RESERVED` file. Phase 2 also reserves the declared run itself. Before it computes any performance it creates, exclusively, `registry17-<sealed sha256>.reserved` in the repository's common git directory (`git rev-parse --git-common-dir`), which every worktree of a clone shares, and refuses if that file exists, whatever output directory it was given. After a logged and merged interruption the owner removes it together with `RESERVED`. The limit: a separate clone has its own git directory and is stopped only by this rule.

Phase 2 also refuses unless the declared sealed sha256 is one that phase 1 wrote to `ATTEMPTS.md`, as merged: a sealed record edited by hand, even by one byte, is not a new run.

If a result file (`result.json`, `RESULT.md` or `ABORT.md`) exists, complete or not, there is no second run, except that after an `ABORT.md` alone, with no `result.json` or `RESULT.md`, another attempt may follow the dated amendment that §5 requires.

## 7. Dates on closed days

A record or action may be dated on a day that is not a session. It takes effect on the first session after it (Amendment 3 §7, and Amendment 8's reading). Wherever such a date is compared with an execution, a holding, a name-month or the start of a data window, that session is used. The order of two dated documents still follows their dates, and a capital reduction with cash and another action of the same company that take effect on the same session count as being on the same date.

A claim is not ordered against a corporate action that takes effect on the same session as its effective date or share date where either of the two is dated on a closed day: the acquirer's actions for a swap, and the company's own for a record that takes effect after the terminal mark. The run aborts (`SAME_DAY_ORDER`). Phase 1 lists it.

The same abort applies on an ordinary session when a swap's effective date is the session of an acquirer event that changes its share count: a split, bonus, consolidation, rights issue, demerger, capital reduction or scheme row. The documents do not say whether the ratio is before or after the event, and neither order is assumed. It applies likewise to such an action or reduction of the company whose shares are replaced, on the effective date of a swap or cash record. On an ordinary session a dividend does not count; where a date is on a closed day, the paragraph above applies to every action, dividends included. The company's scheme row beside its own record is that record's (Amendment 5 §1) and does not count.

## 8. A name bought on the effective date of its capital reduction with cash

A name bought at the open on the effective date of its own capital reduction with cash holds shares already ex. If the rules would later treat that holding as the old shares and convert it, the run aborts (`EFFECTIVE_ON_EXECUTION`). Phase 1 lists it. This fault was on `main` before these fixes.

## 9. Share basis of documented terms

Added 2026-12-24 (IST), after an outside review and before the code, in the same state of the data as above. The documents did not say what to do when a share count changes between the document that states the terms and the date they take effect.

A swap ratio, or cash per old share, is used only if its share basis is known to be that of the record's effective date.

An event that changes a share count (the list in §7; a dividend does not count) puts this in doubt if it takes effect after the date of the document that states the terms and before the effective date. An event of the company whose shares are replaced puts the ratio and the cash in doubt; an event of the acquirer puts the ratio in doubt. The record then needs a sourced confirmation that its terms are on the effective-date basis. Without it the run aborts (`MISSING_TERMS`) for a case in scope. Phase 1 lists it. The code never adjusts a ratio itself. For a dated document, events on the effective session stay with §7.

**Readings.** Where there was a choice, the one that aborts was taken.

- The date of the document is the record's `terms_dated`. If it is missing and nothing confirms the basis, every event that changes a share count of the replaced company, or for a swap of the acquirer, puts the terms in doubt, wherever it is in the data window, before or after the effective date or on it: the run aborts (`MISSING_TERMS`). There is no date limit, because an undated document could have been written at any time. A capital reduction booked as a claim is not an event against its own terms, and the reading below on scheme rows still applies (widened 2026-12-25, after a third outside review and before the code; this replaces the limits by effective date and delivery). The record's `announced` field is not used for this: it does not say which document states the terms.
- An event that takes effect on the document's own date counts.
- The confirmation is the record's `basis_confirmed`, which names its source. An empty value is no confirmation.
- A capital reduction booked as a claim (with cash, on a name that does not keep trading) is such a record. A reduction without cash, or with cash on a name that keeps trading, is a corporate action: its ratio is a proportion of the shares held, which an earlier split or bonus does not change.
- An acquirer's scheme row always counts. A scheme row of the company whose shares are replaced is the record's own row, and does not count, when it is within 60 days of the record and the company did not keep trading after it (Amendment 5 §1); otherwise it counts.
- A cancellation states no terms and needs no confirmation.

## 10. Claims the documents do not settle

Added 2026-12-24 (IST), after four fresh reviews of the code for §9 and before the code below, in the same state of the data as above. Each case aborts for a name in scope, and phase 1 lists it.

- **Shares received after a company's own cash reduction** (`EFFECTIVE_ON_EXECUTION`). The reduction is about to convert a holding, and some of it was bought or delivered on or after the session on which the reduction takes effect.
- **A company's own cash reduction at the terminal mark** (`EFFECTIVE_ON_EXECUTION`). The name is held there, and either it kept trading by all sessions but not by the mark, or the reduction takes effect on the mark session, the name trades there and does not keep trading.
- **A claim inside a delayed open** (`SAME_DAY_ORDER`). A demerger or distribution of the acquirer or the replaced company is priced at a later open than its ex-date, and the record's effective date, or for the acquirer the share date, falls from the ex-date session up to but not on that open. A company's own cash reduction is not one of these for its own claim.
- **An event of the replaced company after its record** (`CONFLICTING_EVIDENCE`). An action of the replaced company that changes a holding, a dividend included, takes effect after the record's effective session and by the execution that books the claim. This does not apply to a company's own reduction.
- **Terms dated after the effective date** (`MISSING_TERMS`). An event that changes a share count takes effect after the record's effective session and on or before the document's date, and nothing confirms the basis (§9).
- **Two records with the same terms** (not an abort of its own). Their documents' dates and confirmations are not terms. A sourced confirmation on any of them settles the basis. Without one, the run aborts (`MISSING_TERMS`, §9) if any of them fails §9, whatever their order.
- **A cash date without an amount** (`MISSING_TERMS`). A swap or reduction record names a date for cash and no amount. An amount of zero is written as zero.

Signal, top fifth, weights, costs, statistics, pass bar and predictions are unchanged. Where this file conflicts with the protocol or Amendments 1 to 8, this file applies.
- **A company's own record while its shares are owed** (`EFFECTIVE_ON_EXECUTION`; added 2026-12-24, after a second outside review and before the code). Over one processing interval (after one execution, up to the next one or the mark, and the terminal valuation), shares from a claim (the company's own earlier claim included) arrive in a company, or are due from it, and a ledger record of that company itself converts a holding in the same interval, or takes effect in it and would convert one. This does not depend on the order of the names or of the records.
