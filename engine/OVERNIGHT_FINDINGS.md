# Overnight findings: ITCH fuzz harness (branch engine/itch-fuzz)

Status: **stopped** under the overnight stop rule. A sanitizer error was found, so this task stopped there. The parser and replayer are unchanged.

## F1. Heap buffer overflow in `ItchReplayer::replay_file_count`

**Observed:** AddressSanitizer reported `heap-buffer-overflow`, a WRITE inside `std::istream::read`, called from `engine/src/itch_parser.cpp:139`. The buffer is the `std::vector` allocated at `engine/src/itch_parser.cpp:136`. Sanitizer build: `-DALPHACORE_SANITIZE=ON`, Apple clang 21.0.0, Apple M5, macOS 27.2.1.

| Command | Exit | Inputs run before the crash | Saved input |
|---|---|---|---|
| `engine/build_asan/itch_fuzz --seed 1 --seconds 60 --crash-dir <dir>` | 134 | 5 (crash on input index 4; replay chunk 48) | `engine/tests/fuzz_crashes/crash-1-4.bin` (446 bytes) |
| `... --seed 2 ...` | 134 | 2 (input index 1; chunk 59) | `engine/tests/fuzz_crashes/crash-2-1.bin` (117 bytes) |
| `... --seed 3 ...` | 134 | 3 (input index 2; chunk 159) | `engine/tests/fuzz_crashes/crash-3-2.bin` (663 bytes) |

Rerunning the same seed reproduces the crash at the same input, because the fuzzer is deterministic per seed.

**Why (from reading the code):**
- The read buffer holds `chunk_size + kTradeSize` bytes (`itch_parser.cpp:136`).
- Each loop iteration reads `chunk_size` bytes at offset `carry` (`itch_parser.cpp:139-140`).
- `carry` is whatever `parse()` did not consume (`itch_parser.cpp:147-148`).
- `parse()` stops at the first unknown type byte and returns that offset (`itch_parser.cpp:50`). After a bad byte, `carry` can therefore be up to a whole chunk, far more than `kTradeSize` (37).
- The next read then writes up to `carry + chunk_size > chunk_size + 37` bytes, past the end of the buffer.
- Any file longer than one chunk with an unknown type byte early enough triggers this. Such a file can come from corrupt data, or from a message type the parser does not know.
- With the default 1 MiB chunk, the same overflow needs a file over 1 MiB whose first chunk leaves more than 37 bytes unparsed. This was not run; it follows from the same lines.

**Not fixed** (the parser is out of scope tonight).

## F2. What was not done because of the stop

- No 30-minute fuzz run. `ItchParser::parse()` itself, run on an exact-size heap copy of each input before the replayer step, raised no report on the 10 inputs it saw across the three runs above. That is far too few inputs to say anything about `parse()`.
- No CI fuzz step was added. A 60-second CI run would fail on the first replayer input until F1 is fixed or the harness is split. That choice is left for review.

## F3. The 5 ITCH bridge tests that skip on SIGABRT (`backend/tests/cpp/test_itch_bridge.py`)

Unchanged. Command: `pytest -rs --noconftest backend/tests/cpp/test_itch_bridge.py`, run with the pybind module built for python3.11 (pybind11 3.0.1) on `PYTHONPATH`. Result: 2 passed, 6 skipped. Five tests skip with "bridge abort during ... (SIGABRT)" via `_assert_rc_or_skip` (`test_itch_bridge.py:57-59`), and one skips for an unrelated reason (`:150`).

**Cause (observed):** each test writes an Add message with a price scaled by 10,000 (`test_itch_bridge.py:66, 95, 124`, and the literals at the 2**48-ref and 100k-batch tests), giving 28,500,000 / 28,600,000 / 12,345,678 / 10,000,000 / 10,000,000. All are above the engine's highest valid price of 1,000,000, because `MatchingEngine` defaults to `max_price = 1,000,001`, exclusive (`engine/src/engine.hpp:72`). When the resting order is inserted, `FlatPriceMap::price_to_index` throws `std::out_of_range("price out of range")` (`engine/src/flat_price_map.cpp:83-84`, from `insert` at `:100`). The throw happens on the worker thread (`engine/src/engine.cpp:196` / `:231`), nothing catches it, and the process terminates. The child's stderr, reproduced with the same messages: `libc++abi: terminating due to uncaught exception of type std::out_of_range: price out of range`, exit -6.

A control message with price 500 replayed with exit 0.

Neither the bridge (`engine/src/bindings.cpp:68-76`) nor the replayer (`engine/src/itch_parser.cpp:99-104`) checks the upper price bound before routing.
