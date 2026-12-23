# Epoch reuse after a restart: findings

Plan, properties, bounds and predictions: [EPOCH_REUSE_PLAN.md](EPOCH_REUSE_PLAN.md). Model: `tla_engine_models/PrimaryBackupEpochReuse.tla`. Code lines are `engine/src` at `d85a8eb`. Everything below is **model-checked within the stated bounds**, not for all executions. No C++ was changed.

## Answer

**Yes.** The C++ keeps the epoch in memory only, so a restarted node can take an epoch it used before, and a restarted node can obey a primary whose successor it had already heard of. These are two separate harms: reusing its own epoch (P1), and forgetting a higher epoch and obeying the old primary (P6). Persisting the highest epoch removes both, within the bounds checked.

| Persisted | P1 one owner | P3 agreement | P5 no stale apply | P6 no deposed primary |
|---|---|---|---|---|
| Nothing (the C++) | violated | violated if the journal is lost | violated | violated |
| Own promoted epoch | no violation | no violation | no violation | no violation |
| Own epoch, but `promote()` called while already primary | no violation | no violation | violated | violated |
| Every higher epoch, own or received | no violation | no violation | no violation | no violation |
| The same, with `promote()` called while primary | no violation | no violation | no violation | no violation |

"Every higher epoch" was run with the journal lost and kept; "own epoch" P5 and P6 kept and lost without re-promotion, and journal lost only with it. "No violation" rows finished at L (6 epochs, 3 appends, 2 restarts, 3 frames, 2 heartbeats) unless marked. At XL the baseline finished; `own` stopped on low disk and `all` was killed with SIGKILL (cause unknown), both after about 10 minutes, so neither used the 60-minute budget.

P2 (no two acknowledged entries at one position) is violated **everywhere, including with no restarts**: there is no quorum and `append()` returns before any backup has the entry. That is the limitation `REPLICATION_FINDING.md` already states, not an effect of epoch reuse.

## Shortest traces

Single-worker runs, so breadth-first search gives a shortest trace. Node 0 starts as primary at epoch 2.

### P1: an epoch is used twice (3 states)

| Step | Model | C++ that does it |
|---|---|---|
| 1 | Node 0 restarts and remembers nothing | `heartbeat.cpp:57-58` |
| 2 | Node 0 promotes and takes epoch 2 again | `heartbeat.cpp:96-110`, reached from `:349-350` or a direct call |

The journal does not help: it holds no epoch (`replication.cpp:172-174`).

### P6: a restarted node obeys a deposed primary (7 states, journal kept)

| Step | Model | C++ that does it |
|---|---|---|
| 1-2 | Node 0 appends entries a and b at epoch 2; b is not yet delivered | `replication.cpp:296-324` |
| 3 | Node 1 receives a | `replication.cpp:458-475` |
| 4 | Node 1 hears nothing more, promotes to 3. Node 0 does not hear of it | `heartbeat.cpp:349-350` |
| 5 | Node 1 restarts and forgets 3 | `heartbeat.cpp:57-58` |
| 6 | Node 1 receives b at epoch 2 and applies it | `heartbeat.cpp:126-142`, `replication.cpp:474` |

For step 6, b must be in node 0's `buffered_` and re-sent by `retry_loop` (`replication.cpp:320-337`). The simpler equivalent: node 0 appends b *after* node 1 has restarted. Node 0 is still current at epoch 2 (`:304`), and node 1, now a backup, sends it nothing (`heartbeat.cpp:361`). Every step is possible in the code.

This is forgetting the highest epoch rather than reusing one. It does not depend on positions or on losing the journal.

### P3: two different entries at one (epoch, position) (6 states, journal lost)

| Step | Model | C++ that does it |
|---|---|---|
| 1 | Node 0 appends a at epoch 2, position 0 | `replication.cpp:296-324` |
| 2 | Node 0 restarts **and its journal file is gone** | process restart plus loss of the file |
| 3 | Node 0 promotes to 2 again | `heartbeat.cpp:96-110` |
| 4 | Node 0 appends b at epoch 2, position 0 | `replication.cpp:296-324` |
| 5 | Node 1 receives a, sent before the crash | `replication.cpp:474` |

For step 5, a must already be on the wire when node 0 crashes, because `buffered_` is lost. Receiving a before the crash is an equivalent order. Node 1 also accepts b because an equal epoch passes (`heartbeat.cpp:129-130`). **The position is model-only**: the C++ frame has none, so the code would apply a, then b, with no way to notice.

### P3 with the journal kept: depends on what "position" means

With position = number of entries held by the sender, TLC finds a 10-state violation: a replayed node holds fewer entries than before, because a backup does not journal what it applies. With position = the sender's journal length (the nearest thing the C++ has), no violation: finished at M, stopped early at L. **The code cannot produce the first one as a position clash, since it has no positions.** Do not cite it as a C++ bug.

### P5's shortest trace is not harm

Node 0 restarts, node 1 (which never heard epoch 2) promotes to 1, and node 0 applies its entry. That is the legitimate newer primary with a lower number. P6 was added to separate this from obeying a deposed one.

## C++ tests that would reproduce it (described, not written)

1. **Reuse.** `LeaderLease a(0); a.promote()` gives 2. Destroy it, build a new `LeaderLease(0)`, promote. Assert the result is above 2. Today it is 2.
2. **Deposed primary.** Based on `fencing_test.cpp` test 4: `b(1)` accepts 2 and promotes to 3. Destroy `b`, build a fresh `LeaderLease(1)` and `BackupReceiver`. `a(0)` promotes to 2 and appends once. Assert `rejected_stale() == 1` and nothing applied. Today the entry is applied.
3. **Re-promotion** (only if the fix persists the own epoch alone and guards `promote()`). A primary calls `promote()` again. Assert it returns 0. That guard would change an existing test: `replication_bugs_test.cpp:136` promotes a primary from 2 to 4.

## Smallest fix (described, not written)

Persist `max_seen_` whenever it rises, before acting on it:

- In `promote()`, between computing `next` and setting `primary_` (`heartbeat.cpp:105-108`). If the write fails, return 0.
- In `accept()`, before `max_seen_ = other_epoch` takes effect (`:138`). If the write fails, do not apply the entry, **but still step down** if `other_epoch >= epoch_` (`:139-140`), and refuse promotion until a write succeeds. Returning early would leave a primary appending after it heard a newer epoch. Write failure is not modelled.
- The constructor loads it (`:58`). A missing file means 0 only on first boot; an unreadable or damaged one must stop the node.
- The write must be durable and atomic (temporary file, `fsync`, rename, `fsync` the directory). Writes happen only when the epoch changes.

Persisting only the node's own epoch is smaller and was enough in the model, **but only if nothing calls `promote()` on a primary**. `promote()` has no guard for that; `backup_loop` checks (`:350`), a direct caller need not. Persisting `max_seen_` showed no violation even with re-promotion, finished at L with the journal kept and lost.

Neither fix restores a lost journal, adds positions or acknowledgements, or closes P2.

## Mutation checks

| Change to a copy | Config | Property | Result |
|---|---|---|---|
| Parity rule broken (`max_seen + 1`) | all, S | P1 | violated |
| Rule (d) removed | all, S | P5 | violated |
| Rule (d) removed | all, S | P6 | violated |

## Predictions against results

| Property | No restarts | none, kept | none, lost | own, lost | all, lost |
|---|---|---|---|---|---|
| P1 | .01 / no | .99 / **yes** | .99 / **yes** | .02 / no | .02 / no |
| P2 | .97 / **yes** | .98 / **yes** | .99 / **yes** | .98 / **yes** | .98 / **yes** |
| P3 (sender position) | .02 / no | .75 / **yes** | .97 / **yes** | .04 / no | .04 / no |
| P5 | .01 / no | .97 / **yes** | .97 / **yes** | **.95, later .05** / no | .04 / no |
| P6 | .02 / no | .9 / **yes** | .9 / **yes** | **.85, later .05** / no | .03 / no |

Also: P4 violated as intended (.99), P3 with receiver position and no restarts violated (.95), journal position kept no violation (.03) and lost violated (.97), re-promotion violated under own (.95) and not under all (.03). The four larger re-promotion and journal-kept runs (plan section 10) found no violation, as predicted.

**My first prediction for `own` was wrong**, and for a while the model agreed with it for a bad reason: it let a frame arrive after both its sender and receiver had restarted, which TCP cannot do. Those runs are kept as superseded.

## What is not modelled

An acknowledged entry that simply disappears (P2 only checks that no two acknowledged entries share a position). More than two nodes; failed, torn or lost epoch writes and `fsync` behaviour; journal tail truncation and corruption; partially sent frames and duplicate delivery; real timeouts (a backup may promote at any time); what the engine does with a replayed or repeated command (order ids, rejects); liveness. In `all`, writing a received epoch and updating `max_seen` are one atomic step. Nothing wires up node startup outside tests, so "restart as backup, then promote" is an assumed path. P6 compares epoch numbers, so after a reuse it can misname which term is newer; it cannot where P1 holds.

One review round (a fresh agent, no TLC) checked model against code. It found the re-promotion gap, that P3 under persisted epochs follows largely from P1, and that the L runs were unfinished at the time.

## All runs

TLC 1.7.4, Java 25, macOS arm64, 8 GB heap, 4 workers unless the name ends in `w1`. Bounds (epochs, appends, restarts, frames, heartbeats): S 4,2,1,2,1; M 4,3,1,2,2; L 6,3,2,3,2; XL 8,4,3,3,2. Baseline has 0 restarts. Full output of each run is in `tla_engine_models/history/EpochReuse/`. Not recorded: one `own_lost` S sanity run after the frame fix and two local dry runs of the CI step. "Stopped early (low disk)" means the runner stopped TLC with under 6 GiB free.

### Current model

| Run | Generated | Distinct | Depth | Seconds | Result |
|---|---:|---:|---:|---:|---|
| baseline-P1-S | 5216 | 1476 | 15 | 0.8 | no violation, finished |
| baseline-P2-S | 120 | 70 | 6 | 0.8 | violated, trace of 4 states |
| baseline-P3-S | 5216 | 1476 | 15 | 0.8 | no violation, finished |
| baseline-P5-S | 5216 | 1476 | 15 | 0.8 | no violation, finished |
| baseline-P6-S | 5216 | 1476 | 15 | 0.8 | no violation, finished |
| volatile_kept-P1-S | 46 | 41 | 5 | 0.8 | violated, trace of 4 states |
| volatile_kept-P2-S | 169 | 118 | 5 | 0.8 | violated, trace of 4 states |
| volatile_kept-P3-S | 110768 | 30111 | 20 | 1.2 | no violation, finished |
| volatile_kept-P5-S | 604 | 332 | 7 | 0.8 | violated, trace of 5 states |
| volatile_kept-P6-S | 1741 | 807 | 7 | 0.8 | violated, trace of 7 states |
| volatile_lost-P1-S | 46 | 41 | 5 | 0.6 | violated, trace of 3 states |
| volatile_lost-P2-S | 180 | 115 | 5 | 0.8 | violated, trace of 4 states |
| volatile_lost-P3-S | 501 | 296 | 6 | 0.8 | violated, trace of 6 states |
| volatile_lost-P5-S | 693 | 368 | 6 | 0.8 | violated, trace of 5 states |
| volatile_lost-P6-S | 2033 | 943 | 7 | 0.8 | violated, trace of 7 states |
| own_lost-P1-S | 52786 | 13647 | 19 | 0.8 | no violation, finished |
| own_lost-P2-S | 357 | 209 | 6 | 0.8 | violated, trace of 5 states |
| own_lost-P3-S | 52786 | 13647 | 19 | 1.0 | no violation, finished |
| own_lost-P5-S | 52786 | 13647 | 19 | 0.8 | no violation, finished |
| own_lost-P6-S | 52786 | 13647 | 19 | 0.8 | no violation, finished |
| all_lost-P1-S | 48037 | 12324 | 19 | 0.8 | no violation, finished |
| all_lost-P2-S | 489 | 253 | 6 | 0.8 | violated, trace of 5 states |
| all_lost-P3-S | 48037 | 12324 | 19 | 1.0 | no violation, finished |
| all_lost-P5-S | 48037 | 12324 | 19 | 1.0 | no violation, finished |
| all_lost-P6-S | 48037 | 12324 | 19 | 1.0 | no violation, finished |
| baseline-P4-S | 441 | 190 | 8 | 0.8 | violated, trace of 6 states |
| baseline_recvpos-P3-S | 176 | 97 | 6 | 0.8 | violated, trace of 5 states |
| volatile_kept_jpos-P3-S | 108818 | 29332 | 20 | 1.2 | no violation, finished |
| volatile_lost_jpos-P3-S | 823 | 436 | 6 | 0.8 | violated, trace of 6 states |
| all_lost-P1-S-parity | 779 | 379 | 7 | 0.8 | violated, trace of 5 states |
| all_lost-P5-S-fencing | 887 | 412 | 7 | 0.8 | violated, trace of 6 states |
| baseline-P1-M | 126518 | 23102 | 18 | 1.2 | no violation, finished |
| baseline-P3-M | 126518 | 23102 | 18 | 1.2 | no violation, finished |
| baseline-P5-M | 126518 | 23102 | 18 | 1.2 | no violation, finished |
| baseline-P6-M | 126518 | 23102 | 18 | 1.2 | no violation, finished |
| volatile_kept-P3-M | 28339 | 10211 | 10 | 1.0 | violated, trace of 10 states |
| volatile_kept_jpos-P3-M | 3944547 | 691907 | 23 | 6.1 | no violation, finished |
| own_lost-P1-M | 1063226 | 185462 | 22 | 2.5 | no violation, finished |
| own_lost-P3-M | 1063226 | 185462 | 22 | 2.4 | no violation, finished |
| own_lost-P5-M | 1063226 | 185462 | 22 | 2.2 | no violation, finished |
| own_lost-P6-M | 1063226 | 185462 | 22 | 2.2 | no violation, finished |
| all_lost-P1-M | 980337 | 169797 | 22 | 2.2 | no violation, finished |
| all_lost-P3-M | 980337 | 169797 | 22 | 2.2 | no violation, finished |
| all_lost-P5-M | 980337 | 169797 | 22 | 2.2 | no violation, finished |
| all_lost-P6-M | 980337 | 169797 | 22 | 2.2 | no violation, finished |
| volatile_kept_jpos-P3-L | 684,866,119 | 132,827,310 | >=28 | 1115.2 | stopped early (low disk), no violation so far |
| volatile_kept-P3-L | 60131 | 22637 | 10 | 1.0 | violated, trace of 10 states |
| baseline-P1P3P5P6-L | 830909 | 145662 | 24 | 2.3 | no violation, finished |
| all_lost-P1P3P5P6-L | 49157007 | 7886459 | 31 | 61.6 | no violation, finished |
| own_lost-P1P3P5P6-L | 54206110 | 8745482 | 31 | 64.2 | no violation, finished |
| own_kept-P1P3P5P6-L | 51329230 | 8194287 | 31 | 84.1 | no violation, finished |
| own_lost-P1P3P5P6-XL | 373,669,806 | 81,177,691 | >=22 | 601.9 | stopped early (low disk), no violation so far |
| all_lost-P1P3P5P6-XL | 491,763,916 | 103,688,749 | >=23 | 627.4 | stopped early: killed from outside (SIGKILL), cause unknown; no violation so far |
| baseline-P1P3P5P6-XL | 27826315 | 4400583 | 32 | 39.5 | no violation, finished |
| own_lost-P5-S-repromote | 5577 | 2441 | 8 | 0.8 | violated, trace of 8 states |
| own_lost-P6-S-repromote | 5160 | 2251 | 9 | 0.8 | violated, trace of 8 states |
| all_lost-P6-S-fencing | 1732 | 750 | 8 | 0.8 | violated, trace of 7 states |
| own_lost-P4-S | 2429 | 1021 | 8 | 0.8 | violated, trace of 7 states |
| volatile_kept-P1-S-w1 | 20 | 18 | 3 | 0.8 | violated, trace of 3 states |
| volatile_kept-P5-S-w1 | 333 | 192 | 5 | 0.8 | violated, trace of 5 states |
| volatile_kept-P6-S-w1 | 1333 | 632 | 7 | 0.8 | violated, trace of 7 states |
| volatile_lost-P3-S-w1 | 647 | 336 | 6 | 0.8 | violated, trace of 6 states |
| baseline-P2-S-w1 | 35 | 25 | 4 | 0.8 | violated, trace of 4 states |
| volatile_kept-P3-M-w1 | 36710 | 12779 | 10 | 1.0 | violated, trace of 10 states |
| all_lost-P5P6-S-repromote | 137772 | 32333 | 15 | 1.2 | no violation, finished |
| all_lost-P1P3P5P6-L-repromote | 254158188 | 37596391 | 23 | 301.6 | no violation, finished |
| all_kept-P1P3P5P6-L-repromote | 231112692 | 33502724 | 23 | 293.2 | no violation, finished |
| own_lost-P1P3-L-repromote | 327413474 | 49153239 | 25 | 372.5 | no violation, finished |
| all_kept-P1P3P5P6-L | 46411731 | 7361469 | 30 | 52.3 | no violation, finished |

### Committed `.cfg` files, run directly (M bound)

| Config | TLC exit |
|---|---:|
| ModelEpochReuse_persisted_all | 0 |
| ModelEpochReuse_persisted_own | 0 |
| ModelEpochReuse_volatile_kept | 12 |
| ModelEpochReuse_volatile_lost | 12 |

### Superseded: frames outlived both ends (v2)

| Run | Generated | Distinct | Depth | Seconds | Result |
|---|---:|---:|---:|---:|---|
| baseline-P1-S | 5216 | 1476 | 15 | 0.7 | no violation, finished |
| baseline-P2-S | 86 | 54 | 5 | 0.6 | violated, trace of 4 states |
| baseline-P3-S | 5216 | 1476 | 15 | 0.7 | no violation, finished |
| baseline-P5-S | 5216 | 1476 | 15 | 0.7 | no violation, finished |
| baseline-P6-S | 5216 | 1476 | 15 | 0.7 | no violation, finished |
| volatile_kept-P1-S | 56 | 44 | 4 | 0.6 | violated, trace of 3 states |
| volatile_kept-P2-S | 149 | 97 | 5 | 0.7 | violated, trace of 4 states |
| volatile_kept-P3-S | 95052 | 26494 | 20 | 1.0 | no violation, finished |
| volatile_kept-P5-S | 350 | 203 | 6 | 0.6 | violated, trace of 5 states |
| volatile_kept-P6-S | 1885 | 841 | 7 | 0.7 | violated, trace of 7 states |
| volatile_lost-P1-S | 49 | 41 | 4 | 0.6 | violated, trace of 3 states |
| volatile_lost-P2-S | 141 | 100 | 5 | 0.6 | violated, trace of 4 states |
| volatile_lost-P3-S | 528 | 305 | 6 | 0.7 | violated, trace of 6 states |
| volatile_lost-P5-S | 549 | 301 | 7 | 0.7 | violated, trace of 5 states |
| volatile_lost-P6-S | 1689 | 808 | 7 | 0.7 | violated, trace of 7 states |
| own_lost-P1-S | 51331 | 13209 | 19 | 0.9 | no violation, finished |
| own_lost-P2-S | 361 | 217 | 6 | 0.7 | violated, trace of 5 states |
| own_lost-P3-S | 51331 | 13209 | 19 | 0.8 | no violation, finished |
| own_lost-P5-S | 51331 | 13209 | 19 | 0.8 | no violation, finished |
| own_lost-P6-S | 51331 | 13209 | 19 | 0.8 | no violation, finished |
| all_lost-P1-S | 46582 | 11886 | 19 | 0.8 | no violation, finished |
| all_lost-P2-S | 421 | 227 | 6 | 0.6 | violated, trace of 5 states |
| all_lost-P3-S | 46582 | 11886 | 19 | 0.9 | no violation, finished |
| all_lost-P5-S | 46582 | 11886 | 19 | 0.9 | no violation, finished |
| all_lost-P6-S | 46582 | 11886 | 19 | 0.9 | no violation, finished |
| baseline-P4-S | 388 | 175 | 7 | 0.7 | violated, trace of 6 states |
| baseline_recvpos-P3-S | 184 | 100 | 6 | 0.7 | violated, trace of 5 states |
| all_lost-P1-S-parity | 896 | 430 | 7 | 0.7 | violated, trace of 5 states |
| all_lost-P5-S-fencing | 657 | 326 | 7 | 0.7 | violated, trace of 5 states |
| baseline-P1-M | 126518 | 23102 | 18 | 1.0 | no violation, finished |
| baseline-P3-M | 126518 | 23102 | 18 | 1.0 | no violation, finished |
| baseline-P5-M | 126518 | 23102 | 18 | 1.1 | no violation, finished |
| baseline-P6-M | 126518 | 23102 | 18 | 1.0 | no violation, finished |
| volatile_kept-P3-M | 30566 | 10897 | 10 | 0.8 | violated, trace of 10 states |
| own_lost-P1-M | 1029037 | 179129 | 22 | 2.4 | no violation, finished |
| own_lost-P3-M | 1029037 | 179129 | 22 | 2.1 | no violation, finished |
| own_lost-P5-M | 1029037 | 179129 | 22 | 2.1 | no violation, finished |
| own_lost-P6-M | 1029037 | 179129 | 22 | 2.2 | no violation, finished |
| all_lost-P1-M | 946148 | 163464 | 22 | 2.0 | no violation, finished |
| all_lost-P3-M | 946148 | 163464 | 22 | 2.0 | no violation, finished |
| all_lost-P5-M | 946148 | 163464 | 22 | 2.1 | no violation, finished |
| all_lost-P6-M | 946148 | 163464 | 22 | 2.1 | no violation, finished |
| own_lost-P5-L | 19699 | 7496 | 9 | 0.8 | violated, trace of 9 states |
| own_lost-P6-L | 17453 | 6661 | 9 | 0.8 | violated, trace of 9 states |
| volatile_kept-P3-L | 58800 | 20541 | 10 | 1.0 | violated, trace of 10 states |
| baseline-P1P3P5P6-L | 830909 | 145662 | 24 | 2.0 | no violation, finished |
| all_lost-P1P3P5P6-L | 42300714 | 6691350 | 31 | 51.9 | no violation, finished |
| own_lost-P1P3-L | 48441755 | 7724940 | 31 | 58.2 | no violation, finished |

One further run (`volatile_kept` P3 L) was stopped by hand to change the model and has no row.

### Superseded: before P6 (v1)

| Run | Generated | Distinct | Depth | Seconds | Result |
|---|---:|---:|---:|---:|---|
| baseline-P4-S | 362 | 168 | 7 | 0.8 | violated, trace of 6 states |
| baseline-P1-S | 5216 | 1476 | 15 | 0.7 | no violation, finished |
| baseline-P2-S | 68 | 45 | 5 | 0.7 | violated, trace of 4 states |
| baseline-P3-S | 5216 | 1476 | 15 | 0.7 | no violation, finished |
| baseline-P5-S | 5216 | 1476 | 15 | 0.8 | no violation, finished |
| volatile_kept-P1-S | 69 | 53 | 4 | 0.7 | violated, trace of 3 states |
| volatile_kept-P2-S | 168 | 110 | 5 | 0.7 | violated, trace of 4 states |
| volatile_kept-P3-S | 59156 | 15660 | 20 | 0.9 | no violation, finished |
| volatile_kept-P5-S | 593 | 304 | 7 | 0.8 | violated, trace of 5 states |
| volatile_lost-P1-S | 65 | 51 | 4 | 0.7 | violated, trace of 3 states |
| volatile_lost-P2-S | 172 | 115 | 5 | 0.7 | violated, trace of 4 states |
| volatile_lost-P3-S | 517 | 288 | 6 | 0.7 | violated, trace of 6 states |
| volatile_lost-P5-S | 431 | 247 | 6 | 0.7 | violated, trace of 5 states |
| own_lost-P1-S | 44616 | 11298 | 19 | 0.8 | no violation, finished |
| own_lost-P2-S | 427 | 239 | 6 | 0.7 | violated, trace of 5 states |
| own_lost-P3-S | 44616 | 11298 | 19 | 0.9 | no violation, finished |
| own_lost-P5-S | 44616 | 11298 | 19 | 0.9 | no violation, finished |
| all_lost-P1-S | 40194 | 10087 | 19 | 0.9 | no violation, finished |
| all_lost-P2-S | 447 | 237 | 6 | 0.7 | violated, trace of 5 states |
| all_lost-P3-S | 40194 | 10087 | 19 | 0.8 | no violation, finished |
| all_lost-P5-S | 40194 | 10087 | 19 | 0.9 | no violation, finished |
| baseline_recvpos-P3-S | 143 | 83 | 6 | 0.6 | violated, trace of 5 states |
| all_lost-P1-S-parity | 1025 | 468 | 7 | 0.7 | violated, trace of 5 states |
| all_lost-P5-S-fencing | 778 | 379 | 7 | 0.7 | violated, trace of 5 states |
| baseline-P1-M | 126518 | 23102 | 18 | 1.1 | no violation, finished |
| baseline-P3-M | 126518 | 23102 | 18 | 1.0 | no violation, finished |
| baseline-P5-M | 126518 | 23102 | 18 | 1.0 | no violation, finished |
| volatile_kept-P3-M | 28385 | 9684 | 10 | 0.8 | violated, trace of 10 states |
| own_lost-P1-M | 890371 | 153787 | 22 | 1.8 | no violation, finished |
| own_lost-P3-M | 890371 | 153787 | 22 | 1.8 | no violation, finished |
| own_lost-P5-M | 890371 | 153787 | 22 | 1.7 | no violation, finished |
| all_lost-P1-M | 812991 | 139342 | 22 | 2.0 | no violation, finished |
| all_lost-P3-M | 812991 | 139342 | 22 | 2.0 | no violation, finished |
| all_lost-P5-M | 812991 | 139342 | 22 | 2.1 | no violation, finished |
| own_lost-P5-L | 13000 | 5089 | 9 | 0.8 | violated, trace of 9 states |

### Failed: a variable unassigned in one action

| Run | Generated | Distinct | Depth | Seconds | Result |
|---|---:|---:|---:|---:|---|
| baseline-P1-S | 16 | 9 | 4 | 0.7 | TLC error, exit 75 |
| baseline-P2-S | 16 | 9 | 4 | 0.6 | TLC error, exit 75 |
| baseline-P3-S | 20 | 12 | 4 | 0.6 | TLC error, exit 75 |
| baseline-P5-S | 16 | 9 | 4 | 0.6 | TLC error, exit 75 |
| baseline-P6-S | 16 | 9 | 4 | 0.7 | TLC error, exit 75 |
| volatile_kept-P1-S | 23 | 17 | 4 | 0.7 | violated, trace of 3 states |
| volatile_kept-P2-S | 26 | 19 | 4 | 0.7 | TLC error, exit 75 |
| volatile_kept-P3-S | 42 | 29 | 4 | 0.6 | TLC error, exit 75 |
| volatile_kept-P5-S | 30 | 22 | 4 | 0.6 | TLC error, exit 75 |
| volatile_kept-P6-S | 30 | 22 | 4 | 0.6 | TLC error, exit 75 |
| volatile_lost-P1-S | 23 | 17 | 4 | 0.7 | violated, trace of 3 states |
| volatile_lost-P2-S | 30 | 22 | 4 | 0.6 | TLC error, exit 75 |
| volatile_lost-P3-S | 39 | 28 | 4 | 0.6 | TLC error, exit 75 |
| volatile_lost-P5-S | 30 | 22 | 4 | 0.6 | TLC error, exit 75 |
| volatile_lost-P6-S | 30 | 22 | 4 | 0.6 | TLC error, exit 75 |
| own_lost-P1-S | 26 | 19 | 4 | 0.6 | TLC error, exit 75 |
| own_lost-P2-S | 45 | 32 | 4 | 0.6 | TLC error, exit 75 |
| own_lost-P3-S | 41 | 29 | 4 | 0.6 | TLC error, exit 75 |
| own_lost-P5-S | 26 | 19 | 5 | 0.7 | TLC error, exit 75 |
| own_lost-P6-S | 30 | 22 | 4 | 0.6 | TLC error, exit 75 |
| all_lost-P1-S | 26 | 19 | 4 | 0.6 | TLC error, exit 75 |
| all_lost-P2-S | 52 | 37 | 4 | 0.6 | TLC error, exit 75 |
| all_lost-P3-S | 30 | 22 | 4 | 0.7 | TLC error, exit 75 |
| all_lost-P5-S | 30 | 22 | 4 | 0.7 | TLC error, exit 75 |
| all_lost-P6-S | 26 | 19 | 4 | 0.7 | TLC error, exit 75 |
| baseline-P4-S | 20 | 12 | 4 | 0.7 | TLC error, exit 75 |
| baseline_recvpos-P3-S | 16 | 9 | 4 | 0.7 | TLC error, exit 75 |
| all_lost-P1-S-parity | 35 | 25 | 4 | 0.6 | TLC error, exit 75 |
| all_lost-P5-S-fencing | 26 | 19 | 4 | 0.7 | TLC error, exit 75 |

## 2026-12-23: the fix, and how the code maps to the model

Every higher epoch is now saved before it is acted on ([engine/EPOCH_PERSISTENCE.md](../engine/EPOCH_PERSISTENCE.md)). This is the model's `Persist = "all"`, which was **model-checked within bounds** to L (6 epochs, 3 appends, 2 restarts, 3 frames, 2 heartbeats) with no violation of P1, P3, P5 or P6. The model was not changed or rerun by hand for this section; CI still runs it at M. The model checks the design, not the C++. The rows below were matched by reading. Sections above describe the code before this change.

| Model step | Code (`engine/src`) |
|---|---|
| `Promote`: pick `NextOwned`, write `disk` | `heartbeat.cpp:248-254`, `save(next)` at `:256` |
| `ActOnPersisted`: role, epoch, maxSeen | `heartbeat.cpp:260-263` |
| `Learn`: maxSeen, step down, `disk` (one step) | `heartbeat.cpp:295-298` (memory), `save` `:303`, `saved_` `:307`, then `apply()` `:316` |
| `RuleD` | `heartbeat.cpp:281-282`, `:291-292`; reached from `replication.cpp:474` |
| `ReceiveHeartbeat` | `heartbeat.cpp:459` (primary), `:506` (backup) |
| `Replicate` requires `epoch = maxSeen` | `replication.cpp:304` |
| `Restart`: `maxSeen = disk`, backup, epoch 0 | `heartbeat.cpp:165-166`; constructor defaults for the rest |

**In the model, not in the code.** `ActOnPersisted` has an "overtaken" branch, where a higher epoch arrives between the write and the act. `gate_` is held across both, so the code cannot take it. `pos` and `id` are model-only, as before.

**In the code, not in the model.**
- `Learn` is atomic in the model. In the code, `max_seen_` rises and the primary steps down before the save. A crash in between has applied nothing, which reads as a lost message.
- Failed, short or torn writes, `saved_`, the retry, the checksum, the lock file, the "new node" option and the flush on load. These have C++ tests only.
- The model lets only a backup promote; `promote()` still has no such guard. The runs with re-promotion found no violation under `all`.

Tests: `engine/tests/epoch_persist_test.cpp`, including 360 SIGKILLs at random steps. P2 is unchanged.
