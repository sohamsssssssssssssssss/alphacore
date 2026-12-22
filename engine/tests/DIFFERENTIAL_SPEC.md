# Differential test: the engine rules being compared

Line numbers below are from the commit that added this file and have since moved.

Rules below are read from the code at the commit this file was added in. Each rule
cites file:line. The reference matcher (`reference_matcher.hpp`) implements these
rules with `std::map<price, std::deque<order>>` per side per symbol; the test
(`differential_test.cpp`) feeds the same order stream to both and compares.

## Matching rules

| # | Rule | Source |
|---|------|--------|
| R1 | An incoming buy matches while the best ask price <= its limit; an incoming sell matches while the best bid price >= its limit. | `engine/src/engine.cpp:175`, `engine/src/engine.cpp:210` |
| R2 | Price priority: buys match the lowest ask level first, sells the highest bid level first. | `engine/src/engine.cpp:169`, `engine/src/engine.cpp:204`; level scan in `engine/src/flat_price_map.cpp:176-216` |
| R3 | Time priority: within a level, orders rest in arrival order (append at tail) and the head matches first. | `engine/src/flat_price_map.cpp:3-15` (`push_back`), `engine/src/engine.cpp:174`, `engine/src/engine.cpp:209` |
| R4 | Trade price is the resting order's price. | `engine/src/engine.cpp:180`, `engine/src/engine.cpp:215` |
| R5 | Fill qty is min(incoming remaining, resting remaining); one trade is printed per resting order touched. | `engine/src/engine.cpp:179-186`, `engine/src/engine.cpp:214-221` |
| R6 | A fully filled resting order leaves the book; a partly filled one keeps its place at the head of its level. | `engine/src/engine.cpp:188-192`, `engine/src/engine.cpp:223-227` |
| R7 | An incoming order with qty left after matching rests at its limit price, at the tail of that level. | `engine/src/engine.cpp:195-199`, `engine/src/engine.cpp:230-234` |
| R8 | A trade prints (buy id, sell id, price, qty, timestamp). | `engine/src/engine.hpp:14-20`, `engine/src/engine.cpp:241` |

## Routing, ordering and timestamps

| # | Rule | Source |
|---|------|--------|
| T1 | `route()` sends an order to worker `std::hash<uint32_t>(symbol_id) % workers` and spins until the input queue accepts it. | `engine/src/engine.cpp:289-298` |
| T2 | Books are per symbol; a worker holds the books of the symbols that hash to it. | `WorkerThread::find_or_create_book` |
| T3 | `snapshot_all()` returns one entry per book, sorted by `symbol_id`. | `MatchingEngine::snapshot_all` |
| T4 | Within one worker, orders are processed in the order they were pushed by a single producer (bounded MPSC ring, FIFO by ticket). | `engine/src/mpsc_queue.hpp:54-84`, `engine/src/mpsc_queue.hpp:118-133`, `engine/src/engine.cpp:125-142` |
| T5 | Trades from all workers go to one shared queue; per worker they appear in publish order. A full trade queue makes the worker spin until the consumer pops. | `engine/src/engine.cpp:237-245`, `engine/src/engine.hpp:92` |
| T6 | Order `timestamp_ns` is carried but not used for priority; arrival order decides. Trade `timestamp_ns` is `steady_clock` at publish time. | `engine/src/engine.cpp:13-18`, `engine/src/engine.cpp:241` |
| T7 | `stop()` clears the run flag and joins; each worker drains its input queue before exiting. | `engine/src/engine.cpp:139-141`, `engine/src/engine.cpp:275-287` |

## Capacity and invalid input

| # | Rule | Source |
|---|------|--------|
| C1 | Input queue per worker holds 65,536 orders; `route()` spins while it is full. | `engine/src/engine.hpp:56`, `engine/src/engine.cpp:295-297` |
| C2 | Trade queue holds 2^20 trades; the worker spins while it is full (the consumer must pop to make progress). | `engine/src/engine.hpp:92`, `engine/src/engine.cpp:242-244` |
| C3 | A worker rests at most 100,000 orders. An order that can trade still does; only a remainder that would have to rest is rejected (`order pool full`). | `WorkerThread::match_and_rest` |
| C4 | Valid prices are `[min_price, max_price)`, defaults 1 and 100,000,001. `route()` rejects anything else before queueing. | `MatchingEngine::route` |
| C5 | Qty 0: no match loop runs and the order is released without resting. | `engine/src/engine.cpp:168`, `engine/src/engine.cpp:195-199` |
| C6 | Ids below 2^24 index a vector, larger ones a hash map; an id must be unique among a worker's resting orders. | `OrderIndex` |
| C7 | The Python `submit` binding rejects qty 0 and price <= 0 but not price >= max_price. | `engine/src/bindings.cpp:68-76` |
| C8 | Self-trade, wash-trade and price-band checks exist only under `ALPHACORE_FAULT_INJECT`; they skip orders whose session/account id is 0. | `engine/src/engine.cpp:68-123`, `engine/src/engine.cpp:145-151` |

## What the test does with these rules

- Generates limit buys and sells only. Cancel, modify, replace and execute are compared by `cancel_differential_test.cpp` against `cancel_reference.hpp` (rules: `../CANCEL_MODIFY_SPEC.md`).
- Uses 4 symbols (0..3) on 4 workers. `std::hash<uint32_t>` is the identity on libc++ and libstdc++, so symbol i maps to worker i and per-worker books equal per-symbol books (T2, T3). The test checks this mapping before it runs.
- Prices stay in `[1, 1,000,000]` (C4); qty in 1..1000 (C5); ids are 1..ops (C6).
- The test pops trades while it routes, so the trade queue cannot fill (C2).
- The test fails the run as a harness limit, not an engine mismatch, if the reference ever holds more than 100,000 resting orders for one symbol (C3).
- Trades are assigned to a symbol through the generator's id -> symbol map (Trade has no symbol field, R8). Compared per symbol: ordered list of (buy id, sell id, price, qty). Books compared after `stop()`: per level price, total qty, and the ordered (id, price, qty) of each order.
- Not compared: trade timestamps (T6, wall-clock), and behaviour outside the ranges above (C3, C4, C7), which are recorded findings.
