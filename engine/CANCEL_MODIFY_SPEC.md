# Cancel and modify

## 1. Commands

A command is `New`, `Cancel`, `Modify`, `Replace` or `Execute`. All commands for a symbol go through that
symbol's worker queue, so they are applied in the order they were queued. Every command carries an order id
and a symbol id (the symbol picks the worker).

- `Cancel(order_id, symbol_id, owner)`
- `Modify(order_id, symbol_id, price, qty, owner)`: `qty` is the new **total** quantity, filled part included.
- `Replace(order_id, symbol_id, price, qty, owner)`: as Modify, but `qty` is the new **open** quantity. For
  feeds that do not report fills (ITCH).
- `Execute(order_id, symbol_id, qty, owner)`: a fill that happened elsewhere. Reduces the resting order by
  min(qty, open), adds that to its filled quantity, keeps priority, removes it at zero. Matches nothing and
  publishes no trade. For feeds only.

## 2. Which order is meant

A request refers to the order that is **resting** under that id on that symbol when the worker processes the
request. Otherwise it is rejected as `unknown or closed order`: never existed, fully filled, already
cancelled, not yet arrived, or resting under a different symbol. A rejected request changes nothing and never
creates a book.

**Owner.** Each order carries an owner tag (`Order::source`, from `MatchingEngine::new_source()`). If the
resting order's tag is not 0, a request with a different tag is rejected as `not the owner`. Tag 0 means
unowned: any request may act on it.

## 3. Cancel

Removes the open quantity and reports `Cancelled` with `filled` (cumulative) and `leaves` (the quantity
removed). Cost does not depend on the number of orders in the book.

## 4. Modify

Any failed check rejects the whole request and leaves the order untouched. `route()` checks the price (range and
tick) before queueing, so a bad price is reported even for an unknown id; the worker then checks the id and the
owner.

Then, with `filled` the quantity already filled and `open` the quantity resting:

1. New total <= `filled` (including 0): treated as a cancel; reports `Cancelled`.
2. Same price and new total - `filled` <= `open`: the open quantity is reduced in place (or unchanged).
   **Priority is kept.** Reports `Replaced`.
3. Otherwise (more quantity, or any price change): **priority is lost.** Reports `Replaced`, then matches the
   new open quantity at the new price like an incoming order; a remainder rests at the back of its level.

`Replaced` is published before the trades it causes. Its `leaves` is the new open quantity before matching.
`filled` carries over: it is cumulative for the life of the order. The side cannot be changed.

## 5. Output order

Trades, `Cancelled`, `Replaced` and the two request rejects (`CancelRejected`, `ModifyRejected`) from one
worker leave through one queue, in the order the worker produced them. `pop_event()` returns that stream.
`pop_trade()` returns only trades and moves reports aside for `pop_report()` (at most 65,536; the oldest is
dropped and counted). A reader that uses `pop_event()` must not also use the other two.

Rejects of a `New` order are reported by `pop_reject()`, as before.

## 6. Races

| Request arrives | Result |
|---|---|
| Cancel or modify after the order fully filled | reject, `unknown or closed order` |
| Cancel after a partial fill | open remainder cancelled; report carries the filled quantity |
| Modify after a partial fill, new total > filled | open becomes new total - filled (rules 4.2 / 4.3) |
| Modify after a partial fill, new total <= filled | cancelled |
| Cancel or modify after a cancel | reject |
| Request queued before its order (another thread) | reject; the order then rests normally |
| Cancel and modify queued back to back | applied in queue order |
| Request while the engine is stopping or the queue cannot clear | refused by `route()` with that reason |

## 7. A full order pool

A worker holds at most 100,000 resting orders. A slot is taken only for a quantity that has to **rest**:

- An incoming order that can trade does trade. Its remainder, if any, is rejected with `order pool full` only
  when no slot is free.
- A remainder left after trading means a resting order was consumed, which freed a slot; so a `New` rejected
  as `order pool full` has no fills.
- Slots freed by a cancel or a fill are reusable at once.
- A modify never fails for lack of a slot: it uses the one its order already holds.

## 8. Reusing an order id

An id may be reused as soon as the order holding it has closed (filled, cancelled, or rejected). A request
applies to whatever rests under the id when it is processed, so a submitter who reuses ids must not have
requests still in flight for the old order. Two resting orders with one id are refused per worker, as before.
The gateway never reuses ids.

**Issued ids.** `new_order_id()` starts at 2^63 (`kIssuedIdBase`) and never repeats. `route()` (and so the
Python `submit` and the ITCH replayer) refuses a `New` with an id of 2^63 or more as `reserved order id`, so a
caller's own ids cannot collide with the gateway's. Only the gateway and `replay()` add orders under issued ids.
A cancel or modify may name any id; the owner tag decides whether it may act.

## 9. Gateway (FIX)

- `35=D` new, `35=F` cancel (`41` OrigClOrdID, `11`), `35=G` replace (`41`, `11`, `38` new total quantity,
  `44` new price). `55` (symbol) and `54` (side) are required and must match the order.
- Replies: `39=4` cancelled, `39=5` replaced (`14` filled, `151` open), and `35=9` cancel reject (`434=1`
  cancel, `434=2` replace, `58` reason). `39=` is always the last field.
- A D, F or G without a usable `54`, a `55`, or (D and G) a `38` or `44` is refused with `58=missing or invalid
  side`, `missing symbol`, `missing quantity` or `missing price`: `39=8` for D, `35=9` for F and G. The reject of
  a D with no usable side carries no `54`. A message with no `11` (or F/G with no `41`) is still ignored: there
  is nothing to name in a reply.
- A client can only name its own orders: ClOrdIDs are looked up per connection.
- A new order, or a new `11` on F/G, must not equal a ClOrdID still in use on that connection
  (`duplicate ClOrdID`).
- An order takes at most **1,000 replaces**, counting those not yet answered; a refused one does not count.
  Further ones get `35=9`, `434=2`, `58=too many replaces`; cancel is always allowed. No ClOrdID is ever dropped
  from a live order, so none can be used again while its order is open: the limit, not forgetting, is what
  bounds the list. To go on replacing, cancel and send a new order (it gets a new issued id).
- After a `35=G` is sent, later requests may use either its `11` or an earlier one as `41`; fills carry the
  old ClOrdID until the replace is acknowledged.
- **Cancel on disconnect** (constructor argument, on by default). When a connection closes for any reason (end of
  stream, socket error, slow-client drop, `stop()`), its resting orders are cancelled with ordinary `Cancel`
  commands, so a sequencer sees nothing different from a client's `35=F`; the gateway journals neither. A `New`
  still queued is ahead of its cancel on the same worker, so it cannot stay resting; like any resting order it can
  trade until the cancel is applied, and it is not told. Cancels the engine cannot take yet (queue full, engine
  stopped) are kept and retried. `stop()` retries until 2 seconds pass without progress, then gives up on what is
  left: **those orders stay resting and no one can cancel them** (a new gateway has another owner tag); the count
  is written to stderr. The cancels `stop()` makes are not reported to the still-connected client, and it may not
  be told of fills that happen while they are applied.
  Orders of other connections are not touched.
- With it off, orders left resting by a disconnected client **cannot be cancelled by anyone**; they can still trade.
- Replies a slow client has not read are queued, up to 16 MiB per connection; past that it is disconnected.
- Gateway order ids come from the engine's counter and are **issued ids** (section 8): no caller's order can
  sit under one, so a client cannot act on, or be told of fills for, an order it did not send.
- **Price scale.** `units_per_currency` (a power of ten, 1 to 10^9) says how many engine price units make one
  unit of currency. `start()` throws without it. `44=` is in currency and is converted with integer
  arithmetic; a price that is not a whole number of units, or not on the engine's tick, is rejected. `31=` is
  reported in currency. Quantities are not scaled.

## 10. ITCH replay

| Message | Fields | Applied as |
|---|---|---|
| `A` | id, symbol, side, price, qty | New |
| `M` | id, new_qty, new_price | Replace (`new_qty` is read as the new open quantity; the format does not say); 0 cancels |
| `D` | id | Cancel |
| `T` | buy id, sell id, qty | Execute on the one side this replayer added. **Ignored when both sides were added**, because the engine has already matched them, and when neither was |

**What is remembered.** Ids of orders still in the engine (at most its resting orders plus those queued), and of
the last 65,536 that closed without a `D`. The engine tells the replayer when one of its orders leaves
(`Order::tracked`, `take_closed()`); it collects this after each `A` and at the end of a replay. `M` and `D` for a
closed id are not sent (so no longer count as `unknown or closed order`). A `T` may follow the fill the engine
made itself, so a recently closed id still counts as added (until a `D` names it). **Limit:** a `T` naming an id that closed more than
65,536 closes earlier treats it as not added, and would apply the execution to the other side a second time.

`M`, `D` and `T` carry no symbol, so the replayer remembers id -> symbol for the orders it added. The
replayer's orders and requests carry its own owner tag, so no one else can cancel them; its requests produce
no reports. If the feed reuses a live id under a second symbol, `M` and `D` go to both.

Still ignored: `T` between two orders it added, or between two it did not add; `T`'s price; every message's
timestamp; `M` and `D` for an id it did not add. The format is this repo's own (`A M D T`), not NASDAQ ITCH
5.0: it has no partial-cancel, separate replace or other message, and any other type byte stops the replay.

## 11. Replication and journal

The engine does not replicate or journal by itself, and the gateway does not either (neither did before). A
sequencer uses:

- `ReplicationLog::append_command(order)` then `MatchingEngine::replay(order)` or `route(order)`, **in the
  same order** on one thread.
- The payload is self-describing: magic, format version, command type, then fixed big-endian fields. Unknown
  magic, version, type or length is refused.
- Every command frame, adds included, is replication frame **version 2**. A node that only knows version 1
  drops the connection at the first one, so it can never apply part of a command stream. A new node accepts 1
  and 2. The epoch rules and the journal's `[length][payload]` layout are unchanged.
- A command may be journaled and then refused by the engine. Replay on an identically configured engine
  refuses it the same way. **One exception:** `replay()` accepts a `New` with an issued id, which `route()`
  refuses as `reserved order id`. A sequencer that applies with `route()` must not journal a caller's `New` with an
  id of 2^63 or more, or a backup will hold an order the primary does not. A refusal for `queue full` or `engine stopping` depends on timing: a replayer must
  stop and retry, not skip. The sequencer must likewise retry such a command on the primary until it is
  accepted before appending the next.
- `replay()` also moves the engine's owner counter past the command's, and for a `New` with an issued id the
  id counter, so a promoted backup does not issue them again. It accepts issued ids, which `route()` refuses, so
  a journal holding gateway orders must be applied with `replay()`. Create the replayer, and start the gateway, only after the replay: a tag they took
  earlier can equal one in the journal.
