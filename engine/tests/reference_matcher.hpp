#pragma once
// Naive reference matcher for the differential test: written for clarity, not speed.
// Shares only Order / Trade / Side with engine/src. Rules: DIFFERENTIAL_SPEC.md.
#include <algorithm>
#include <cstdint>
#include <deque>
#include <functional>
#include <map>
#include <vector>

#include "engine.hpp"

namespace difftest {

struct RefOrder {
    std::uint64_t id;
    std::int64_t price;
    std::uint32_t qty;
};

struct RefBook {
    std::map<std::int64_t, std::deque<RefOrder>, std::greater<>> bids;  // best (highest) first
    std::map<std::int64_t, std::deque<RefOrder>> asks;                  // best (lowest) first
    std::size_t resting = 0;
};

class ReferenceMatcher {
public:
    explicit ReferenceMatcher(std::size_t symbols) : books_(symbols) {}

    // Appends the trades this order causes to `out`.
    void submit(const Order& o, std::vector<Trade>& out) {
        RefBook& b = books_.at(o.symbol_id);
        std::uint32_t left = o.qty;
        if (o.side == Side::BID) {
            fill(b, b.asks, left, [&](std::int64_t px) { return px <= o.price; },
                 [&](const RefOrder& rest, std::uint32_t q) { out.push_back({o.order_id, rest.id, rest.price, q, 0}); });
            if (left > 0) { b.bids[o.price].push_back({o.order_id, o.price, left}); ++b.resting; }
        } else {
            fill(b, b.bids, left, [&](std::int64_t px) { return px >= o.price; },
                 [&](const RefOrder& rest, std::uint32_t q) { out.push_back({rest.id, o.order_id, rest.price, q, 0}); });
            if (left > 0) { b.asks[o.price].push_back({o.order_id, o.price, left}); ++b.resting; }
        }
    }

    const RefBook& book(std::uint32_t symbol) const { return books_.at(symbol); }

private:
    template <class Side_, class Crosses, class Print>
    static void fill(RefBook& b, Side_& opposite, std::uint32_t& left, Crosses crosses, Print print) {
        while (left > 0 && !opposite.empty() && crosses(opposite.begin()->first)) {
            auto& queue = opposite.begin()->second;
            RefOrder& head = queue.front();
            const std::uint32_t q = std::min(left, head.qty);
            print(head, q);  // trade at the resting price
            left -= q;
            head.qty -= q;
            if (head.qty == 0) {
                queue.pop_front();
                --b.resting;
                if (queue.empty()) opposite.erase(opposite.begin());
            }
        }
    }

    std::vector<RefBook> books_;
};

}  // namespace difftest
