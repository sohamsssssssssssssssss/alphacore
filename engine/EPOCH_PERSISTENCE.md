# Persisting the epoch: design

Fixes the two harms in [EPOCH_REUSE_FINDING.md](../specs/EPOCH_REUSE_FINDING.md): a restarted node takes an
epoch it used before (P1), or obeys a primary it had already replaced (P6). The model there persists every higher
epoch, own or received; within its bounds that removed both.

## Rule

The highest epoch seen (`max_seen`) is durable **before the node acts on it**: before `promote()` returns or
`is_primary()` turns true, and before `accept()` returns true for a higher epoch (so before the entry is applied
or the heartbeat counts). Two things happen before the save, both only restrictive: lower epochs are rejected, and
a primary steps down.

## Lease

`gate_` is held across save and act, so nothing changes epoch state in between. `mu_` is not held during the save,
so `append()` and the other readers never wait on a disk flush.

`saved_` is the epoch known to be durable; `max_seen_` may be ahead of it only during a save or after a failed one.

- `accept(e)`, e higher: under `mu_` raise `max_seen_` and step down; unlock; save; return true only if it saved.
- `accept(e)`, fast path (no disk, no `gate_`): `e == max_seen_`, `max_seen_ == saved_`, nothing to step down.
  Same-epoch heartbeats therefore do not touch the disk, except to retry after a failed save.
- `promote()`: choose `next`, save it, then set `epoch_`, `max_seen_`, `saved_`, `primary_` together. If the save
  fails, return 0 and change nothing.
- A heartbeat at `>= max_seen` still counts as hearing the peer even if the save failed, so a full disk does not
  by itself make a backup promote over a live primary.

## File

24 bytes, big-endian: magic `ACEP`, u32 version 1, u32 node id, u64 epoch, u32 CRC-32 of the first 20 bytes.

Write: `path.tmp`, full flush (`F_FULLFSYNC` on macOS, `fsync` on Linux, no fallback), `rename` over `path`, flush
the directory the same way. Every step is checked; a failure anywhere means "not saved".

Lock: `flock(LOCK_EX | LOCK_NB)` on `path.lock`, held for the life of the lease and never deleted. The epoch file
itself cannot carry the lock because `rename` replaces its inode. A second lease on the same path, in this process
or another, throws.

## Start

The path must be absolute, and the file itself must not be a symlink: either would let one node's history split in
two.

| State | Without "new node" | With "new node" |
|---|---|---|
| No file | refuse | write epoch 0 durably, then run |
| Valid file, this node | load | **refuse** (never reset; also stops a start script that always passes the option) |
| Wrong size, magic, version or checksum; wrong node id; unreadable | refuse | refuse |

A loaded file is flushed again (file and directory) before it is trusted: a process killed between `rename` and
the directory flush leaves an epoch that is visible but not yet durable. `path.tmp` is never read.

The old in-memory constructor remains for tests as `LeaderLease(id, kUnsafeForRestarts)`.

## What this does not fix

- Writes acknowledged before any backup has them (P2). `append()` still returns before replication.
- A backup that fails to save an entry's epoch drops that entry. Nothing re-sends it (no acknowledgements), so if
  the disk recovers, later entries apply after a gap. `rejected_stale()` also counts the drop;
  `save_failures()` on the lease tells them apart.
- A node that heard a higher epoch, failed to save it and then restarted has forgotten it.
- The journal is unchanged: no epoch, no positions, and a lost journal stays lost.
- Heartbeats are unauthenticated UDP. A bogus huge epoch is now remembered for good; a restart used to clear it.
- Deleting the epoch or lock file, restoring an old copy, or two different paths for one node defeat this.
- Power loss is not tested. SIGKILL keeps the page cache, so the tests check the order of flush calls, not that the
  drive honours them. Network filesystems are out of scope.
