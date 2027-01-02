# Crash recovery: design

Kill the process at any moment, restart, and get back the same book, with no acknowledged command lost and no trade
published twice. **Off by default:** without a `Sequencer` the engine and gateway behave exactly as before, and no
code on the matching path changes.

Code: `src/sequencer.hpp` / `.cpp`. Payloads are the existing `command_codec` ones. `ReplicationLog`'s journal is
not reused: it needs a leader lease, has no sequence number or checksum, never flushes, and its layout and the
replication wire format are not to change. The two stay separate; this adds no replication.

## One sequencer

One thread owns a `Sequencer`, and every command that changes the engine goes through it.

1. `append(command)` checks it the way `route()` does (price range, tick, zero quantity, reserved id), refuses it
   before anything is written, or gives it the next sequence number and holds it.
2. `commit()` writes the held records, flushes them (`F_FULLFSYNC` on macOS, `fsync` on Linux, no fallback), then
   applies them in order with `replay()` and reports each one done. Several records share one flush (group commit).
   Nothing is applied or acknowledged before the flush returns.
   `commit()` and `snapshot()` called from inside a done callback return false. If done throws, or the engine is
   stopped under a commit that then finds a queue full, the sequencer fails: the batch is on disk and the next
   start applies it.

`replay()` is the call recovery uses too, so live and recovered application cannot differ. `QueueFull` is retried
(draining the caller's events meanwhile), never skipped: the record is already in the journal.

**Acknowledged** means: the command is on disk and has its place in the order. After any restart it is applied
again, with the same outcome. It does not mean the order traded or rests: the engine can still refuse it
(duplicate id, book limit, full pool, unknown order), and recovery refuses it the same way.

**No answer** means unknown: an unacknowledged command may or may not be there after a restart.

## Journal file

```
header  "ACWL" | u32 version=1 | u32 workers | i64 min | i64 max | i64 tick | i64 band | u64 max books | u32 crc
record  u32 length=50 | u64 seq | u16 version=1 | 50 bytes command_codec | u32 crc (over everything before it)
```

Big-endian, CRC-32. `seq` starts at 1 and has no gaps. The header binds the journal to one engine configuration:
whether an order is refused depends on it, so a different one is refused at start.

Every record is the same size, which settles torn versus corrupt:

| At the end of the file | Action |
|---|---|
| fewer than 4 bytes, or `length` = 50 and fewer than 68 bytes | torn: cut, flush, report |
| at most 68 bytes, all zero | torn (size grew, data did not): cut, flush, report |
| anything else: wrong length, checksum, version, sequence number or payload, at any position | refuse to start, naming the offset |

A complete last record with a bad checksum is refused, not cut: cutting it could drop an acknowledged command.
A file shorter than the header that is a prefix of it (killed while creating) is rewritten.

An old `ReplicationLog` journal (`[u32 length][payload]`) starts with a zero byte, not `ACWL`, and is **refused**:
it has no configuration, sequence numbers or checksums to recover safely from.

## Snapshots

`<journal>.snap-<seq>`, taken every `snapshot_every` commands or on demand:
`stop()` (workers drain), `snapshot_all()`, `start()`. Pending events stay queued for the consumer.

```
"ACSN" | u32 version=1 | header's configuration | u64 seq | u32 chained crc of records 1..seq | u64 next order id |
u32 next source | u64 count | count commands (command_codec + u32 filled) | u32 crc
```

Written to `.tmp`, flushed, renamed, directory flushed. The newest two are kept. The journal is never shortened,
so any snapshot, or none, gives the same book. A snapshot that fails its checksum, configuration or history binding
is skipped for the one before it. A **valid** snapshot newer than the journal's end means acknowledged records are
missing: refuse to start.

A resting order is restored in priority order as `New(open + filled)` then `Execute(filled)`. If any order has
`open + filled` above 2^32 - 1, no snapshot is taken (the journal still has everything).

## Start

`Sequencer(engine, path)` takes a fresh, not yet started engine and returns with it started:

1. Open and `flock` the journal. A second process (or a second `Sequencer`) is refused.
2. Check every record. Cut a torn tail. Flush the file and its directory: bytes that survived SIGKILL may not be
   on disk yet.
3. Load the newest good snapshot, replay the records after it, set the order-id and owner counters.
4. `stop()`, discard every event and reject, `start()`. Replayed trades and reports are **not** published.

It only writes to cut a torn tail, so being killed during recovery and starting again is safe.

## Gateway

`Gateway(..., Sequencer*)`; null (the default) is today's gateway. With a sequencer:

- every command (new, cancel, replace, cancel on disconnect, cancel on stop) goes through it, committed once per
  poll loop;
- a new order gets `35=8 ... 39=0` after the flush (today it gets no acceptance). Cancel and replace replies come
  from the engine, which only sees flushed commands;
- on start, with `cancel_on_disconnect` (the default), resting orders with issued ids (only gateways create them)
  are cancelled, through the journal, before any client is accepted: their connections died with the process. With
  it off they stay, and no connection can cancel them, as after a disconnect today.

A gateway with a sequencer must be the only user of that sequencer and engine. `start()` throws if the cancels of
recovered orders cannot be journaled.

**After a restart a client sees** a dropped connection and a new, empty session: no ClOrdIDs, no replay of fills
or replies it did not receive. It must assume its orders were cancelled, after possibly trading.

## Failures

| Failure | Behaviour |
|---|---|
| write or flush error (disk full included) | the sequencer is failed for good: nothing from the batch is applied or acknowledged, the batch is cut off again if possible, and the gateway closes its connections. No flush is retried. Restart to continue |
| snapshot write error | that snapshot is skipped; the journal is unaffected |
| second process on the journal | refused at start |
| damaged journal | refused at start with path and offset |

## What this does not promise

- **Trade notices are at most once.** A crash after a command is applied and before its trades reach the consumer
  loses those notices for good. The book is right; the publication is gone.
- A journal shortened exactly at a record boundary (by something other than a crash) looks like a shorter journal.
  Only a snapshot that reaches further reveals it. Deleting or restoring old files defeats this.
- A power cut on a new journal (e.g. zero-extended header bytes), on a single record that crosses a page boundary
  (leaving part of the 68-byte record zeroed and part written), or during a flush of several records (leaving more than
  68 zero bytes, or a bad record with later data after it) stops the start until a person acts, though nothing
  acknowledged was damaged.
- With the engine stopped under a sequencer no snapshot is taken (the journal still has everything).
- The last record, if wiped to zeros, looks like one that never arrived and is cut.
- The header binds the engine's arguments, not the build: a binary with another order-pool size or other safety
  checks can refuse different orders on replay.
- A flush fails and the process dies before the batch is cut off: a restart reads it from the page cache, and a
  later power cut can still lose it.
- If the flush during recovery fails (for example, a disk writeback error), that start is refused, but a subsequent
  start opens a new file descriptor and `fsync` may not report the earlier writeback error again, so the next start
  treats the same page-cache data as safe.
- A damaged record stops the start until a person decides. There is no repair tool.
- No compaction: the journal grows about 68 bytes per command for ever.
- One machine, one disk. No replication, no protection from losing the disk.
- Power loss is not tested. SIGKILL keeps the page cache; tests check flush order and cut unflushed bytes off, not
  that the drive honours a flush. Network filesystems are out of scope.
- Fields outside `command_codec` (`tracked`) are not restored. `ITCHParser` and `route()` callers bypass the
  journal unless they use the sequencer.

## Predictions (written before any test was run)

| # | Test | Prediction | Result |
|---|---|---|---|
| P1 | 500+ SIGKILLs at named and random points | every one recovers; acknowledged commands all present; book equals reference; no trade pair seen twice; some trade notices missing (at most once) | held: final code 500+ kills on macOS and in CI, no recovery failed (first run: 572 kills, 11,353 of 12,350 trades published, the rest lost with the process) |
| P2 | kill during recovery, 5 in a row | same book as an uninterrupted recovery | held |
| P3 | every byte of a journal corrupted 4 ways | every case refused, none wrong | held: 736 bytes x 255 values refused by the parser, 2,347 of 2,347 full recoveries refused |
| P4 | every truncation length of the journal | the whole records present are recovered; never refused, never wrong | held: 737 lengths |
| P5 | every byte / length of a snapshot | that snapshot skipped, full book from the older one plus journal; never refused | held: 520 bytes, 3 values and every length |
| P6 | disk full (`RLIMIT_FSIZE`), injected flush error | nothing from the batch acknowledged; sequencer stays failed; restart gives the earlier commands | held |
| P7 | second sequencer, another process | refused | held |
| P8 | acknowledged commands vs flushed size | cutting the file to the last flushed size after a kill never loses an acknowledged command | held: every full run includes dozens of kills followed by cutting the unflushed bytes (47 in the first) |
| P9 | 1,000,000 commands (information) | full replay 1 to 5 s, under 500 MiB peak; from a snapshot near the end under 1 s | **wrong, faster**: 512 ms and 329 MiB full replay; 447 ms with a snapshot 100,000 commands from the end |
| P10 | existing tests, Release, ASan+UBSan, TSan | unchanged, all pass | held (TSan: the epoch, book-bug and cancel tests locally; the rest in CI) |
