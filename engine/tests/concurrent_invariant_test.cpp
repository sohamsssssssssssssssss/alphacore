// Concurrent invariant test: several producer threads call MatchingEngine::route at once.
// Cross-thread arrival order is not defined, so this checks invariants, not exact sequences.
// Usage: concurrent_invariant_test [--seed S] [--ops N] [--producers P]
//   default: 1,000,000 ops x seeds 1..3, 4 producers. Order i goes to producer i % P.
// Build under TSan (ALPHACORE_TSAN=ON) and ASan+UBSan (ALPHACORE_SANITIZE=ON).
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>
#include <thread>
#include <vector>

#include "engine.hpp"
#include "order_gen.hpp"

using namespace difftest;

namespace {

struct Failures {
    std::size_t count = 0;
    void add(const std::string& msg) {
        if (count++ < 20) std::printf("  FAIL: %s\n", msg.c_str());
    }
};

// Returns the number of invariant violations.
std::size_t run(std::uint64_t seed, std::size_t n, std::size_t producers) {
    const auto t0 = std::chrono::steady_clock::now();
    const std::vector<Order> ops = generate_orders(seed, n);
    auto engine = std::make_unique<MatchingEngine>(kSymbols);
    engine->start();

    std::atomic<std::size_t> done{0};
    std::vector<std::thread> threads;
    for (std::size_t p = 0; p < producers; ++p)
        threads.emplace_back([&, p] {
            for (std::size_t i = p; i < n; i += producers) engine->route(ops[i]);
            done.fetch_add(1, std::memory_order_release);
        });
    std::vector<Trade> trades;  // single consumer: this thread
    trades.reserve(n);
    Trade t{};
    while (done.load(std::memory_order_acquire) < producers)
        while (engine->pop_trade(t)) trades.push_back(t);
    for (auto& th : threads) th.join();
    engine->stop();
    while (engine->pop_trade(t)) trades.push_back(t);
    const std::vector<BookSnapshot> books = engine->snapshot_all();

    Failures f;
    auto order = [&](std::uint64_t id) -> const Order* { return (id >= 1 && id <= n) ? &ops[id - 1] : nullptr; };
    std::vector<std::uint64_t> filled(n + 1, 0);
    std::vector<std::uint64_t> buy_fill(kSymbols, 0), sell_fill(kSymbols, 0);
    for (const Trade& tr : trades) {
        const Order* b = order(tr.buy_order_id);
        const Order* s = order(tr.sell_order_id);
        if (!b || !s) { f.add("trade with unknown order id"); continue; }
        if (b->side != Side::BID || s->side != Side::ASK) f.add("trade sides wrong: buy " + std::to_string(b->order_id));
        if (b->symbol_id != s->symbol_id) f.add("trade across symbols: " + std::to_string(b->order_id) + "/" + std::to_string(s->order_id));
        if (tr.qty == 0) f.add("zero-qty trade");
        // No trade at a price worse than either order's limit.
        if (tr.price > b->price || tr.price < s->price)
            f.add("trade px " + std::to_string(tr.price) + " outside limits buy " + std::to_string(b->price) +
                  " sell " + std::to_string(s->price));
        filled[b->order_id] += tr.qty;
        filled[s->order_id] += tr.qty;
        buy_fill[b->symbol_id] += tr.qty;
        sell_fill[s->symbol_id] += tr.qty;
    }
    for (std::uint32_t s = 0; s < kSymbols; ++s)
        if (buy_fill[s] != sell_fill[s]) f.add("symbol " + std::to_string(s) + ": buy fills != sell fills");
    for (std::size_t id = 1; id <= n; ++id)
        if (filled[id] > ops[id - 1].qty) f.add("order " + std::to_string(id) + " filled beyond its qty");

    std::vector<std::uint64_t> resting(n + 1, 0);
    std::vector<std::uint8_t> seen(n + 1, 0);
    for (std::uint32_t s = 0; s < kSymbols; ++s) {
        const BookSnapshot& bk = books[s];
        auto side_check = [&](const BookSideSnapshot& side, Side want) {
            for (const LevelSnapshot& lv : side.levels) {
                std::uint64_t total = 0;
                std::vector<std::uint64_t> last_by_producer(producers, 0);
                for (const OrderSnapshot& o : lv.orders) {
                    const Order* src = order(o.order_id);
                    if (!src) { f.add("unknown resting id"); continue; }
                    if (seen[o.order_id]++) f.add("order " + std::to_string(o.order_id) + " rests twice");
                    if (src->symbol_id != s || src->side != want || src->price != lv.price || o.price != lv.price)
                        f.add("order " + std::to_string(o.order_id) + " rests in the wrong place");
                    resting[o.order_id] += o.qty;
                    total += o.qty;
                    // Time priority within each producer's own stream: its ids must queue in submit order.
                    const std::size_t p = (o.order_id - 1) % producers;
                    if (o.order_id < last_by_producer[p])
                        f.add("level " + std::to_string(lv.price) + ": producer " + std::to_string(p) +
                              " order " + std::to_string(o.order_id) + " queued behind its later order " +
                              std::to_string(last_by_producer[p]));
                    last_by_producer[p] = o.order_id;
                }
                if (total != lv.total_qty) f.add("level total_qty mismatch at px " + std::to_string(lv.price));
            }
        };
        side_check(bk.bids, Side::BID);
        side_check(bk.asks, Side::ASK);
        // No crossed book at the end.
        if (!bk.bids.levels.empty() && !bk.asks.levels.empty() &&
            bk.bids.levels.front().price >= bk.asks.levels.front().price)
            f.add("symbol " + std::to_string(s) + " crossed: bid " + std::to_string(bk.bids.levels.front().price) +
                  " ask " + std::to_string(bk.asks.levels.front().price));
    }
    // Every order accounted for: filled + resting = submitted.
    for (std::size_t id = 1; id <= n; ++id)
        if (filled[id] + resting[id] != ops[id - 1].qty)
            f.add("order " + std::to_string(id) + ": filled " + std::to_string(filled[id]) + " + resting " +
                  std::to_string(resting[id]) + " != qty " + std::to_string(ops[id - 1].qty));

    const double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    std::printf("seed %llu ops %zu producers %zu: %zu trades, %s (%.1f s)\n", static_cast<unsigned long long>(seed), n,
                producers, trades.size(), f.count == 0 ? "all invariants hold" : "VIOLATIONS", secs);
    if (f.count) std::printf("  %zu violation(s)\n", f.count);
    return f.count;
}

}  // namespace

int main(int argc, char** argv) {
    long long seed = -1;
    std::size_t ops = 1'000'000, producers = 4;
    for (int i = 1; i + 1 < argc; i += 2) {
        if (!std::strcmp(argv[i], "--seed")) seed = std::atoll(argv[i + 1]);
        else if (!std::strcmp(argv[i], "--ops")) ops = std::strtoull(argv[i + 1], nullptr, 10);
        else if (!std::strcmp(argv[i], "--producers")) producers = std::strtoull(argv[i + 1], nullptr, 10);
    }
    for (std::uint32_t s = 0; s < kSymbols; ++s)
        if (std::hash<std::uint32_t>{}(s) % kSymbols != s) { std::printf("symbol->worker map not 1:1\n"); return 3; }
    std::vector<std::uint64_t> seeds;
    if (seed >= 0) seeds.push_back(static_cast<std::uint64_t>(seed));
    else seeds = {1, 2, 3};
    std::size_t bad = 0;
    for (auto s : seeds) bad += run(s, ops, producers);
    std::printf("%s\n", bad == 0 ? "PASS" : "FAIL");
    return bad == 0 ? 0 : 1;
}
