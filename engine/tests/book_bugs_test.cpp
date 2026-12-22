// Regression tests for order-book bugs. Each case runs in a forked child with a watchdog, so a crash or
// hang fails only that case. Usage: book_bugs_test [case]. Exit 0 = every case passed.
#include <sys/wait.h>
#include <unistd.h>

#include <atomic>
#include <chrono>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <thread>
#include <type_traits>
#include <vector>

#include "engine.hpp"

namespace {

#define CHECK(cond)                                                              \
    do {                                                                         \
        if (!(cond)) {                                                           \
            std::printf("  CHECK failed at line %d: %s\n", __LINE__, #cond);     \
            return false;                                                        \
        }                                                                        \
    } while (0)

// route() returned void before rejects existed; this lets the test build against both.
template <class Engine>
bool route_accepted(Engine& engine, const Order& order) {
    if constexpr (std::is_same_v<decltype(engine.route(order)), bool>) {
        return engine.route(order);
    } else {
        engine.route(order);
        return true;
    }
}

std::unique_ptr<MatchingEngine> make_engine(std::int64_t tick = 1, std::int64_t max_price = 1001) {
    auto engine = std::make_unique<MatchingEngine>(1, 1, max_price, tick);  // ~50 MB: heap
    engine->start();
    return engine;
}

std::vector<Trade> stop_and_drain(MatchingEngine& engine) {
    engine.stop();
    std::vector<Trade> trades;
    Trade t{};
    while (engine.pop_trade(t)) trades.push_back(t);
    return trades;
}

// --- bug 1: price outside the book's range ---
bool rejects_price(std::int64_t bad_price, std::int64_t tick) {
    auto engine = make_engine(tick);
    const bool accepted = route_accepted(*engine, Order(1, bad_price, 10, Side::BID, 7));
    CHECK(route_accepted(*engine, Order(2, 101, 10, Side::BID, 7)));
    CHECK(route_accepted(*engine, Order(3, 101, 10, Side::ASK, 7)));
    const auto trades = stop_and_drain(*engine);
    CHECK(!accepted);
    CHECK(trades.size() == 1 && trades[0].buy_order_id == 2);
    return true;
}
bool price_at_max() { return rejects_price(1001, 1); }
bool price_above_max() { return rejects_price(5000, 1); }
bool price_below_min() { return rejects_price(0, 1); }
bool price_off_tick() { return rejects_price(102, 5); }

// --- bug 2: duplicate live order id ---
bool duplicate_live_id() {
    auto engine = make_engine();
    route_accepted(*engine, Order(1, 100, 5, Side::ASK, 7));
    route_accepted(*engine, Order(1, 100, 7, Side::ASK, 7));  // duplicate while id 1 is live
    route_accepted(*engine, Order(2, 100, 5, Side::BID, 7));  // fills the first id 1 completely
    const auto trades = stop_and_drain(*engine);
    CHECK(trades.size() == 1 && trades[0].sell_order_id == 1 && trades[0].qty == 5);
    CHECK(engine->rejected_orders() == 1);
    for (const BookSnapshot& book : engine->snapshot_all()) {
        for (const LevelSnapshot& level : book.asks.levels) {
            for (const OrderSnapshot& o : level.orders)
                std::printf("  resting ask: id %llu qty %u, level total %llu\n",
                            static_cast<unsigned long long>(o.order_id), o.qty,
                            static_cast<unsigned long long>(level.total_qty));
        }
        CHECK(book.asks.levels.empty() && book.bids.levels.empty());
    }
    return true;
}
bool map_duplicate_id() {
    FlatPriceMap map(1, 1001, 1, false);
    Order first(1, 100, 5, Side::ASK), second(1, 100, 7, Side::ASK);
    map.insert(100, &first);
    map.insert(100, &second);
    CHECK(map.best_ask()->total_qty == 5);
    CHECK(map.remove(100, 1));
    CHECK(map.best_ask() == nullptr);
    return true;
}
bool filled_id_can_be_reused() {
    auto engine = make_engine();
    route_accepted(*engine, Order(1, 100, 5, Side::ASK, 7));
    route_accepted(*engine, Order(2, 100, 5, Side::BID, 7));
    route_accepted(*engine, Order(1, 100, 5, Side::ASK, 7));
    route_accepted(*engine, Order(2, 100, 5, Side::BID, 7));
    CHECK(stop_and_drain(*engine).size() == 2);
    return true;
}

// --- bug 3: books are per symbol, not per worker ---
bool symbols_do_not_cross() {
    auto engine = make_engine();  // one worker: both symbols share it
    route_accepted(*engine, Order(1, 100, 10, Side::BID, 7));
    route_accepted(*engine, Order(2, 100, 10, Side::ASK, 8));  // another symbol: must not match id 1
    route_accepted(*engine, Order(3, 100, 4, Side::ASK, 7));   // same symbol: matches id 1
    const auto trades = stop_and_drain(*engine);
    for (const Trade& t : trades)
        std::printf("  trade buy %llu sell %llu qty %u\n", static_cast<unsigned long long>(t.buy_order_id),
                    static_cast<unsigned long long>(t.sell_order_id), t.qty);
    CHECK(trades.size() == 1 && trades[0].sell_order_id == 3);
    const auto books = engine->snapshot_all();
    CHECK(books.size() == 2);
    CHECK(books[0].symbol_id == 7 && books[0].bids.levels.size() == 1 && books[0].asks.levels.empty());
    CHECK(books[1].symbol_id == 8 && books[1].asks.levels.size() == 1 && books[1].bids.levels.empty());
    return true;
}
// --- review 3: the symbol cap must not lock out new symbols ---
// Gateway symbol ids are hashes, so a worker can see many of them. Small range: cheap under sanitizers.
template <class Engine = MatchingEngine>
std::unique_ptr<Engine> make_capped_engine(std::size_t cap) {
    std::unique_ptr<Engine> engine;
    if constexpr (std::is_constructible_v<Engine, std::size_t, std::int64_t, std::int64_t, std::int64_t,
                                          std::int64_t, std::size_t>) {
        engine = std::make_unique<Engine>(1, 1, 10'001, 1, 0, cap);
    } else {
        engine = std::make_unique<Engine>(1, 1, 10'001, 1);
    }
    engine->start();
    return engine;
}
bool default_cap_covers_many_symbols() {
    auto engine = std::make_unique<MatchingEngine>(1, 1, 10'001, 1);
    engine->start();
    std::uint64_t id = 0;
    for (std::uint32_t s = 0; s < 1100; ++s) route_accepted(*engine, Order(++id, 100, 1, Side::BID, s));
    route_accepted(*engine, Order(++id, 100, 1, Side::BID, 5000));
    route_accepted(*engine, Order(++id, 100, 1, Side::ASK, 5000));
    CHECK(stop_and_drain(*engine).size() == 1);
    CHECK(engine->rejected_orders() == 0);
    return true;
}
bool empty_books_are_evicted_at_the_cap() {
    auto engine = make_capped_engine(1024);
    std::uint64_t id = 0;
    for (std::uint32_t s = 0; s < 1200; ++s) {  // every book ends empty
        route_accepted(*engine, Order(++id, 5'000, 1, Side::BID, s * 2654435761u));
        route_accepted(*engine, Order(++id, 5'000, 1, Side::ASK, s * 2654435761u));
    }
    CHECK(stop_and_drain(*engine).size() == 1200);
    CHECK(engine->rejected_orders() == 0);
    CHECK(engine->snapshot_all().size() <= 1024);
    return true;
}
// Known limit: books holding orders are never evicted, so they can fill the cap.
bool resting_books_are_never_evicted() {
    auto engine = make_capped_engine(1024);
    std::uint64_t id = 0;
    for (std::uint32_t s = 0; s < 1024; ++s) route_accepted(*engine, Order(++id, 100, 1, Side::BID, s));
    route_accepted(*engine, Order(++id, 100, 1, Side::BID, 5000));  // rejected if the cap is 1024
    route_accepted(*engine, Order(++id, 100, 1, Side::ASK, 0));     // existing symbols still trade
    CHECK(stop_and_drain(*engine).size() == 1);
    CHECK(engine->rejected_orders() == 1);
    CHECK(engine->snapshot_all().size() == 1024);
    return true;
}

// --- review 4: the constructor rejects a bad price range, as it did when books were built up front ---
bool constructor_rejects(std::int64_t min_price, std::int64_t max_price, std::int64_t tick) {
    try {
        auto engine = std::make_unique<MatchingEngine>(1, min_price, max_price, tick);
    } catch (const std::exception& e) {
        std::printf("  threw: %s\n", e.what());
        return true;
    }
    std::printf("  accepted min %lld max %lld tick %lld\n", static_cast<long long>(min_price),
                static_cast<long long>(max_price), static_cast<long long>(tick));
    return false;
}
bool range_not_divisible_by_tick() { return constructor_rejects(1, 1000, 2); }
bool zero_tick() { return constructor_rejects(1, 1000, 0); }
bool negative_tick() { return constructor_rejects(1, 1000, -1); }
bool max_not_above_min() { return constructor_rejects(1000, 1, 1) && constructor_rejects(5, 5, 1); }
bool range_too_large() { return constructor_rejects(0, std::int64_t{1} << 50, 1); }

// --- bug 4: snapshot_all while the worker changes the books (run under TSan) ---
bool snapshot_while_matching() {
    auto engine = make_engine();
    std::thread producer([&] {
        for (std::uint64_t id = 1; id <= 20'000; ++id)
            engine->route(Order(id, 100 + static_cast<std::int64_t>(id % 5), 1 + id % 3,
                                (id % 2) ? Side::BID : Side::ASK, static_cast<std::uint32_t>(id % 64)));
    });
    bool consistent = true;
    for (int i = 0; i < 200; ++i) {
        for (const BookSnapshot& book : engine->snapshot_all())
            for (const BookSideSnapshot* side : {&book.bids, &book.asks})
                for (const LevelSnapshot& level : side->levels) {
                    std::uint64_t total = 0;
                    for (const OrderSnapshot& o : level.orders) total += o.qty;
                    consistent = consistent && total == level.total_qty;
                }
    }
    producer.join();
    engine->stop();
    CHECK(consistent);
    return true;
}

// The consumer thread itself takes a snapshot while the worker is blocked on a full trade queue.
bool snapshot_with_full_trade_queue() {
    auto engine = make_engine();
    constexpr std::uint64_t kTrades = (1u << 20) + 100;
    engine->route(Order(1, 100, 2'000'000, Side::ASK, 7));
    for (std::uint64_t id = 2; id <= kTrades + 1; ++id) engine->route(Order(id, 100, 1, Side::BID, 7));
    std::this_thread::sleep_for(std::chrono::seconds(2));
    CHECK(engine->snapshot_all().size() == 1);
    Trade t{};
    for (std::uint64_t n = 0; n < kTrades;) n += engine->pop_trade(t) ? 1 : 0;
    engine->stop();
    return true;
}

// --- bug 5: stop() with a full trade queue and no consumer must return, losing no trade ---
bool stop_with_full_trade_queue() {
    auto engine = make_engine();
    constexpr std::uint64_t kTrades = (1u << 20) + 100;
    engine->route(Order(1, 100, 2'000'000, Side::ASK, 7));
    for (std::uint64_t id = 2; id <= kTrades + 1; ++id) engine->route(Order(id, 100, 1, Side::BID, 7));
    engine->stop();
    std::uint64_t expected = 2;
    Trade t{};
    while (engine->pop_trade(t)) {
        CHECK(t.buy_order_id == expected);  // none lost, none reordered
        ++expected;
    }
    CHECK(expected == kTrades + 2);
    return true;
}

// --- review 5: trades spilled by stop() stay ahead of trades made after a restart ---
bool restart_keeps_trade_order() {
    auto engine = make_engine();
    constexpr std::uint64_t kTrades = (1u << 20) + 100;
    engine->route(Order(1, 100, 2'000'000, Side::ASK, 7));
    for (std::uint64_t id = 2; id <= kTrades + 1; ++id) engine->route(Order(id, 100, 1, Side::BID, 7));
    engine->stop();  // 100 trades spill
    std::uint64_t expected = 2;
    Trade t{};
    for (int i = 0; i < 10; ++i) {  // make some room in the queue
        CHECK(engine->pop_trade(t) && t.buy_order_id == expected);
        ++expected;
    }
    engine->start();
    engine->route(Order(kTrades + 2, 100, 1, Side::BID, 7));
    std::this_thread::sleep_for(std::chrono::seconds(1));
    engine->stop();
    while (engine->pop_trade(t)) {
        if (t.buy_order_id != expected)
            std::printf("  got buy %llu, expected %llu\n", static_cast<unsigned long long>(t.buy_order_id),
                        static_cast<unsigned long long>(expected));
        CHECK(t.buy_order_id == expected);
        ++expected;
    }
    CHECK(expected == kTrades + 3);
    return true;
}

// --- bug 6: level total above 32 bits ---
bool snapshot_total_above_32_bits() {
    auto engine = make_engine();
    engine->route(Order(1, 100, 3'000'000'000u, Side::BID, 7));
    engine->route(Order(2, 100, 3'000'000'000u, Side::BID, 7));
    engine->route(Order(3, 200, 3'000'000'000u, Side::ASK, 7));
    engine->route(Order(4, 200, 3'000'000'000u, Side::ASK, 7));
    engine->stop();
    const auto books = engine->snapshot_all();
    for (const BookSideSnapshot* side : {&books.at(0).bids, &books.at(0).asks}) {
        const auto total = static_cast<std::uint64_t>(side->levels.at(0).total_qty);
        std::printf("  level total %llu, expected 6000000000\n", static_cast<unsigned long long>(total));
        CHECK(total == 6'000'000'000ull);
    }
    return true;
}

// --- bug 7: ids >= 2^63 must not hang index growth; large ids must keep working ---
bool map_huge_order_id() {
    FlatPriceMap map(1, 1001, 1, false);
    for (const std::uint64_t id : {std::uint64_t{1} << 63, std::uint64_t{1} << 48, ~std::uint64_t{0}}) {
        Order order(id, 100, 5, Side::BID), copy(id, 100, 5, Side::BID);
        map.insert(100, &order);
        map.insert(100, &copy);  // duplicate of a large id
        CHECK(map.best_bid() != nullptr && map.best_bid()->total_qty == 5);
        CHECK(map.remove(100, id));
        CHECK(map.best_bid() == nullptr);
    }
    return true;
}
bool engine_huge_order_id() {
    auto engine = make_engine();
    CHECK(engine->replay(Order(~0ull, 100, 5, Side::BID, 7)));  // route() keeps ids from 2^63 for the engine
    route_accepted(*engine, Order(1ull << 48, 100, 5, Side::ASK, 7));
    const auto trades = stop_and_drain(*engine);
    CHECK(trades.size() == 1 && trades[0].buy_order_id == ~0ull && trades[0].sell_order_id == 1ull << 48);
    return true;
}

// --- review 1: stop() must process everything queued, even while snapshot_all() runs ---
bool stop_keeps_queued_orders_during_snapshots() {
    constexpr std::uint64_t kPairs = 30'000;
    for (int run = 0; run < 10; ++run) {
        auto engine = make_engine();
        std::atomic<bool> done{false}, snapping{false};
        std::thread snapshotter([&] {
            while (!done) {
                engine->snapshot_all();
                snapping = true;
            }
        });
        while (!snapping) std::this_thread::yield();
        for (std::uint64_t id = 1; id <= 2 * kPairs; id += 2) {
            engine->route(Order(id, 100, 1, Side::ASK, 7));
            engine->route(Order(id + 1, 100, 1, Side::BID, 7));
        }
        engine->stop();
        done = true;
        snapshotter.join();
        std::uint64_t trades = 0;
        for (Trade t{}; engine->pop_trade(t);) ++trades;
        if (trades != kPairs)
            std::printf("  run %d: %llu of %llu trades\n", run, static_cast<unsigned long long>(trades),
                        static_cast<unsigned long long>(kPairs));
        CHECK(trades == kPairs);
    }
    return true;
}

// --- review 2: continuous snapshot_all() callers must not stop matching or stop() ---
bool snapshot_callers_do_not_starve_matching() {
    auto engine = make_engine();
    std::uint64_t id = 0;
    for (int i = 0; i < 5'000; ++i) engine->route(Order(++id, 1 + i % 40, 1, Side::BID, static_cast<std::uint32_t>(i % 64)));
    std::atomic<bool> done{false};
    std::vector<std::thread> snapshotters;
    for (int i = 0; i < 4; ++i)
        snapshotters.emplace_back([&] {
            while (!done) engine->snapshot_all();
        });
    std::this_thread::sleep_for(std::chrono::milliseconds(200));
    for (int i = 0; i < 1'000; ++i) {
        engine->route(Order(++id, 500, 1, Side::ASK, 999));
        engine->route(Order(++id, 500, 1, Side::BID, 999));
    }
    int trades = 0;
    Trade t{};
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(20);
    while (trades < 1'000 && std::chrono::steady_clock::now() < deadline) trades += engine->pop_trade(t) ? 1 : 0;
    std::printf("  %d of 1000 trades while 4 threads snapshot\n", trades);
    CHECK(trades == 1'000);
    engine->stop();  // while the snapshotters are still running
    done = true;
    for (auto& th : snapshotters) th.join();
    return true;
}

struct Case {
    const char* name;
    bool (*fn)();
    unsigned timeout_s;
};

const Case kCases[] = {
    {"price_at_max", price_at_max, 20},
    {"price_above_max", price_above_max, 20},
    {"price_below_min", price_below_min, 20},
    {"price_off_tick", price_off_tick, 20},
    {"duplicate_live_id", duplicate_live_id, 20},
    {"map_duplicate_id", map_duplicate_id, 20},
    {"filled_id_can_be_reused", filled_id_can_be_reused, 20},
    {"symbols_do_not_cross", symbols_do_not_cross, 20},
    {"default_cap_covers_many_symbols", default_cap_covers_many_symbols, 120},
    {"empty_books_are_evicted_at_the_cap", empty_books_are_evicted_at_the_cap, 120},
    {"resting_books_are_never_evicted", resting_books_are_never_evicted, 120},
    {"snapshot_while_matching", snapshot_while_matching, 120},
    {"snapshot_with_full_trade_queue", snapshot_with_full_trade_queue, 120},
    {"stop_with_full_trade_queue", stop_with_full_trade_queue, 60},
    {"restart_keeps_trade_order", restart_keeps_trade_order, 60},
    {"snapshot_total_above_32_bits", snapshot_total_above_32_bits, 20},
    {"stop_keeps_queued_orders_during_snapshots", stop_keeps_queued_orders_during_snapshots, 120},
    {"snapshot_callers_do_not_starve_matching", snapshot_callers_do_not_starve_matching, 60},
    {"range_not_divisible_by_tick", range_not_divisible_by_tick, 20},
    {"zero_tick", zero_tick, 20},
    {"negative_tick", negative_tick, 20},
    {"max_not_above_min", max_not_above_min, 20},
    {"range_too_large", range_too_large, 20},
    {"map_huge_order_id", map_huge_order_id, 10},
    {"engine_huge_order_id", engine_huge_order_id, 10},
};

}  // namespace

int main(int argc, char** argv) {
    int failures = 0;
    for (const Case& c : kCases) {
        if (argc > 1 && std::strcmp(argv[1], c.name) != 0) continue;
        std::fflush(stdout);
        const pid_t pid = fork();  // the parent never creates threads
        if (pid == 0) {
            alarm(c.timeout_s);
            const bool ok = c.fn();
            std::fflush(stdout);
            std::exit(ok ? 0 : 1);
        }
        int status = 0;
        if (pid < 0 || waitpid(pid, &status, 0) != pid) return 2;
        if (WIFEXITED(status) && WEXITSTATUS(status) == 0) {
            std::printf("%s: PASS\n", c.name);
            continue;
        }
        ++failures;
        if (WIFSIGNALED(status))
            std::printf("%s: FAIL (%s)\n", c.name,
                        WTERMSIG(status) == SIGALRM ? "hung: watchdog SIGALRM" : strsignal(WTERMSIG(status)));
        else
            std::printf("%s: FAIL (exit %d)\n", c.name, WEXITSTATUS(status));
    }
    return failures == 0 ? 0 : 1;
}
