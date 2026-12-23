cmake_minimum_required(VERSION 3.18)
project(alphacore_cpp LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_STRIP "")

# ASan + UBSan build (separate build dir). -fno-sanitize-recover makes any UBSan report fatal.
option(ALPHACORE_SANITIZE "Build with AddressSanitizer and UndefinedBehaviorSanitizer" OFF)
if(ALPHACORE_SANITIZE)
    message(STATUS "Building with ASan + UBSan")
    set(ALPHACORE_SAN_FLAGS "-fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer -g -O1")
    set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} ${ALPHACORE_SAN_FLAGS}")
    set(CMAKE_EXE_LINKER_FLAGS "${CMAKE_EXE_LINKER_FLAGS} -fsanitize=address,undefined")
    set(CMAKE_SHARED_LINKER_FLAGS "${CMAKE_SHARED_LINKER_FLAGS} -fsanitize=address,undefined")
endif()

execute_process(
    COMMAND python3 -m pybind11 --cmakedir
    OUTPUT_VARIABLE PYBIND11_CMAKE_DIR
    OUTPUT_STRIP_TRAILING_WHITESPACE
    ERROR_QUIET
)
if(PYBIND11_CMAKE_DIR)
    list(APPEND CMAKE_PREFIX_PATH "${PYBIND11_CMAKE_DIR}")
endif()

find_package(pybind11 CONFIG QUIET)
if(NOT pybind11_FOUND)
    include(FetchContent)
    FetchContent_Declare(
        pybind11
        GIT_REPOSITORY https://github.com/pybind/pybind11.git
        GIT_TAG v3.0.1
    )
    FetchContent_MakeAvailable(pybind11)
endif()

pybind11_add_module(alphacore_cpp
    src/bindings.cpp
    src/engine.cpp
    src/flat_price_map.cpp
    src/gateway.cpp
    src/sequencer.cpp
    src/itch_parser.cpp
    src/replication.cpp
    src/heartbeat.cpp
)

target_compile_options(alphacore_cpp PRIVATE -O3 -march=native)

# Truncated / corrupt ITCH corpus; run under ASan+UBSan.
add_executable(itch_corpus_test tests/itch_corpus_test.cpp src/itch_parser.cpp src/engine.cpp src/flat_price_map.cpp)
target_compile_features(itch_corpus_test PRIVATE cxx_std_20)
target_include_directories(itch_corpus_test PRIVATE src/)
target_compile_definitions(itch_corpus_test PRIVATE ITCH_CORPUS_DIR="${CMAKE_CURRENT_SOURCE_DIR}/tests/itch_corpus")

add_executable(flat_price_map_bench benchmarks/flat_price_map_bench.cpp src/flat_price_map.cpp)
target_compile_options(flat_price_map_bench PRIVATE -O3 -march=native)
target_compile_features(flat_price_map_bench PRIVATE cxx_std_20)

add_executable(pool_bench benchmarks/pool_bench.cpp)
target_compile_options(pool_bench PRIVATE -O3 -march=native)
target_compile_features(pool_bench PRIVATE cxx_std_20)

add_executable(mpsc_bench benchmarks/mpsc_bench.cpp)
target_compile_options(mpsc_bench PRIVATE -O3 -march=native)
target_compile_features(mpsc_bench PRIVATE cxx_std_20)

add_executable(itch_bench benchmarks/itch_bench.cpp src/flat_price_map.cpp src/engine.cpp src/itch_parser.cpp src/replication.cpp src/heartbeat.cpp)
target_compile_options(itch_bench PRIVATE -O3 -march=native)
target_compile_features(itch_bench PRIVATE cxx_std_20)

# ── Full Add-path benchmark ──────────────────────────────────────────
add_executable(add_bench benchmarks/add_bench.cpp src/engine.cpp src/flat_price_map.cpp)
target_compile_options(add_bench PRIVATE -O3 -march=native)
target_compile_features(add_bench PRIVATE cxx_std_20)
target_include_directories(add_bench PRIVATE src/)

# ── Test executables ─────────────────────────────────────────────────
add_executable(engine_test tests/engine_test.cpp src/engine.cpp src/flat_price_map.cpp)
target_compile_options(engine_test PRIVATE -O3 -march=native)
target_compile_features(engine_test PRIVATE cxx_std_20)
target_include_directories(engine_test PRIVATE src/)

# Follow-up regressions (rejects, price range, blocked producer, journal).
add_executable(followup_test tests/followup_test.cpp src/engine.cpp src/flat_price_map.cpp src/replication.cpp src/heartbeat.cpp)
target_compile_features(followup_test PRIVATE cxx_std_20)
target_include_directories(followup_test PRIVATE src/)

# Cancel / modify (tests/cancel_*): spec cases, differential against a reference, concurrent invariants.
add_executable(cancel_test tests/cancel_test.cpp src/engine.cpp src/flat_price_map.cpp src/itch_parser.cpp src/replication.cpp src/heartbeat.cpp)
add_executable(cancel_differential_test tests/cancel_differential_test.cpp src/engine.cpp src/flat_price_map.cpp)
add_executable(cancel_concurrent_test tests/cancel_concurrent_test.cpp src/engine.cpp src/flat_price_map.cpp)
foreach(test cancel_test cancel_differential_test cancel_concurrent_test)
    target_compile_features(${test} PRIVATE cxx_std_20)
    target_include_directories(${test} PRIVATE src/)
endforeach()

# Order-book regression tests (tests/book_bugs_test.cpp); also run under ASan+UBSan and TSan in CI.
add_executable(book_bugs_test tests/book_bugs_test.cpp src/engine.cpp src/flat_price_map.cpp)
target_compile_features(book_bugs_test PRIVATE cxx_std_20)
target_include_directories(book_bugs_test PRIVATE src/)

add_executable(replication_test tests/replication_test.cpp src/replication.cpp src/heartbeat.cpp)
target_compile_options(replication_test PRIVATE -O3 -march=native)
target_compile_features(replication_test PRIVATE cxx_std_20)
target_include_directories(replication_test PRIVATE src/)

add_executable(fencing_test tests/fencing_test.cpp src/replication.cpp src/heartbeat.cpp)
target_compile_options(fencing_test PRIVATE -O3 -march=native)
target_compile_features(fencing_test PRIVATE cxx_std_20)
target_include_directories(fencing_test PRIVATE src/)

# Replication bug regressions (SIGPIPE, lease races, journal errors, epoch wrap).
add_executable(replication_bugs_test tests/replication_bugs_test.cpp src/replication.cpp src/heartbeat.cpp)
target_compile_options(replication_bugs_test PRIVATE -O3 -march=native)
target_compile_features(replication_bugs_test PRIVATE cxx_std_20)
target_include_directories(replication_bugs_test PRIVATE src/)
target_compile_definitions(replication_bugs_test PRIVATE ALPHACORE_TEST_HOOKS)

# Persisted epoch (engine/EPOCH_PERSISTENCE.md); also run under ASan+UBSan and TSan in CI.
add_executable(epoch_persist_test tests/epoch_persist_test.cpp src/replication.cpp src/heartbeat.cpp)
target_compile_features(epoch_persist_test PRIVATE cxx_std_20)
target_include_directories(epoch_persist_test PRIVATE src/)
target_compile_definitions(epoch_persist_test PRIVATE ALPHACORE_TEST_HOOKS)

# Former split-brain counterexample; must pass since epoch fencing (specs/REPLICATION_FINDING.md).
add_executable(split_brain_counterexample tests/split_brain_counterexample.cpp src/heartbeat.cpp)
target_compile_features(split_brain_counterexample PRIVATE cxx_std_20)
target_include_directories(split_brain_counterexample PRIVATE src/)

add_executable(gateway_test tests/gateway_test.cpp src/engine.cpp src/flat_price_map.cpp src/gateway.cpp src/sequencer.cpp src/replication.cpp src/heartbeat.cpp)
target_compile_options(gateway_test PRIVATE -O3 -march=native)
target_compile_features(gateway_test PRIVATE cxx_std_20)
target_include_directories(gateway_test PRIVATE src/)

add_executable(gateway_bugs_test tests/gateway_bugs_test.cpp src/engine.cpp src/flat_price_map.cpp src/gateway.cpp src/sequencer.cpp src/replication.cpp src/heartbeat.cpp)
target_compile_features(gateway_bugs_test PRIVATE cxx_std_20)
target_include_directories(gateway_bugs_test PRIVATE src/)

add_executable(fault_test tests/chaos/fault_test.cpp)
target_compile_options(fault_test PRIVATE -O3 -march=native -DALPHACORE_FAULT_INJECT)
target_compile_features(fault_test PRIVATE cxx_std_20)
target_include_directories(fault_test PRIVATE src/)

# ── Add-bench with fault injection (full mode) ───────────────────────
add_executable(add_bench_full benchmarks/add_bench.cpp src/engine.cpp src/flat_price_map.cpp)
target_compile_options(add_bench_full PRIVATE -O3 -march=native -DALPHACORE_FAULT_INJECT)
target_compile_features(add_bench_full PRIVATE cxx_std_20)
target_include_directories(add_bench_full PRIVATE src/)

add_executable(ha_chaos_test tests/chaos/ha_chaos_test.cpp src/replication.cpp src/heartbeat.cpp)
target_compile_options(ha_chaos_test PRIVATE -O3 -march=native)
target_compile_features(ha_chaos_test PRIVATE cxx_std_20)
target_include_directories(ha_chaos_test PRIVATE src/)

add_executable(deterministic_replay_test tests/chaos/deterministic_replay_test.cpp src/replication.cpp src/heartbeat.cpp src/engine.cpp src/flat_price_map.cpp)
target_compile_options(deterministic_replay_test PRIVATE -O3 -march=native)
target_compile_features(deterministic_replay_test PRIVATE cxx_std_20)
target_include_directories(deterministic_replay_test PRIVATE src/)

# Differential test vs a naive reference matcher (tests/DIFFERENTIAL_SPEC.md)
add_executable(differential_test tests/differential_test.cpp src/engine.cpp src/flat_price_map.cpp)
target_compile_features(differential_test PRIVATE cxx_std_20)
target_include_directories(differential_test PRIVATE src/)

# Concurrent invariant test (several producers); run under TSan and ASan+UBSan
add_executable(concurrent_invariant_test tests/concurrent_invariant_test.cpp src/engine.cpp src/flat_price_map.cpp)
target_compile_features(concurrent_invariant_test PRIVATE cxx_std_20)
target_include_directories(concurrent_invariant_test PRIVATE src/)

# ── TSan build (separate preset) ─────────────────────────────────────
# Usage: cmake -DCMAKE_BUILD_TYPE=TSan -DALPHACORE_TSAN=ON .. && make
if(ALPHACORE_TSAN)
    message(STATUS "Building with ThreadSanitizer")
    set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -fsanitize=thread -fno-omit-frame-pointer -g -O1 -DALPHACORE_FAULT_INJECT")
    set(CMAKE_EXE_LINKER_FLAGS "${CMAKE_EXE_LINKER_FLAGS} -fsanitize=thread")

    add_executable(mpsc_tsan_test tests/chaos/mpsc_tsan_test.cpp src/engine.cpp src/flat_price_map.cpp)
    target_compile_options(mpsc_tsan_test PRIVATE -g -O1 -fsanitize=thread)
    target_compile_features(mpsc_tsan_test PRIVATE cxx_std_20)
    target_include_directories(mpsc_tsan_test PRIVATE src/)
    target_link_options(mpsc_tsan_test PRIVATE -fsanitize=thread)

    add_executable(fencing_tsan_test tests/fencing_test.cpp src/replication.cpp src/heartbeat.cpp)
    target_compile_options(fencing_tsan_test PRIVATE -g -O1 -fsanitize=thread)
    target_compile_features(fencing_tsan_test PRIVATE cxx_std_20)
    target_include_directories(fencing_tsan_test PRIVATE src/)
    target_link_options(fencing_tsan_test PRIVATE -fsanitize=thread)
endif()

enable_testing()
add_test(NAME split_brain_counterexample COMMAND split_brain_counterexample)
add_test(NAME fencing_test COMMAND fencing_test)

# ── NASDAQ ITCH 5.0 (engine/ITCH50.md) ───────────────────────────────
add_executable(itch50_test tests/itch50_test.cpp)
add_executable(itch50_fuzz_test tests/itch50_fuzz_test.cpp)
add_executable(itch50_check src/itch50/itch50_check.cpp)
foreach(target itch50_test itch50_fuzz_test itch50_check)
    target_compile_features(${target} PRIVATE cxx_std_20)
    target_include_directories(${target} PRIVATE src/)
endforeach()
target_compile_options(itch50_check PRIVATE -O3)

# Crash recovery (engine/CRASH_RECOVERY.md): journal, snapshots, SIGKILL tests; also run under ASan+UBSan and TSan.
add_executable(crash_recovery_test tests/crash_recovery_test.cpp src/sequencer.cpp src/engine.cpp src/flat_price_map.cpp src/replication.cpp src/heartbeat.cpp)
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    target_sources(crash_recovery_test PRIVATE src/gateway.cpp)
endif()
target_compile_features(crash_recovery_test PRIVATE cxx_std_20)
target_include_directories(crash_recovery_test PRIVATE src/ tests/)
target_compile_definitions(crash_recovery_test PRIVATE ALPHACORE_TEST_HOOKS)
