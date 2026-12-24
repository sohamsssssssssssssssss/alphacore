# Registry #17 run declaration

Filled in and merged before the run, under [Amendment 9](../../MOMENTUM_12_1_PIT_AMENDMENT_9.md). Phase 2 reads the `sealed_sha256` line and refuses while it is not filled in.

- code_commit: TO BE FILLED IN
- input_hash: TO BE FILLED IN
- sealed_sha256: TO BE FILLED IN
- config: TO BE FILLED IN
- machine: TO BE FILLED IN
- planned_utc_time: TO BE FILLED IN

This is the single run of #17. It is not repeated, except as Amendment 9 §6 allows. No other parameters, seed, market or window will be tried in response, and every completed outcome will be published.

| Outcome | Condition | What follows |
|---|---|---|
| PASS | the unrounded lower 95% bound is above 0 | Stays a post hoc candidate. The forward test continues unchanged. No money is allocated. |
| FAIL | the interval includes 0 | Candidate status is withdrawn under #17. The uncertainty is reported. The forward test continues unchanged. |
| WHOLLY NEGATIVE | the whole interval is below 0 | Formally the same fail. The stronger adverse evidence is stated. |
| ABORT or invalid data | | Diagnostics are published, with no verdict. Another attempt needs a dated amendment first. |
