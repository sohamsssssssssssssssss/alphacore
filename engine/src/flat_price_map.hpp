#pragma once

#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <memory>
#include <stdexcept>
#include <unordered_map>
#include <vector>

enum class Side : std::uint8_t {
    BID,
    ASK,
};

struct Order {
    Order() : order_id(0), symbol_id(0), price(0), qty(0), side(Side::BID), timestamp_ns(0),
              prev(nullptr), next(nullptr), session_id(0), account_id(0) {}

    std::uint64_t order_id;
    std::uint32_t symbol_id;
    std::int64_t price;
    std::uint32_t qty;
    Side side;
    std::uint32_t source{0};  // submitter tag echoed back on a reject (MatchingEngine::new_source)
    std::uint64_t timestamp_ns;

    Order* prev;
    Order* next;

    // Safety check fields (used when ALPHACORE_FAULT_INJECT is active)
    std::uint32_t session_id;
    std::uint32_t account_id;

    explicit Order(std::uint64_t id,
                   std::int64_t px,
                   std::uint32_t quantity,
                   Side s,
                   std::uint32_t symbol = 0,
                   std::uint64_t ts_ns = 0,
                   std::uint32_t session = 0,
                   std::uint32_t account = 0)
        : order_id(id),
          symbol_id(symbol),
          price(px),
          qty(quantity),
          side(s),
          timestamp_ns(ts_ns),
          prev(nullptr),
          next(nullptr),
          session_id(session),
          account_id(account) {}
};

struct PriceLevel {
    Order* head;
    Order* tail;
    std::uint64_t total_qty;

    PriceLevel() : head(nullptr), tail(nullptr), total_qty(0) {}

    void push_back(Order* order);
    void unlink(Order* order);
    bool empty() const;
};

// order id -> resting order. Small ids index a vector; ids >= kDenseIds go to a hash map, so the
// vector stays bounded (128 MiB) and any 64-bit id works.
struct OrderIndex {
    static constexpr std::uint64_t kDenseIds = 1ull << 24;

    std::vector<Order*> dense;
    std::unordered_map<std::uint64_t, Order*> sparse;

    Order* find(std::uint64_t id) const {
        if (id < dense.size()) return dense[id];
        if (id < kDenseIds) return nullptr;
        const auto it = sparse.find(id);
        return it == sparse.end() ? nullptr : it->second;
    }
    void set(std::uint64_t id, Order* order) {
        if (id >= kDenseIds) {
            sparse[id] = order;
            return;
        }
        if (id >= dense.size()) {
            std::size_t size = dense.empty() ? 1024 : dense.size();
            while (size <= id) size <<= 1u;
            dense.resize(size, nullptr);
        }
        dense[id] = order;
    }
    void erase(std::uint64_t id) {
        if (id >= kDenseIds) {
            sparse.erase(id);
        } else if (id < dense.size()) {
            dense[id] = nullptr;
        }
    }
};

// Snapshot of a single order (used for book-state comparison)
struct OrderSnapshot {
    std::uint64_t order_id;
    std::int64_t price;
    std::uint32_t qty;
    Side side;
    std::uint64_t timestamp_ns;
    std::uint32_t session_id;
    std::uint32_t account_id;
};

// Snapshot of a single price level
struct LevelSnapshot {
    std::int64_t price;
    std::uint64_t total_qty;
    std::vector<OrderSnapshot> orders;
};

// Complete book snapshot for one side
struct BookSideSnapshot {
    std::vector<LevelSnapshot> levels;
};

// Full book state for one symbol
struct BookSnapshot {
    std::uint32_t symbol_id;
    BookSideSnapshot bids;
    BookSideSnapshot asks;
};

class FlatPriceMap {
public:
    // Books that share an index (all of a worker's books) also share id uniqueness.
    FlatPriceMap(std::int64_t min_price, std::int64_t max_price, std::int64_t tick_size, bool owns_orders = true,
                 OrderIndex* shared_index = nullptr);
    ~FlatPriceMap();

    // Throws std::invalid_argument for a range no book can be built on.
    static void check_range(std::int64_t min_price, std::int64_t max_price, std::int64_t tick_size);

    FlatPriceMap(const FlatPriceMap&) = delete;
    FlatPriceMap& operator=(const FlatPriceMap&) = delete;

    // False (book unchanged) if order->order_id is already resting here.
    bool insert(std::int64_t price, Order* order);
    bool contains(std::uint64_t order_id) const {
        return order_index_.find(order_id) != nullptr;
    }
    bool remove(std::int64_t price, std::uint64_t order_id);

    bool empty() const { return best_bid_idx_.value < 0; }
    PriceLevel* best_bid();
    PriceLevel* best_ask();
    std::int64_t best_bid_price() const;
    std::int64_t best_ask_price() const;

    // Snapshot: capture all active levels and their orders
    BookSideSnapshot snapshot_bids() const;
    BookSideSnapshot snapshot_asks() const;

private:
    BookSideSnapshot snapshot_side(bool is_bid) const;
    std::size_t price_to_index(std::int64_t price) const;

    const std::int64_t min_price_;
    const std::int64_t max_price_;
    const std::int64_t tick_size_;
    const bool owns_orders_;
    std::size_t slots_;
    bool unit_tick_;

    // calloc'd so a book only occupies the pages it has used (there is one book per symbol).
    struct Free {
        void operator()(void* p) const { std::free(p); }
    };
    std::unique_ptr<PriceLevel[], Free> levels_;
    std::unique_ptr<std::uint8_t[], Free> level_active_;
    OrderIndex own_index_;
    OrderIndex& order_index_;

    struct alignas(64) CacheIndex {
        std::ptrdiff_t value;
    };
    CacheIndex best_bid_idx_;
    CacheIndex best_ask_idx_;
};
