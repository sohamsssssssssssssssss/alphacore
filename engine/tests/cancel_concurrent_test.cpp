// Concurrent invariants with cancels and modifies. Cross-thread order is undefined, so this checks
// conservation: for every order, total quantity = traded + cancelled + resting, nothing happens to an order
// after it is cancelled, each report's filled matches the trades seen before it, and no pool slot is lost.
// Usage: cancel_concurrent_test [--seeds N] [--ops M] [--producers P]   (default 3 x 400,000 x 4)
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <random>
#include <string>
#include <thread>
#include <vector>

#include "engine.hpp"

namespace {

constexpr std::uint32_t kSymbols = 4;
constexpr std::size_t kWorkers = 2;
constexpr std::uint64_t kPool = 100'000;

struct State {
    std::uint64_t total = 0, traded = 0, cancelled = 0, resting = 0;
    bool closed = false;
};

std::size_t run(std::uint64_t seed, std::size_t ops, std::size_t producers) {
    auto engine = std::make_unique<MatchingEngine>(kWorkers, 1, 1000, 1);
    engine->start();
    const std::size_t each = ops / producers;
    std::vector<State> orders(each * producers + 1);
    std::vector<std::uint32_t> symbol(orders.size(), 0);

    std::atomic<std::size_t> done{0};
    std::vector<std::thread> threads;
    for (std::size_t p = 0; p < producers; ++p)
        threads.emplace_back([&, p] {
            std::mt19937_64 rng(seed * 1000 + p);
            std::vector<std::uint64_t> mine;
            for (std::size_t i = 0; i < each; ++i) {
                const std::uint64_t kind = rng() % 10;
                if (kind < 5 || mine.empty()) {
                    const std::uint64_t id = p * each + i + 1;
                    const auto s = static_cast<std::uint32_t>(rng() % kSymbols);
                    const auto qty = static_cast<std::uint32_t>(rng() % 100 + 1);
                    orders[id].total = qty;  // published to the consumer through the engine's queues
                    symbol[id] = s;
                    engine->route(Order(id, 100 + static_cast<std::int64_t>(rng() % 7), qty,
                                        rng() % 2 ? Side::BID : Side::ASK, s));
                    mine.push_back(id);
                } else {
                    const std::uint64_t id = mine[mine.size() - 1 - rng() % std::min<std::size_t>(mine.size(), 20)];
                    if (kind < 7) {
                        engine->cancel(id, symbol[id]);
                    } else {
                        engine->modify(id, symbol[id], 100 + static_cast<std::int64_t>(rng() % 7),
                                       static_cast<std::uint32_t>(rng() % 120));
                    }
                }
            }
            done.fetch_add(1);
        });

    std::size_t bad = 0, reports = 0, trades = 0;
    auto fail = [&](const std::string& what) {
        if (++bad <= 20) std::printf("  FAIL: %s\n", what.c_str());
    };
    auto consume = [&](const Event& event) {
        if (const Trade* t = std::get_if<Trade>(&event)) {
            ++trades;
            for (const std::uint64_t id : {t->buy_order_id, t->sell_order_id}) {
                if (orders[id].closed) fail("trade after cancel: " + std::to_string(id));
                orders[id].traded += t->qty;
            }
            return;
        }
        const Report& r = std::get<Report>(event);
        ++reports;
        if (r.kind == ReportKind::CancelRejected || r.kind == ReportKind::ModifyRejected) return;
        State& s = orders[r.order_id];
        const std::string id = std::to_string(r.order_id);
        if (s.closed) fail("report after cancel: " + id);
        if (r.filled != s.traded) fail("filled " + std::to_string(r.filled) + " != trades seen for " + id);
        if (r.kind == ReportKind::Cancelled) {
            s.closed = true;
            s.cancelled = r.leaves;
            if (r.leaves == 0) fail("cancelled nothing: " + id);
            if (s.traded + s.cancelled != s.total) fail("cancel does not add up: " + id);
        } else {
            s.total = static_cast<std::uint64_t>(r.filled) + r.leaves;
        }
    };
    Event event;
    while (done.load() < producers)
        while (engine->pop_event(event)) consume(event);
    for (auto& t : threads) t.join();
    engine->stop();
    while (engine->pop_event(event)) consume(event);
    if (engine->rejects_dropped() != 0 || engine->reject_count(RejectReason::OrderPoolFull) != 0)
        fail("unexpected pool-full or dropped rejects");

    for (const BookSnapshot& book : engine->snapshot_all())
        for (const BookSideSnapshot* side : {&book.bids, &book.asks})
            for (const auto& level : side->levels)
                for (const auto& o : level.orders) {
                    State& s = orders[o.order_id];
                    s.resting += o.qty;
                    if (s.closed) fail("cancelled order rests: " + std::to_string(o.order_id));
                    if (o.filled != s.traded) fail("resting filled wrong: " + std::to_string(o.order_id));
                }
    std::vector<std::pair<std::uint64_t, std::uint32_t>> live;
    for (std::uint64_t id = 1; id < orders.size(); ++id) {
        const State& s = orders[id];
        if (s.total != s.traded + s.cancelled + s.resting)
            fail("order " + std::to_string(id) + ": total " + std::to_string(s.total) + " traded " +
                 std::to_string(s.traded) + " cancelled " + std::to_string(s.cancelled) + " resting " +
                 std::to_string(s.resting));
        if (s.resting) live.emplace_back(id, symbol[id]);
    }

    // No lost slots: cancel what is left, then every worker must hold a full pool of new orders again.
    engine->start();
    auto pump = [&] {
        while (engine->pop_event(event)) {
        }
    };
    for (const auto& [id, s] : live) {
        engine->cancel(id, s);
        pump();
    }
    std::uint64_t next = orders.size();
    for (std::uint32_t worker = 0; worker < kWorkers; ++worker)
        for (std::uint64_t i = 0; i < kPool; ++i) engine->route(Order(next++, 500, 1, Side::BID, worker));
    engine->stop();
    pump();
    if (engine->rejected_orders() != engine->reject_count(RejectReason::UnknownOrder))
        fail("slots lost: " + std::to_string(engine->reject_count(RejectReason::OrderPoolFull)) + " pool-full");

    std::printf("seed %llu: %zu trades, %zu reports, %zu resting before the refill: %s\n",
                static_cast<unsigned long long>(seed), trades, reports, live.size(), bad ? "VIOLATIONS" : "ok");
    if (trades == 0 || reports == 0) fail("nothing exercised");
    return bad;
}

}  // namespace

int main(int argc, char** argv) {
    std::uint64_t seeds = 3;
    std::size_t ops = 400'000, producers = 4;
    for (int i = 1; i + 1 < argc; i += 2) {
        if (!std::strcmp(argv[i], "--seeds")) seeds = std::strtoull(argv[i + 1], nullptr, 10);
        else if (!std::strcmp(argv[i], "--ops")) ops = std::strtoull(argv[i + 1], nullptr, 10);
        else if (!std::strcmp(argv[i], "--producers")) producers = std::strtoull(argv[i + 1], nullptr, 10);
    }
    std::size_t bad = 0;
    for (std::uint64_t seed = 1; seed <= seeds; ++seed) bad += run(seed, ops, producers);
    std::printf("%s\n", bad ? "FAIL" : "PASS");
    return bad ? 1 : 0;
}
