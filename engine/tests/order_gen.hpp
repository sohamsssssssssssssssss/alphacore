#pragma once
// Seeded limit-order stream shared by the differential test and the latency benchmark.
#include <algorithm>
#include <cstdint>
#include <random>
#include <vector>

#include "flat_price_map.hpp"

namespace difftest {

constexpr std::uint32_t kSymbols = 4;
constexpr std::int64_t kMinPrice = 1;          // MatchingEngine default min_price
constexpr std::int64_t kMaxValidPrice = 1'000'000;  // default max_price is exclusive (1,000,001)
// Mids chosen so two symbols sit at the price-range edges.
constexpr std::int64_t kMids[kSymbols] = {6, 500, 50'000, 999'995};

// Ids are 1..n in stream order, so a larger id always arrived later.
inline std::vector<Order> generate_orders(std::uint64_t seed, std::size_t n) {
    std::mt19937_64 rng(seed);
    std::uniform_int_distribution<std::uint32_t> sym(0, kSymbols - 1);
    std::uniform_int_distribution<int> coin(0, 1);
    std::uniform_int_distribution<int> offset(-8, 8);  // narrow band: books cross often, levels queue up
    std::uniform_int_distribution<std::uint32_t> qty(1, 1000);
    std::uniform_int_distribution<int> pct(0, 999);
    std::vector<Order> out;
    out.reserve(n);
    for (std::size_t i = 0; i < n; ++i) {
        const std::uint32_t s = sym(rng);
        const Side side = coin(rng) ? Side::BID : Side::ASK;
        std::int64_t px = kMids[s] + offset(rng);
        const int r = pct(rng);
        if (r == 0) px = kMinPrice;            // edge: lowest valid price
        else if (r == 1) px = kMaxValidPrice;  // edge: highest valid price
        px = std::clamp(px, kMinPrice, kMaxValidPrice);
        const std::uint32_t q = (r == 2) ? 1000 : qty(rng);
        out.emplace_back(static_cast<std::uint64_t>(i + 1), px, q, side, s);
    }
    return out;
}

}  // namespace difftest
