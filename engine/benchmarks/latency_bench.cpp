// Closed-loop latency: submit -> first trade popped. Method: benchmarks/LATENCY_METHOD.md.
// Usage: latency_bench [--seed S] [--ops N] [--warmup W]
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <vector>

#include "engine.hpp"
#include "order_gen.hpp"
#include "reference_matcher.hpp"

using Clock = std::chrono::steady_clock;
using namespace difftest;

namespace {

void report(const char* name, std::vector<std::int64_t>& v) {
    std::sort(v.begin(), v.end());
    auto pct = [&](double p) {  // nearest rank
        std::size_t k = static_cast<std::size_t>(p / 100.0 * static_cast<double>(v.size()) + 0.999999);
        return v[std::clamp<std::size_t>(k, 1, v.size()) - 1];
    };
    std::printf("| %s | %zu | %lld | %lld | %lld | %lld | %lld |\n", name, v.size(), static_cast<long long>(pct(50)),
                static_cast<long long>(pct(90)), static_cast<long long>(pct(99)), static_cast<long long>(pct(99.9)),
                static_cast<long long>(v.back()));
}

}  // namespace

int main(int argc, char** argv) {
    std::uint64_t seed = 1;
    std::size_t ops = 1'100'000, warmup = 100'000;
    for (int i = 1; i + 1 < argc; i += 2) {
        if (!std::strcmp(argv[i], "--seed")) seed = std::strtoull(argv[i + 1], nullptr, 10);
        else if (!std::strcmp(argv[i], "--ops")) ops = std::strtoull(argv[i + 1], nullptr, 10);
        else if (!std::strcmp(argv[i], "--warmup")) warmup = std::strtoull(argv[i + 1], nullptr, 10);
    }
    const std::vector<Order> orders = generate_orders(seed, ops);

    // Baseline: reference matcher, same thread. Also yields the trade count per order.
    std::vector<std::uint32_t> expected(ops, 0);
    std::vector<std::int64_t> ref_ns;
    {
        ReferenceMatcher ref(kSymbols);
        std::vector<Trade> buf;
        buf.reserve(4096);
        for (std::size_t i = 0; i < ops; ++i) {
            buf.clear();
            const auto t0 = Clock::now();
            ref.submit(orders[i], buf);
            const auto t1 = Clock::now();
            expected[i] = static_cast<std::uint32_t>(buf.size());
            if (i >= warmup && !buf.empty())
                ref_ns.push_back(std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count());
        }
    }

    // Engine: route, spin until the first trade is popped (sample), then drain the rest.
    std::vector<std::int64_t> eng_ns;
    std::size_t mismatched = 0;
    {
        auto engine = std::make_unique<MatchingEngine>(kSymbols);
        engine->start();
        Trade t{};
        for (std::size_t i = 0; i < ops; ++i) {
            const auto t0 = Clock::now();
            engine->route(orders[i]);
            for (std::uint32_t k = 0; k < expected[i]; ++k) {
                while (!engine->pop_trade(t)) {}
                if (k == 0 && i >= warmup)
                    eng_ns.push_back(std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - t0).count());
                if (t.buy_order_id != orders[i].order_id && t.sell_order_id != orders[i].order_id) ++mismatched;
            }
        }
        engine->stop();
        while (engine->pop_trade(t)) ++mismatched;  // any extra trade means the reference count was wrong
    }

    std::printf("seed %llu, %zu orders, first %zu warm-up; trades not attributed to the timed order: %zu\n",
                static_cast<unsigned long long>(seed), ops, warmup, mismatched);
    std::printf("| Structure | samples | p50 ns | p90 ns | p99 ns | p99.9 ns | max ns |\n|---|---:|---:|---:|---:|---:|---:|\n");
    report("MatchingEngine (route -> first trade popped)", eng_ns);
    report("std::map reference (submit -> return with trade)", ref_ns);
    return mismatched == 0 ? 0 : 1;
}
