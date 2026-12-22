# Epoch reuse after restart: plan and predictions

Written and committed before any TLC run on the new model. All line numbers are at `origin/main` `d85a8eb`.

## 1. What the code does

| Question | Answer | Where |
|---|---|---|
| What survives a restart? | No lease state. `epoch_`, `max_seen_`, `primary_` start at 0/false. | `engine/src/heartbeat.cpp:57-58`, `heartbeat.hpp:12-14` |
| | Unsent frames (`buffered_`) are lost: memory only. | `replication.hpp:84` |
| | The journal file survives. It holds `[len][payload]`: no epoch, no position. Nothing in the lease reads it. | `replication.cpp:172-174`, `replication.hpp:19-21` |
| | Only the sender journals. A backup does not journal what it applies. | `replication.cpp:474`, no journal write in `BackupReceiver` |
| How is the next epoch chosen? | Smallest epoch above `max_seen_` with the node's parity. A fresh node 0 picks 2, a fresh node 1 picks 1. | `heartbeat.cpp:96-110` |
| When? | A backup promotes after 3 receive timeouts, or the caller calls `promote()`. No production code wires up startup; only tests do. | `heartbeat.cpp:349-350` |
| What does a backup accept? | Frame version 1 or 2, length <= 1 MiB, epoch >= `max_seen_`. Equal epoch is accepted. A higher one raises `max_seen_`. | `replication.cpp:465-475`, `heartbeat.cpp:121-143` |
| | No sequence number: no gap, duplicate or position check. Entries are applied in arrival order. | `replication.cpp:458-477` |
| | One connection at a time; it is drained before the next is accepted. | `replication.cpp:443-481` |
| Who warns a restarted node? | Only a peer that is primary sends it heartbeats. A peer that is backup says nothing. | `heartbeat.cpp:361` |
| What does "acknowledged" mean? | `append()` returns true after the local journal write, even if the frame is only buffered. There is no backup acknowledgement. | `replication.cpp:317-323` |

**The code does not prevent reuse.** `fencing_test.cpp` test 4 already restarts a node with an empty lease and sees it promote to 2 again. It checks collision with the peer's epoch, not reuse of its own.

## 2. Model

`tla_engine_models/PrimaryBackupEpochReuse.tla`, new file.

- Two nodes. A restart is one step: role backup, lease 0, applied entries replaced by the journal (kept) or nothing (lost).
- A backup may promote at any time. This over-approximates the 3 timeouts; there is no missed-heartbeat counter and no partition flag (a delayed or dropped message covers it).
- Entry frames: FIFO per sender, any frame may be lost. Heartbeats: a set, delayed, reordered or lost.
- Position: the sender stamps each entry with the number of entries it holds. **This is model-only.** The C++ frame carries no position. An entry is identified by (term, position), so two terms never produce "the same" entry.
- Acknowledged: every successful append, as in the code.
- Persist modes: `none` (the code); `own` (the node's promoted epoch is written first, and it acts in a later step, with a crash possible between; on restart `max_seen` = that epoch); `all` (also writes every higher epoch received, before applying).

## 3. Properties

- **P1 one owner:** no epoch is taken by two primary terms, including two terms of one node.
- **P2 no lost entry:** there are never two different acknowledged entries at the same position.
- **P3 agreement:** two entries held by any nodes (or one node) with the same (epoch, position) are the same entry.
- **P4 progress:** reachability, not safety. With no restarts, TLC should *violate* "node 0 never applies an entry from a promoted node 1".
- **P5 no stale apply (added):** no node applies an entry whose epoch is below the highest epoch it has ever seen, across restarts.

P3 and P5 are the ones that show harm from reuse or forgetting. Each is also run with 0 restarts: a violation that appears there is not caused by restarting.

One control run, **P3recv**, replaces the stamped position with the receiver's apply count (the only position a C++ backup has), with 0 restarts.

## 4. Bounds

| Name | Max epoch | Appends (total) | Restarts (total) | Frames in flight per sender | Heartbeats in flight |
|---|---|---|---|---|---|
| S | 4 | 2 | 1 | 2 | 1 |
| M | 4 | 3 | 1 | 2 | 2 |
| L | 6 | 3 | 2 | 3 | 2 |

Baseline is the same bound with 0 restarts. TLC 1.7.4, 4 workers, 8 GB heap, `-deadlock`, at most 60 minutes per config, one property per run (so an early P1 violation cannot hide the others).

## 5. Predictions

Probability that TLC finds a violation at some bound up to L.

| Property | No restarts | none, journal kept | none, journal lost | own, journal lost | all, journal lost |
|---|---|---|---|---|---|
| P1 | 0.01 | 0.99 | 0.99 | 0.02 | 0.02 |
| P2 | 0.97 | 0.98 | 0.99 | 0.98 | 0.98 |
| P3 | 0.02 | 0.75 | 0.97 | 0.04 | 0.04 |
| P5 | 0.01 | 0.97 | 0.97 | 0.95 | 0.04 |

- P2 is expected to fail with no restarts at all: no quorum and no backup acknowledgement (`REPLICATION_FINDING.md`, "Still NOT guaranteed"). So P2 failing elsewhere says nothing about reuse.
- P3 with the journal kept needs a longer path: the node must have applied a peer entry that its journal does not record, so that its position after replay goes backwards.
- P5 under `own`: the node forgets the higher epoch it had *heard*, so a stale primary's frame is accepted. If so, persisting only the node's own epoch is not enough.
- P4: violated (that is, failover is reachable), 0.99.
- P3recv: violated with no restarts, 0.95 (a lost frame shifts later ones).

## 6. Mutation check

On copies, against `all` (which should pass P1 and P5): parity rule broken (`max_seen + 1`) must violate P1; rule (d) removed must violate P5.

## 7. Added after the first runs: P6

The first runs (kept in `tla_engine_models/history/EpochReuse/v1/`) showed that the shortest P5 violation is weak: the node that forgot accepts a frame from the *legitimate newer* primary, whose epoch is lower only because it never heard the old one. So P5 alone does not show harm.

- **P6 no deposed primary (added):** no node applies a frame whose epoch is below the highest it has ever seen *and* was taken before that epoch was taken. That is an old primary being obeyed after the receiver had heard of its successor.

Predicted probability of a violation, written before any run with P6: no restarts 0.02; none, journal kept 0.9; none, journal lost 0.9; own 0.85 (probably only at L); all 0.03.

Known when writing this: the v1 results (the runs table in the findings file lists them). P1-P5 and their predictions above are unchanged; every run is repeated because P6 adds history variables to the state.

## 8. Model error found in v2, and a second position rule

**Error.** `Restart` left frames in flight untouched, so a frame could be delivered after *both* its sender and its receiver had restarted. TCP cannot do that: the sender's restart loses `buffered_`, and the receiver's restart kills the connection that held anything already sent. The `own` P5 and P6 violations at L used such a delivery. The v2 runs are kept in `history/EpochReuse/v2_frames_outlive_both_ends/` and are **superseded**.

**Fix.** Each frame records its sender's incarnation. `Restart(n)` drops frames on their way to `n` whose sender has restarted since sending them.

**Position, second rule.** `PosMode = "journal"` stamps the sender's journal length, the nearest thing the C++ has to a position. It is run for P3 with the journal kept and lost.

Predictions, written before any run of the fixed model (the other rows of section 5 and P6 in section 7 stand):

| Run | Violation probability |
|---|---|
| `own`, P5 | 0.05 |
| `own`, P6 | 0.05 |
| `none` P5 and P6, kept and lost | 0.97 |
| P3, journal position, journal kept | 0.03 |
| P3, journal position, journal lost | 0.97 |

A larger bound XL (max epoch 8, 4 appends, 3 restarts, 3 frames, 2 heartbeats) is run for the configs that pass at L, for up to 60 minutes each.

## 9. Added after review: promote() on a node that is already primary

`LeaderLease::promote()` has no role check (`heartbeat.cpp:96-110`); only `backup_loop` checks `!is_primary()` (`:350`). The model allows promotion from backup only. The reviewer's scenario: under `own`, node 0 promotes again while primary with a frame still buffered, so the receiver can forget an epoch that the live sender has moved past.

Run `own_lost` P5 and P6 at S with the model's role guard removed (runner option `--mutant repromote`). Predicted violation: P5 0.95, P6 0.95. Also run, to close gaps the reviewer named: rule (d) removed against P6, and the P4 reachability check under `own`.

Both came out violated. One more, predicted before running: `all` with the same re-promotion (P5, P6, S) is violated with probability 0.03, so persisting every higher epoch seen would also close it.

## 10. Larger re-promotion runs, predicted before running

| Run | Violation probability |
|---|---|
| `all`, journal lost, re-promotion, P1 P3 P5 P6, L | 0.05 |
| `all`, journal kept, re-promotion, P1 P3 P5 P6, L | 0.05 |
| `own`, journal lost, re-promotion, P1 P3, L | 0.05 |
| `all`, journal kept, no mutant, P1 P3 P5 P6, L | 0.02 |
