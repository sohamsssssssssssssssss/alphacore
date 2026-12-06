// Differential test: MatchingEngine vs ReferenceMatcher on the same seeded limit-order stream.
// Usage: differential_test [--full] [--seed S] [--ops N]
//   default (fast): 10,000 ops x seeds 1..5; --full: 1,000,000 ops x seeds 1..3.
// Rules and limits: DIFFERENTIAL_SPEC.md. Exit 0 = all runs match.
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "engine.hpp"
#include "order_gen.hpp"
#include "reference_matcher.hpp"

using namespace difftest;

namespace {

constexpr std::size_t kPoolPerWorker = 100'000;  // Pool<Order, 100000>, engine.hpp:59

struct RunResult {
    std::vector<std::vector<Trade>> trades;  // per symbol
    std::vector<BookSnapshot> books;         // engine only
};

std::uint32_t symbol_of(const std::vector<Order>& ops, std::uint64_t id) { return ops[id - 1].symbol_id; }

RunResult run_engine(const std::vector<Order>& ops, std::size_t n) {
    RunResult r;
    r.trades.resize(kSymbols);
    auto engine = std::make_unique<MatchingEngine>(kSymbols);  // ~50 MB trade queue: heap, not stack
    engine->start();
    Trade t{};
    auto drain = [&] {
        while (engine->pop_trade(t)) r.trades[symbol_of(ops, t.buy_order_id)].push_back(t);
    };
    for (std::size_t i = 0; i < n; ++i) {
        engine->route(ops[i]);
        if ((i & 255) == 0) drain();  // keep the 2^20 trade queue from filling (spec C2)
    }
    engine->stop();
    drain();
    r.books = engine->snapshot_all();
    return r;
}

// Returns an empty string when the reference stays inside the engine's pool limit.
std::string run_reference(const std::vector<Order>& ops, std::size_t n, ReferenceMatcher& ref,
                          std::vector<std::vector<Trade>>& trades) {
    trades.assign(kSymbols, {});
    std::vector<Trade> buf;
    for (std::size_t i = 0; i < n; ++i) {
        buf.clear();
        ref.submit(ops[i], buf);
        for (const Trade& t : buf) trades[ops[i].symbol_id].push_back(t);
        // The engine needs a pool slot for the incoming order too (engine.cpp:153).
        if (ref.book(ops[i].symbol_id).resting >= kPoolPerWorker)
            return "harness limit: symbol " + std::to_string(ops[i].symbol_id) + " exceeded " +
                   std::to_string(kPoolPerWorker) + " resting orders at op " + std::to_string(i);
    }
    return {};
}

template <class RefSide>
std::string compare_side(const char* name, std::uint32_t s, const BookSideSnapshot& eng, const RefSide& ref) {
    if (eng.levels.size() != ref.size())
        return "symbol " + std::to_string(s) + " " + name + ": engine has " + std::to_string(eng.levels.size()) +
               " levels, reference " + std::to_string(ref.size());
    auto it = ref.begin();
    for (std::size_t l = 0; l < eng.levels.size(); ++l, ++it) {
        const LevelSnapshot& el = eng.levels[l];
        std::uint64_t ref_total = 0;
        for (const auto& o : it->second) ref_total += o.qty;
        if (el.price != it->first || el.orders.size() != it->second.size() || el.total_qty != ref_total)
            return "symbol " + std::to_string(s) + " " + name + " level " + std::to_string(l) + ": engine px " +
                   std::to_string(el.price) + " n " + std::to_string(el.orders.size()) + " total " +
                   std::to_string(el.total_qty) + "; reference px " + std::to_string(it->first) + " n " +
                   std::to_string(it->second.size()) + " total " + std::to_string(ref_total);
        for (std::size_t k = 0; k < el.orders.size(); ++k) {
            const auto& eo = el.orders[k];
            const auto& ro = it->second[k];
            if (eo.order_id != ro.id || eo.price != ro.price || eo.qty != ro.qty)
                return "symbol " + std::to_string(s) + " " + name + " px " + std::to_string(el.price) + " pos " +
                       std::to_string(k) + ": engine (id " + std::to_string(eo.order_id) + ", qty " +
                       std::to_string(eo.qty) + "), reference (id " + std::to_string(ro.id) + ", qty " +
                       std::to_string(ro.qty) + ")";
        }
    }
    return {};
}

// One full comparison of the first n ops. Returns "" on match, else a description of the first difference.
std::string check_prefix(const std::vector<Order>& ops, std::size_t n, bool* harness_limit = nullptr,
                         std::size_t* trades_out = nullptr, std::size_t* resting_out = nullptr) {
    ReferenceMatcher ref(kSymbols);
    std::vector<std::vector<Trade>> ref_trades;
    std::string limit = run_reference(ops, n, ref, ref_trades);
    if (!limit.empty()) {
        if (harness_limit) *harness_limit = true;
        return limit;
    }
    RunResult eng = run_engine(ops, n);
    if (trades_out) for (const auto& v : ref_trades) *trades_out += v.size();
    if (resting_out) for (std::uint32_t s = 0; s < kSymbols; ++s) *resting_out += ref.book(s).resting;
    for (std::uint32_t s = 0; s < kSymbols; ++s) {
        const auto& a = eng.trades[s];
        const auto& b = ref_trades[s];
        for (std::size_t k = 0; k < std::max(a.size(), b.size()); ++k) {
            auto fmt = [](const std::vector<Trade>& v, std::size_t k) {
                if (k >= v.size()) return std::string("none");
                const Trade& t = v[k];
                return "(buy " + std::to_string(t.buy_order_id) + ", sell " + std::to_string(t.sell_order_id) +
                       ", px " + std::to_string(t.price) + ", qty " + std::to_string(t.qty) + ")";
            };
            if (k >= a.size() || k >= b.size() || a[k].buy_order_id != b[k].buy_order_id ||
                a[k].sell_order_id != b[k].sell_order_id || a[k].price != b[k].price || a[k].qty != b[k].qty)
                return "symbol " + std::to_string(s) + " trade " + std::to_string(k) + ": engine " + fmt(a, k) +
                       ", reference " + fmt(b, k);
        }
        if (eng.books[s].symbol_id != s) return "snapshot_all() entry " + std::to_string(s) + " has wrong index";
        std::string d = compare_side("bids", s, eng.books[s].bids, ref.book(s).bids);
        if (d.empty()) d = compare_side("asks", s, eng.books[s].asks, ref.book(s).asks);
        if (!d.empty()) return d;
    }
    return {};
}

std::string describe(const Order& o) {
    return "id " + std::to_string(o.order_id) + " symbol " + std::to_string(o.symbol_id) + " " +
           (o.side == Side::BID ? "BUY" : "SELL") + " px " + std::to_string(o.price) + " qty " + std::to_string(o.qty);
}

// Returns 0 on match, 1 on mismatch, 2 on harness limit.
int run_seed(std::uint64_t seed, std::size_t n) {
    const auto t0 = std::chrono::steady_clock::now();
    const std::vector<Order> ops = generate_orders(seed, n);
    bool limit = false;
    std::size_t trades = 0, resting = 0;
    const std::string diff = check_prefix(ops, n, &limit, &trades, &resting);
    const double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    if (diff.empty()) {
        std::printf("seed %llu ops %zu: MATCH, %zu trades, %zu orders resting at end (%.2f s)\n",
                    static_cast<unsigned long long>(seed), n, trades, resting, secs);
        return 0;
    }
    if (limit) {
        std::printf("seed %llu ops %zu: HARNESS LIMIT: %s\n", static_cast<unsigned long long>(seed), n, diff.c_str());
        return 2;
    }
    std::printf("seed %llu ops %zu: MISMATCH: %s\n", static_cast<unsigned long long>(seed), n, diff.c_str());
    // Shrink: smallest prefix length that still mismatches (binary search; prefix n is known to fail).
    std::size_t lo = 0, hi = n;
    while (hi - lo > 1) {
        const std::size_t mid = lo + (hi - lo) / 2;
        if (check_prefix(ops, mid).empty()) lo = mid; else hi = mid;
    }
    std::printf("  minimal failing prefix: %zu ops; first divergent op index %zu: %s\n", hi, hi - 1,
                describe(ops[hi - 1]).c_str());
    std::printf("  difference at that prefix: %s\n", check_prefix(ops, hi).c_str());
    std::printf("  ops in prefix for that symbol:\n");
    for (std::size_t i = 0; i < hi; ++i)
        if (ops[i].symbol_id == ops[hi - 1].symbol_id) std::printf("    [%zu] %s\n", i, describe(ops[i]).c_str());
    return 1;
}

}  // namespace

int main(int argc, char** argv) {
    bool full = false;
    long long seed = -1;
    std::size_t ops = 0;
    for (int i = 1; i < argc; ++i) {
        if (!std::strcmp(argv[i], "--full")) full = true;
        else if (!std::strcmp(argv[i], "--seed") && i + 1 < argc) seed = std::atoll(argv[++i]);
        else if (!std::strcmp(argv[i], "--ops") && i + 1 < argc) ops = static_cast<std::size_t>(std::atoll(argv[++i]));
        else { std::fprintf(stderr, "usage: %s [--full] [--seed S] [--ops N]\n", argv[0]); return 64; }
    }
    // Spec T2/T3: the comparison is per symbol only if symbol i lands on worker i.
    for (std::uint32_t s = 0; s < kSymbols; ++s)
        if (std::hash<std::uint32_t>{}(s) % kSymbols != s) {
            std::printf("symbol %u does not route to worker %u; per-symbol comparison invalid\n", s, s);
            return 3;
        }
    if (ops == 0) ops = full ? 1'000'000 : 10'000;
    std::vector<std::uint64_t> seeds;
    if (seed >= 0) seeds.push_back(static_cast<std::uint64_t>(seed));
    else for (std::uint64_t s = 1; s <= (full ? 3u : 5u); ++s) seeds.push_back(s);
    int worst = 0;
    for (std::uint64_t s : seeds) worst = std::max(worst, run_seed(s, ops));
    std::printf("%s: %zu seed(s) x %zu ops\n", worst == 0 ? "PASS" : "FAIL", seeds.size(), ops);
    return worst;
}
