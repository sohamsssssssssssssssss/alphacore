# Recorded local benchmark runs

## 2026-11-12T21:19:27.654403+00:00

Machine: macOS-27.2-arm64-arm-64bit / Apple M5.
Compiler: Apple clang version 21.0.0 (clang-2100.4.1.1). Build: Release; flat map uses CMake flags; legacy uses `-O3 -DNDEBUG -std=c++20`.

| Benchmark | ns/op |
|---|---:|
| FlatPriceMap insert (1M) | 7.54 |
| Legacy OrderBook add_order (1M) | 55.4124 |

Different operations/workloads; these are not a like-for-like speedup measurement.

## 2026-12-03T20:06:23Z: latency percentiles (latency_bench)

Machine: macOS 27.2.1 arm64 / Apple M5, 10 cores, 16 GB. Compiler: Apple clang version 21.0.0 (clang-2100.4.1.1). Build: Release (`-O3 -DNDEBUG`), target `latency_bench`, source at commit `b14e810` (branch engine/latency). Method: [LATENCY_METHOD.md](LATENCY_METHOD.md). Closed loop, one order in flight. 4 symbols on 4 workers, not pinned. `steady_clock` ticks every ~41.7 ns on this machine. 1,100,000 orders per seed; the first 100,000 are warm-up and not recorded; only orders that trade give a sample; all samples kept. Command: `engine/build_rel/latency_bench --seed S` for S = 1, 2, 3, each exit 0, ~0.6 s wall each.

| Seed | Structure | samples | p50 ns | p90 ns | p99 ns | p99.9 ns | max ns |
|---|---|---:|---:|---:|---:|---:|---:|
| 1 | MatchingEngine (route -> first trade popped) | 440,510 | 750 | 1,375 | 1,958 | 8,791 | 1,754,666 |
| 1 | std::map reference (submit -> return with trade) | 440,510 | 41 | 83 | 125 | 333 | 15,791 |
| 2 | MatchingEngine (route -> first trade popped) | 439,705 | 708 | 1,334 | 4,875 | 12,666 | 3,297,500 |
| 2 | std::map reference (submit -> return with trade) | 439,705 | 41 | 83 | 125 | 209 | 16,167 |
| 3 | MatchingEngine (route -> first trade popped) | 440,263 | 708 | 1,334 | 2,750 | 11,458 | 4,140,416 |
| 3 | std::map reference (submit -> return with trade) | 440,263 | 41 | 83 | 125 | 250 | 15,542 |

One machine, one run set. The structures differ: the engine path crosses two lock-free queues and a worker thread, while the reference is a direct same-thread call. These numbers are not a speed-up measurement in either direction, and none is claimed.
