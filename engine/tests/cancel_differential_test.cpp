// Differential test with cancel / modify / replace / execute: MatchingEngine against CancelReference.
// Usage: cancel_differential_test [--seeds N] [--first S] [--ops M]   (default 1000 seeds of 2000 commands)
// Compares, per symbol, the exact sequence of trades and reports, the New rejects, and the final book.
// Fails if any rule of the spec was never exercised.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <random>
#include <string>
#include <vector>

#include "cancel_reference.hpp"

using namespace difftest;

namespace {

constexpr std::uint32_t kSymbols = 6;
constexpr std::size_t kWorkers = 2;  // several books on each worker
// next_id + this names an order no run adds: a run would need 2^62 commands to reach it.
constexpr std::uint64_t kNeverSeen = 1ull << 62;

// A seeded command stream. An id is only ever used for one symbol, so reports map back to it.
std::vector<Order> commands(std::uint64_t seed, std::size_t n) {
    std::mt19937_64 rng(seed);
    auto pick = [&](std::uint64_t lo, std::uint64_t hi) { return lo + rng() % (hi - lo + 1); };
    std::vector<Order> out;
    std::vector<std::vector<Order>> adds(kSymbols);
    std::uint64_t next_id = 1;
    out.reserve(n);
    for (std::size_t i = 0; i < n; ++i) {
        const auto s = static_cast<std::uint32_t>(pick(0, kSymbols - 1));
        const auto price = static_cast<std::int64_t>(pick(95, 105));
        const auto kind = pick(0, 99);
        Order c(0, price, static_cast<std::uint32_t>(pick(1, 50)), pick(0, 1) ? Side::BID : Side::ASK, s);
        if (kind < 45 || adds[s].empty()) {
            // Now and then an id that has been used before: reuse, or a duplicate if it still rests.
            const bool reuse = !adds[s].empty() && pick(0, 19) == 0;
            c.order_id = reuse ? adds[s][pick(0, adds[s].size() - 1)].order_id : next_id++;
            c.source = static_cast<std::uint32_t>(pick(0, 2));
            adds[s].push_back(c);
        } else {
            // Mostly recent orders, so that many requests find one resting.
            const std::size_t back = std::min<std::size_t>(adds[s].size(), pick(0, 9) == 0 ? adds[s].size() : 12);
            const Order& target = adds[s][adds[s].size() - 1 - pick(0, back - 1)];
            c.order_id = pick(0, 49) == 0 ? next_id + kNeverSeen : target.order_id;  // sometimes never seen
            c.source = pick(0, 9) == 0 ? static_cast<std::uint32_t>(pick(0, 2)) : target.source;  // sometimes wrong
            if (kind < 65) {
                c.command = CommandType::Cancel;
            } else if (kind < 90) {
                c.command = CommandType::Modify;
                if (pick(0, 1)) c.price = target.price;  // same price: decreases and increases
                c.qty = static_cast<std::uint32_t>(pick(0, 60));
            } else if (kind < 95) {
                c.command = CommandType::Replace;
                if (pick(0, 1)) c.price = target.price;
                c.qty = static_cast<std::uint32_t>(pick(0, 60));
            } else {
                c.command = CommandType::Execute;
                c.qty = static_cast<std::uint32_t>(pick(1, 30));
            }
        }
        out.push_back(c);
    }
    return out;
}

template <class Levels>
std::string compare_side(const BookSideSnapshot& eng, const Levels& ref, const std::string& where) {
    if (eng.levels.size() != ref.size())
        return where + ": engine " + std::to_string(eng.levels.size()) + " levels, reference " +
               std::to_string(ref.size());
    auto it = ref.begin();
    for (const LevelSnapshot& level : eng.levels) {
        std::uint64_t total = 0;
        for (const auto& o : it->second) total += o.open;
        const std::string at = where + " px " + std::to_string(it->first);
        if (level.price != it->first || level.total_qty != total || level.orders.size() != it->second.size())
            return at + ": level differs (engine total " + std::to_string(level.total_qty) + ", reference " +
                   std::to_string(total) + ")";
        for (std::size_t k = 0; k < level.orders.size(); ++k) {
            const auto& e = level.orders[k];
            const auto& r = it->second[k];
            if (e.order_id != r.id || e.qty != r.open || e.filled != r.filled)
                return at + " pos " + std::to_string(k) + ": engine id " + std::to_string(e.order_id) + " open " +
                       std::to_string(e.qty) + " filled " + std::to_string(e.filled) + ", reference id " +
                       std::to_string(r.id) + " open " + std::to_string(r.open) + " filled " +
                       std::to_string(r.filled);
        }
        ++it;
    }
    return {};
}

std::string compare_lines(const std::vector<std::string>& eng, const std::vector<std::string>& ref,
                          const std::string& where) {
    for (std::size_t k = 0; k < std::max(eng.size(), ref.size()); ++k)
        if (k >= eng.size() || k >= ref.size() || eng[k] != ref[k])
            return where + " #" + std::to_string(k) + ": engine '" + (k < eng.size() ? eng[k] : "none") +
                   "', reference '" + (k < ref.size() ? ref[k] : "none") + "'";
    return {};
}

std::string run(const std::vector<Order>& ops, std::map<std::string, std::size_t>& seen) {
    CancelReference ref(kSymbols);
    std::vector<std::vector<std::string>> ref_events(kSymbols), ref_rejects(kSymbols), events(kSymbols),
        rejects(kSymbols);
    std::map<std::uint64_t, std::uint32_t> symbol_of;
    for (const Order& c : ops) {
        symbol_of.emplace(c.order_id, c.symbol_id);
        ref.apply(c, ref_events[c.symbol_id], ref_rejects[c.symbol_id]);
    }
    for (const auto& [what, count] : ref.seen) seen[what] += count;

    auto engine = std::make_unique<MatchingEngine>(kWorkers, 1, 1000, 1);
    engine->start();
    for (const Order& c : ops)
        if (!engine->route(c)) return "route() refused a command";
    engine->stop();
    Event event;
    while (engine->pop_event(event)) {
        if (const Trade* t = std::get_if<Trade>(&event)) {
            events[symbol_of[t->buy_order_id]].push_back(
                trade_line(t->buy_order_id, t->sell_order_id, t->price, t->qty));
        } else {
            const Report& r = std::get<Report>(event);
            events[r.symbol_id].push_back(report_line(r));
        }
    }
    Reject reject{};
    while (engine->pop_reject(reject))
        rejects[reject.symbol_id].push_back(std::to_string(reject.order_id) + " " + to_string(reject.reason));

    std::vector<BookSnapshot> books = engine->snapshot_all();
    for (std::uint32_t s = 0; s < kSymbols; ++s) {
        const std::string sym = "symbol " + std::to_string(s);
        std::string diff = compare_lines(events[s], ref_events[s], sym + " event");
        if (diff.empty()) diff = compare_lines(rejects[s], ref_rejects[s], sym + " reject");
        const BookSnapshot* book = nullptr;
        for (const auto& b : books)
            if (b.symbol_id == s) book = &b;
        const BookSnapshot empty{};
        if (book == nullptr) book = &empty;
        if (diff.empty()) diff = compare_side(book->bids, ref.book(s).bids, sym + " bids");
        if (diff.empty()) diff = compare_side(book->asks, ref.book(s).asks, sym + " asks");
        if (!diff.empty()) return diff;
    }
    return {};
}

}  // namespace

int main(int argc, char** argv) {
    std::uint64_t seeds = 1000, first = 1;
    std::size_t ops = 2000;
    for (int i = 1; i + 1 < argc; i += 2) {
        if (!std::strcmp(argv[i], "--seeds")) seeds = std::strtoull(argv[i + 1], nullptr, 10);
        else if (!std::strcmp(argv[i], "--first")) first = std::strtoull(argv[i + 1], nullptr, 10);
        else if (!std::strcmp(argv[i], "--ops")) ops = std::strtoull(argv[i + 1], nullptr, 10);
    }
    std::map<std::string, std::size_t> seen;
    std::size_t mismatched = 0;
    for (std::uint64_t seed = first; seed < first + seeds; ++seed) {
        const std::string diff = run(commands(seed, ops), seen);
        if (diff.empty()) continue;
        std::printf("seed %llu: MISMATCH: %s\n", static_cast<unsigned long long>(seed), diff.c_str());
        if (++mismatched == 3) break;
    }
    for (const char* rule : {"cancel", "cancel after partial fill", "request for a closed id",
                             "request for an unknown id", "wrong owner", "reused id",
                             "modify to filled quantity or less", "decrease keeps priority",
                             "increase loses priority", "price change", "modify crosses", "execute"}) {
        std::printf("  %-36s %zu\n", rule, seen[rule]);
        if (seen[rule] == 0 && mismatched == 0) {
            std::printf("never exercised: %s\n", rule);
            ++mismatched;
        }
    }
    std::printf("%s: %llu seeds x %zu commands\n", mismatched ? "FAIL" : "PASS",
                static_cast<unsigned long long>(seeds), ops);
    return mismatched ? 1 : 0;
}
