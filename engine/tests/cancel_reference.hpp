#pragma once
// Naive reference for new / cancel / modify / replace / execute, written from CANCEL_MODIFY_SPEC.md and not
// from the engine: one deque per price, linear searches. Shares only the public types in engine/src.
#include <algorithm>
#include <cstdint>
#include <deque>
#include <functional>
#include <map>
#include <string>
#include <vector>

#include "engine.hpp"

namespace difftest {

struct Resting {
    std::uint64_t id;
    std::int64_t price;
    std::uint32_t open;
    std::uint32_t filled;
    std::uint32_t owner;
};

struct Book {
    std::map<std::int64_t, std::deque<Resting>, std::greater<>> bids;
    std::map<std::int64_t, std::deque<Resting>> asks;
};

// One line per thing the engine says about a symbol, in order.
inline std::string trade_line(std::uint64_t buy, std::uint64_t sell, std::int64_t px, std::uint32_t qty) {
    return "trade " + std::to_string(buy) + "/" + std::to_string(sell) + " " + std::to_string(qty) + "@" +
           std::to_string(px);
}
inline std::string report_line(const Report& r) {
    static const char* kKinds[] = {"cancelled", "replaced", "cancel-rejected", "modify-rejected"};
    std::string s = std::string(kKinds[static_cast<int>(r.kind)]) + " " + std::to_string(r.order_id);
    if (r.kind == ReportKind::CancelRejected || r.kind == ReportKind::ModifyRejected)
        return s + " " + to_string(r.reason);
    return s + " px " + std::to_string(r.price) + " filled " + std::to_string(r.filled) + " leaves " +
           std::to_string(r.leaves);
}

class CancelReference {
public:
    explicit CancelReference(std::size_t symbols) : books_(symbols) {}

    // Appends what this command causes: event lines to `out`, New rejects to `rejects`.
    void apply(const Order& c, std::vector<std::string>& out, std::vector<std::string>& rejects) {
        Book& b = books_.at(c.symbol_id);
        if (c.command == CommandType::New) {
            if (resting_ids_.count(c.order_id)) {
                rejects.push_back(std::to_string(c.order_id) + " " + to_string(RejectReason::DuplicateOrderId));
                return;
            }
            if (closed_ids_.count(c.order_id)) ++seen["reused id"];
            arrive(b, c.side, Resting{c.order_id, c.price, c.qty, 0, c.source}, out);
            return;
        }
        const bool is_cancel = c.command == CommandType::Cancel;
        Found f = find(b, c.order_id);
        if (f.order == nullptr) {
            ++seen[closed_ids_.count(c.order_id) ? "request for a closed id" : "request for an unknown id"];
            refuse(c, RejectReason::UnknownOrder, out);
            return;
        }
        Resting order = *f.order;
        if (order.owner != 0 && order.owner != c.source) {
            ++seen["wrong owner"];
            refuse(c, RejectReason::NotOwner, out);
            return;
        }
        if (c.command == CommandType::Execute) {
            const std::uint32_t q = std::min(c.qty, order.open);
            f.order->open -= q;
            f.order->filled += q;
            if (f.order->open == 0) remove(b, f);
            ++seen["execute"];
            return;
        }
        std::uint32_t open = 0;
        if (c.command == CommandType::Modify) open = c.qty > order.filled ? c.qty - order.filled : 0;
        if (c.command == CommandType::Replace) open = c.qty;
        if (is_cancel || open == 0) {
            if (is_cancel) ++seen[order.filled ? "cancel after partial fill" : "cancel"];
            else ++seen["modify to filled quantity or less"];
            remove(b, f);
            report(c, ReportKind::Cancelled, order.price, order.filled, order.open, out);
            return;
        }
        if (c.price == order.price && open <= order.open) {
            ++seen["decrease keeps priority"];
            f.order->open = open;
            report(c, ReportKind::Replaced, c.price, order.filled, open, out);
            return;
        }
        ++seen[c.price == order.price ? "increase loses priority" : "price change"];
        remove(b, f, /*closed=*/false);
        report(c, ReportKind::Replaced, c.price, order.filled, open, out);
        order.price = c.price;
        order.open = open;
        const std::size_t before = out.size();
        arrive(b, f.side, order, out);
        if (out.size() != before) ++seen["modify crosses"];
    }

    const Book& book(std::uint32_t symbol) const { return books_.at(symbol); }
    std::map<std::string, std::size_t> seen;  // how often each rule of the spec was exercised

private:
    struct Found {
        Resting* order = nullptr;
        Side side = Side::BID;
        std::int64_t price = 0;
    };

    static Found find(Book& b, std::uint64_t id) {
        for (auto& [px, queue] : b.bids)
            for (auto& o : queue)
                if (o.id == id) return {&o, Side::BID, px};
        for (auto& [px, queue] : b.asks)
            for (auto& o : queue)
                if (o.id == id) return {&o, Side::ASK, px};
        return {};
    }

    template <class Levels>
    static void erase_from(Levels& levels, std::int64_t price, std::uint64_t id) {
        auto level = levels.find(price);
        auto& q = level->second;
        q.erase(std::find_if(q.begin(), q.end(), [&](const Resting& o) { return o.id == id; }));
        if (q.empty()) levels.erase(level);
    }

    void remove(Book& b, const Found& f, bool closed = true) {
        const std::uint64_t id = f.order->id;
        if (f.side == Side::BID) erase_from(b.bids, f.price, id);
        else erase_from(b.asks, f.price, id);
        resting_ids_.erase(id);
        if (closed) closed_ids_[id] = true;
    }

    // Match an incoming order, then rest what is left.
    void arrive(Book& b, Side side, Resting in, std::vector<std::string>& out) {
        if (side == Side::BID) match(b.asks, in, [&](std::int64_t px) { return px <= in.price; }, true, out);
        else match(b.bids, in, [&](std::int64_t px) { return px >= in.price; }, false, out);
        if (in.open == 0) {
            closed_ids_[in.id] = true;
            return;
        }
        resting_ids_[in.id] = true;
        if (side == Side::BID) b.bids[in.price].push_back(in);
        else b.asks[in.price].push_back(in);
    }

    template <class Levels, class Crosses>
    void match(Levels& opposite, Resting& in, Crosses crosses, bool in_is_buy, std::vector<std::string>& out) {
        while (in.open > 0 && !opposite.empty() && crosses(opposite.begin()->first)) {
            auto& queue = opposite.begin()->second;
            Resting& head = queue.front();
            const std::uint32_t q = std::min(in.open, head.open);
            out.push_back(trade_line(in_is_buy ? in.id : head.id, in_is_buy ? head.id : in.id, head.price, q));
            in.open -= q;
            in.filled += q;
            head.open -= q;
            head.filled += q;
            if (head.open == 0) {
                resting_ids_.erase(head.id);
                closed_ids_[head.id] = true;
                queue.pop_front();
                if (queue.empty()) opposite.erase(opposite.begin());
            }
        }
    }

    static void report(const Order& c, ReportKind kind, std::int64_t price, std::uint32_t filled,
                       std::uint32_t leaves, std::vector<std::string>& out) {
        out.push_back(report_line(Report{kind, RejectReason::UnknownOrder, c.order_id, c.symbol_id, c.source, price,
                                         filled, leaves}));
    }
    static void refuse(const Order& c, RejectReason why, std::vector<std::string>& out) {
        const auto kind = c.command == CommandType::Cancel ? ReportKind::CancelRejected : ReportKind::ModifyRejected;
        out.push_back(report_line(Report{kind, why, c.order_id, c.symbol_id, c.source, 0, 0, 0}));
    }

    std::vector<Book> books_;
    std::map<std::uint64_t, bool> resting_ids_;
    std::map<std::uint64_t, bool> closed_ids_;
};

}  // namespace difftest
