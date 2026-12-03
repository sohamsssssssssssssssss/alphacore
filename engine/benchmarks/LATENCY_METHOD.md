# Latency method: `latency_bench`

Written before the first recorded run. Results go to `RESULTS.md` as a new dated section.

**What is timed.**
- *Engine:* `t0 = steady_clock::now()` is read just before `MatchingEngine::route(order)`. The harness then spins on `pop_trade()`, and the sample is the time from `t0` until the order's **first** trade is popped. Then it keeps popping until all of that order's trades are out, and only after that submits the next order. So this is closed-loop, one order in flight: it measures a queue hop to the worker, matching, and a queue hop back to the consumer thread. It does not measure throughput.
- *Baseline (`std::map` reference, `engine/tests/reference_matcher.hpp`):* `t0` just before `ReferenceMatcher::submit`, and the sample is taken when it returns with at least one trade. Same thread, no queues.
- Only orders that trade give a sample. The count of trades per order comes from running the reference over the stream first; the differential test (PR "engine: differential test vs reference matcher") found the two match on this generator. Orders that only rest give no sample: the engine has no acknowledgement to wait on. They are still submitted, so the next sampled order can include worker time spent on resting orders still queued ahead of it.

**Clock.** `std::chrono::steady_clock`. On macOS this is `mach_absolute_time`, which ticks at 24 MHz on Apple Silicon (about 41.7 ns per tick). Values below roughly 100 ns are therefore coarse. Reading the clock twice costs a few tens of ns, and that cost is in every sample.

**Threads.** One worker per symbol (4 symbols, 4 workers). The workers spin with `yield()` and run at `QOS_CLASS_USER_INTERACTIVE` (`engine/src/engine.cpp:22-26`). **Not pinned:** macOS exposes no hard core-affinity API. The harness thread is not pinned either.

**Order mix.** `difftest::generate_orders(seed, n)` from `engine/tests/order_gen.hpp`, the Task 2 generator:
- limit buys and sells over 4 symbols;
- prices within ±8 ticks of each symbol's mid, plus 0.1% of orders each at price 1 and at price 1,000,000;
- qty 1..1000.

**Warm-up and samples.** Per seed: 1,100,000 orders. The first 100,000 are warm-up: they are submitted, but their samples are discarded. Seeds 1, 2, 3. The engine and the baseline get the same stream, each starting from an empty book.

**Outliers.** All samples are kept, with no trimming and no outlier removal. Reported: count, p50, p90, p99, p99.9 (nearest rank on the sorted samples), and max, in ns.

**Build and record.** Release build (`-O3`, CMake `Release`). The section records machine (`sysctl machdep.cpu.brand_string`), OS, compiler (`c++ --version`) and git commit. Nothing else heavy runs on the machine during the run.

**Limits.** One machine, one run set. The two structures differ: cross-thread queues versus a direct call. Neither number is a measure of how much faster one is than the other, and no speed-up is claimed.
