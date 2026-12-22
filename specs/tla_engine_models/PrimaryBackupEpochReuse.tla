------------------------- MODULE PrimaryBackupEpochReuse -------------------------
(***************************************************************************
Epoch reuse after a restart (2 nodes). Plan, properties and predictions:
../EPOCH_REUSE_PLAN.md. Line numbers are engine/src at origin/main d85a8eb.
Bounded model checking only; nothing here is a proof.

A frame survives a restart of its sender (already on the wire) or of its
receiver (still in buffered_). It is lost if the sender restarts first and the
receiver after.

Over-approximations: a backup may promote at any time (heartbeat.cpp:349 waits
for 3 receive timeouts). Model-only: each entry carries `pos` and `id`; the C++
frame carries neither.
***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS
    MaxEpoch, MaxEntries, MaxRestarts,
    MaxFrames,      \* entry frames in flight per sender
    MaxHbs,         \* heartbeats in flight
    Persist,        \* "none" (the C++), "own", "all"
    KeepJournal,    \* BOOLEAN: the journal file survives a restart
    PosMode         \* position: "sender" entries held by the sender; "journal" its journal
                    \* length; "recv" the receiver's apply count

Nodes == {0, 1}
Max(a, b) == IF a >= b THEN a ELSE b
NextOwned(m, n) == IF (m + 1) % 2 = n THEN m + 1 ELSE m + 2   \* heartbeat.cpp:99-102

VARIABLES
    role, epoch, maxSeen,   \* LeaderLease, heartbeat.hpp:50-53
    disk,       \* persisted epoch (modes "own" and "all")
    pending,    \* epoch written to disk but not yet acted on (0: none)
    journal,    \* entries the node appended itself, replication.cpp:317
    hold,       \* entries in the node's state: own appends and applied frames
    frames,     \* frames[n]: FIFO of entries in flight from n (TCP and buffered_)
    hbs,        \* heartbeats in flight, <<sender, epoch>> (UDP)
    appends, restarts,
    \* history, read only by invariants
    used,       \* epochs some primary term has taken
    reused,     \* a term took an epoch in `used`
    acked,      \* every entry whose append() returned true
    highSeen,   \* highest epoch each node ever had, across restarts
    staleApplied,
    takenBefore,    \* <<a, b>>: epoch a was taken before epoch b was
    deposedApplied,
    inc         \* restarts per node; a frame's `inc` is its sender's at send time

vars == <<role, epoch, maxSeen, disk, pending, journal, hold, frames, hbs,
          appends, restarts, used, reused, acked, highSeen, staleApplied, takenBefore,
          deposedApplied, inc>>

\* Node 0 has booted as primary: promote() on a fresh lease gives 2.
Init ==
    /\ role = [n \in Nodes |-> IF n = 0 THEN "primary" ELSE "backup"]
    /\ epoch = [n \in Nodes |-> IF n = 0 THEN 2 ELSE 0]
    /\ maxSeen = [n \in Nodes |-> IF n = 0 THEN 2 ELSE 0]
    /\ disk = [n \in Nodes |-> IF n = 0 /\ Persist # "none" THEN 2 ELSE 0]
    /\ pending = [n \in Nodes |-> 0]
    /\ journal = [n \in Nodes |-> {}]
    /\ hold = [n \in Nodes |-> {}]
    /\ frames = [n \in Nodes |-> <<>>]
    /\ hbs = {}
    /\ appends = 0
    /\ restarts = 0
    /\ used = {2}
    /\ reused = FALSE
    /\ acked = {}
    /\ highSeen = maxSeen
    /\ staleApplied = FALSE
    /\ takenBefore = {}
    /\ deposedApplied = FALSE
    /\ inc = [n \in Nodes |-> 0]

\* promote(), heartbeat.cpp:96-110, once the epoch e is chosen.
Activate(n, e) ==
    /\ role' = [role EXCEPT ![n] = "primary"]
    /\ epoch' = [epoch EXCEPT ![n] = e]
    /\ maxSeen' = [maxSeen EXCEPT ![n] = e]
    /\ highSeen' = [highSeen EXCEPT ![n] = Max(@, e)]
    /\ reused' = (reused \/ e \in used)
    /\ used' = used \cup {e}
    /\ takenBefore' = takenBefore \cup {<<u, e>> : u \in used}

Promote(n) ==
    /\ role[n] = "backup"
    /\ pending[n] = 0
    /\ LET e == NextOwned(maxSeen[n], n) IN
       /\ e <= MaxEpoch
       /\ IF Persist = "none"
          THEN /\ Activate(n, e)
               /\ UNCHANGED <<disk, pending>>
          ELSE \* write first, act in a later step: a crash can fall between
               /\ disk' = [disk EXCEPT ![n] = e]
               /\ pending' = [pending EXCEPT ![n] = e]
               /\ UNCHANGED <<role, epoch, maxSeen, highSeen, reused, used, takenBefore>>
    /\ UNCHANGED <<journal, hold, frames, hbs, appends, restarts, acked, staleApplied>>
    /\ UNCHANGED deposedApplied
    /\ UNCHANGED inc

ActOnPersisted(n) ==
    /\ pending[n] # 0
    /\ pending' = [pending EXCEPT ![n] = 0]
    /\ IF pending[n] > maxSeen[n]
       THEN Activate(n, pending[n])
       ELSE UNCHANGED <<role, epoch, maxSeen, highSeen, reused, used, takenBefore>>   \* overtaken
    /\ UNCHANGED <<disk, journal, hold, frames, hbs, appends, restarts, acked, staleApplied>>
    /\ UNCHANGED deposedApplied
    /\ UNCHANGED inc

\* append(), replication.cpp:296-324. True (acknowledged) once journaled.
Replicate(n) ==
    /\ role[n] = "primary"
    /\ epoch[n] = maxSeen[n]                        \* current_epoch()
    /\ appends < MaxEntries
    /\ Len(frames[n]) < MaxFrames
    /\ LET x == [id |-> appends + 1, epoch |-> epoch[n], pos |-> Cardinality(IF PosMode = "journal" THEN journal[n] ELSE hold[n])] IN
       /\ journal' = [journal EXCEPT ![n] = @ \cup {x}]
       /\ hold' = [hold EXCEPT ![n] = @ \cup {x}]
       /\ frames' = [frames EXCEPT ![n] = Append(@, [e |-> x, inc |-> inc[n]])]
       /\ acked' = acked \cup {x}
    /\ appends' = appends + 1
    /\ UNCHANGED <<role, epoch, maxSeen, disk, pending, hbs, restarts, used, reused,
                   highSeen, staleApplied>>
    /\ UNCHANGED <<takenBefore, deposedApplied>>
    /\ UNCHANGED inc

\* accept(), heartbeat.cpp:121-143: rules (a) and (e), for an epoch that is not stale.
Learn(d, e) ==
    /\ maxSeen' = [maxSeen EXCEPT ![d] = Max(@, e)]
    /\ highSeen' = [highSeen EXCEPT ![d] = Max(@, e)]
    /\ role' = IF role[d] = "primary" /\ e >= epoch[d]
               THEN [role EXCEPT ![d] = "backup"] ELSE role
    /\ disk' = IF Persist = "all" THEN [disk EXCEPT ![d] = Max(@, e)] ELSE disk

RuleD(e, d) == e >= maxSeen[d]                      \* replication.cpp:473-474

ReceiveFrame(s) ==
    /\ frames[s] # <<>>
    /\ frames' = [frames EXCEPT ![s] = Tail(@)]
    /\ LET d == 1 - s
           x == Head(frames[s]).e
           y == IF PosMode = "recv" THEN [x EXCEPT !.pos = Cardinality(hold[d])] ELSE x
       IN
       IF RuleD(x.epoch, d)
       THEN /\ Learn(d, x.epoch)
            /\ hold' = [hold EXCEPT ![d] = @ \cup {y}]
            /\ staleApplied' = (staleApplied \/ x.epoch < highSeen[d])
            /\ deposedApplied' = (deposedApplied \/
                   (x.epoch < highSeen[d] /\ <<x.epoch, highSeen[d]>> \in takenBefore))
       ELSE UNCHANGED <<role, maxSeen, highSeen, disk, hold, staleApplied, deposedApplied>>
    /\ UNCHANGED <<epoch, pending, journal, hbs, appends, restarts, used, reused, acked, takenBefore>>
    /\ UNCHANGED inc

SendHeartbeat(n) ==                                 \* only a primary sends, heartbeat.cpp:282, :361
    /\ role[n] = "primary"
    /\ <<n, epoch[n]>> \notin hbs
    /\ Cardinality(hbs) < MaxHbs
    /\ hbs' = hbs \cup {<<n, epoch[n]>>}
    /\ UNCHANGED <<role, epoch, maxSeen, disk, pending, journal, hold, frames, appends,
                   restarts, used, reused, acked, highSeen, staleApplied>>
    /\ UNCHANGED <<takenBefore, deposedApplied>>
    /\ UNCHANGED inc

ReceiveHeartbeat(h) ==
    /\ hbs' = hbs \ {h}
    /\ LET d == 1 - h[1] IN
       IF h[2] >= maxSeen[d]
       THEN Learn(d, h[2])
       ELSE UNCHANGED <<role, maxSeen, highSeen, disk>>
    /\ UNCHANGED <<epoch, pending, journal, hold, frames, appends, restarts, used, reused,
                   acked, staleApplied>>
    /\ UNCHANGED <<takenBefore, deposedApplied>>
    /\ UNCHANGED inc

LoseHeartbeat(h) ==
    /\ hbs' = hbs \ {h}
    /\ UNCHANGED <<role, epoch, maxSeen, disk, pending, journal, hold, frames, appends,
                   restarts, used, reused, acked, highSeen, staleApplied>>
    /\ UNCHANGED <<takenBefore, deposedApplied>>
    /\ UNCHANGED inc

LoseFrame(s, i) ==
    /\ frames' = [frames EXCEPT ![s] = SubSeq(@, 1, i - 1) \o SubSeq(@, i + 1, Len(@))]
    /\ UNCHANGED <<role, epoch, maxSeen, disk, pending, journal, hold, hbs, appends,
                   restarts, used, reused, acked, highSeen, staleApplied>>
    /\ UNCHANGED <<takenBefore, deposedApplied>>
    /\ UNCHANGED inc

\* Crash and restart in one step: LeaderLease() is all zero (heartbeat.cpp:57-58).
Restart(n) ==
    /\ restarts < MaxRestarts
    /\ restarts' = restarts + 1
    /\ role' = [role EXCEPT ![n] = "backup"]
    /\ epoch' = [epoch EXCEPT ![n] = 0]
    /\ maxSeen' = [maxSeen EXCEPT ![n] = disk[n]]   \* disk stays 0 when Persist = "none"
    /\ pending' = [pending EXCEPT ![n] = 0]
    /\ journal' = IF KeepJournal THEN journal ELSE [journal EXCEPT ![n] = {}]
    /\ hold' = [hold EXCEPT ![n] = journal'[n]]     \* applied frames are not journaled
    /\ inc' = [inc EXCEPT ![n] = @ + 1]
    \* Toward n: a dead sender's frames were on the dead connection. SelectSeq keeps FIFO order.
    /\ LET Live(f) == f.inc = inc[1 - n] IN
       frames' = [frames EXCEPT ![1 - n] = SelectSeq(@, Live)]
    /\ UNCHANGED <<disk, hbs, appends, used, reused, acked, highSeen, staleApplied>>
    /\ UNCHANGED <<takenBefore, deposedApplied>>

Next ==
    \/ \E n \in Nodes : Promote(n) \/ ActOnPersisted(n) \/ Replicate(n)
                        \/ SendHeartbeat(n) \/ Restart(n) \/ ReceiveFrame(n)
    \/ \E h \in hbs : ReceiveHeartbeat(h) \/ LoseHeartbeat(h)
    \/ \E s \in Nodes : \E i \in 1..Len(frames[s]) : LoseFrame(s, i)

Spec == Init /\ [][Next]_vars

---------------------------------------------------------------------------------
Held == hold[0] \cup hold[1]

P1_OneOwner == ~reused

P2_NoLostEntry == \A a, b \in acked : a.pos = b.pos => a.id = b.id

P3_Agreement ==
    \A a, b \in Held : (a.epoch = b.epoch /\ a.pos = b.pos) => a.id = b.id

\* Reachability, expected to be violated: node 0 applies an entry from a promoted node 1.
P4_NoFailover == \A x \in hold[0] : x.epoch % 2 = 0

P5_NoStaleApply == ~staleApplied

P6_NoDeposedPrimary == ~deposedApplied
=============================================================================
