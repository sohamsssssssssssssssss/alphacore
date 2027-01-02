#include "flat_price_map.hpp"

#include <bit>

void PriceLevel::push_back(Order* order) {
    order->prev = tail;
    order->next = nullptr;

    if (tail != nullptr) {
        tail->next = order;
    } else {
        head = order;
    }

    tail = order;
    total_qty += order->qty;
}

void PriceLevel::unlink(Order* order) {
    if (order->prev != nullptr) {
        order->prev->next = order->next;
    } else {
        head = order->next;
    }

    if (order->next != nullptr) {
        order->next->prev = order->prev;
    } else {
        tail = order->prev;
    }

    total_qty -= order->qty;
    order->prev = nullptr;
    order->next = nullptr;
}

bool PriceLevel::empty() const {
    return head == nullptr;
}

namespace {
constexpr std::size_t kWords = LevelChunk::kLevels / 64;

// Lowest / highest non-empty level of a chunk that has at least one.
std::size_t lowest(const LevelChunk& chunk) {
    std::size_t w = 0;
    while (chunk.active[w] == 0) ++w;
    return w * 64 + static_cast<std::size_t>(std::countr_zero(chunk.active[w]));
}
std::size_t highest(const LevelChunk& chunk) {
    std::size_t w = kWords - 1;
    while (chunk.active[w] == 0) --w;
    return w * 64 + 63 - static_cast<std::size_t>(std::countl_zero(chunk.active[w]));
}
bool is_active(const LevelChunk& chunk, std::size_t i) { return (chunk.active[i / 64] >> (i % 64)) & 1u; }
}  // namespace

FlatPriceMap::FlatPriceMap(std::int64_t min_price, std::int64_t max_price, std::int64_t tick_size, bool owns_orders,
                           OrderIndex* shared_index, ChunkPool* shared_pool)
    : min_price_(min_price),
      max_price_(max_price),
      tick_size_(tick_size),
      owns_orders_(owns_orders),
      unit_tick_(tick_size == 1),
      own_index_(),
      order_index_(shared_index != nullptr ? *shared_index : own_index_),
      own_pool_(),
      pool_(shared_pool != nullptr ? *shared_pool : own_pool_),
      chunks_() {
    check_range(min_price_, max_price_, tick_size_);
}

void FlatPriceMap::check_range(std::int64_t min_price, std::int64_t max_price, std::int64_t tick_size) {
    // Unused prices cost nothing; the limit only catches a mistyped range.
    constexpr std::uint64_t kMaxSlots = 1ull << 28;
    if (tick_size <= 0) {
        throw std::invalid_argument("tick_size must be positive");
    }
    if (max_price <= min_price) {
        throw std::invalid_argument("max_price must be greater than min_price");
    }
    const std::uint64_t range = static_cast<std::uint64_t>(max_price) - static_cast<std::uint64_t>(min_price);
    if (range % static_cast<std::uint64_t>(tick_size) != 0) {
        throw std::invalid_argument("price range must be divisible by tick_size");
    }
    if (range / static_cast<std::uint64_t>(tick_size) > kMaxSlots) {
        throw std::invalid_argument("price range has too many ticks");
    }
}

FlatPriceMap::~FlatPriceMap() {
    if (!owns_orders_) {
        return;
    }
    for (auto& [key, chunk] : chunks_) {
        for (PriceLevel& level : chunk.levels) {
            for (Order* curr = level.head; curr != nullptr;) {
                Order* next = curr->next;
                delete curr;
                curr = next;
            }
        }
    }
}

std::size_t FlatPriceMap::price_to_index(std::int64_t price) const {
    if (price < min_price_ || price >= max_price_) {
        throw std::out_of_range("price out of range");
    }

    const std::int64_t diff = price - min_price_;
    if (!unit_tick_ && (diff % tick_size_ != 0)) {
        throw std::invalid_argument("price not aligned to tick_size");
    }

    return unit_tick_ ? static_cast<std::size_t>(diff) : static_cast<std::size_t>(diff / tick_size_);
}

bool FlatPriceMap::insert(std::int64_t price, Order* order) {
    if (order == nullptr) {
        throw std::invalid_argument("order must not be null");
    }

    const std::size_t idx = price_to_index(price);
    if (contains(order->order_id)) {
        return false;
    }

    const std::size_t key = idx / LevelChunk::kLevels;
    auto it = chunks_.find(key);
    if (it == chunks_.end()) {
        if (pool_.empty()) {
            it = chunks_.try_emplace(key).first;
        } else {
            auto node = std::move(pool_.back());
            pool_.pop_back();
            node.key() = key;
            it = chunks_.insert(std::move(node)).position;
        }
    }

    LevelChunk& chunk = it->second;
    const std::size_t i = idx % LevelChunk::kLevels;
    chunk.active[i / 64] |= std::uint64_t{1} << (i % 64);
    chunk.levels[i].push_back(order);
    order_index_.set(order->order_id, order);
    return true;
}

bool FlatPriceMap::remove(std::int64_t price, std::uint64_t order_id) {
    Order* order = order_index_.find(order_id);
    if (order == nullptr) {
        return false;
    }
    const std::size_t idx = price_to_index(price);
    const auto it = chunks_.find(idx / LevelChunk::kLevels);
    const std::size_t i = idx % LevelChunk::kLevels;
    if (it == chunks_.end() || !is_active(it->second, i)) {
        return false;
    }
    LevelChunk& chunk = it->second;
    PriceLevel& level = chunk.levels[i];

    level.unlink(order);
    order_index_.erase(order_id);
    if (owns_orders_) {
        delete order;
    }

    if (level.empty()) {
        chunk.active[i / 64] &= ~(std::uint64_t{1} << (i % 64));
        std::uint64_t any = 0;
        for (const std::uint64_t word : chunk.active) any |= word;
        if (any == 0) {
            pool_.push_back(chunks_.extract(it));  // every level is empty again, ready for reuse
        }
    }
    return true;
}

void FlatPriceMap::reduce(Order& resting, std::uint32_t by) {
    const std::size_t idx = price_to_index(resting.price);
    chunks_.at(idx / LevelChunk::kLevels).levels[idx % LevelChunk::kLevels].total_qty -= by;
    resting.qty -= by;
}

PriceLevel* FlatPriceMap::best_bid() {
    if (chunks_.empty()) {
        return nullptr;
    }
    LevelChunk& chunk = chunks_.rbegin()->second;
    return &chunk.levels[highest(chunk)];
}

PriceLevel* FlatPriceMap::best_ask() {
    if (chunks_.empty()) {
        return nullptr;
    }
    LevelChunk& chunk = chunks_.begin()->second;
    return &chunk.levels[lowest(chunk)];
}

std::int64_t FlatPriceMap::best_bid_price() const {
    if (chunks_.empty()) {
        return -1;
    }
    const auto& [key, chunk] = *chunks_.rbegin();
    return index_to_price(key * LevelChunk::kLevels + highest(chunk));
}

std::int64_t FlatPriceMap::best_ask_price() const {
    if (chunks_.empty()) {
        return -1;
    }
    const auto& [key, chunk] = *chunks_.begin();
    return index_to_price(key * LevelChunk::kLevels + lowest(chunk));
}

BookSideSnapshot FlatPriceMap::snapshot_side(bool is_bid) const {
    BookSideSnapshot snap;
    const auto add = [&](const PriceLevel& lvl, std::size_t idx) {
        LevelSnapshot ls;
        ls.price = index_to_price(idx);
        ls.total_qty = lvl.total_qty;
        for (const Order* o = lvl.head; o != nullptr; o = o->next) {
            ls.orders.push_back({o->order_id, o->price, o->qty, is_bid ? Side::BID : Side::ASK, o->timestamp_ns,
                                 o->session_id, o->account_id, o->filled,
                                 o->source});
        }
        snap.levels.push_back(std::move(ls));
    };
    // Best price first: bids downwards, asks upwards.
    if (is_bid) {
        for (auto it = chunks_.rbegin(); it != chunks_.rend(); ++it) {
            for (std::size_t i = LevelChunk::kLevels; i-- > 0;) {
                if (is_active(it->second, i)) add(it->second.levels[i], it->first * LevelChunk::kLevels + i);
            }
        }
    } else {
        for (const auto& [key, chunk] : chunks_) {
            for (std::size_t i = 0; i < LevelChunk::kLevels; ++i) {
                if (is_active(chunk, i)) add(chunk.levels[i], key * LevelChunk::kLevels + i);
            }
        }
    }
    return snap;
}

BookSideSnapshot FlatPriceMap::snapshot_bids() const {
    return snapshot_side(true);
}

BookSideSnapshot FlatPriceMap::snapshot_asks() const {
    return snapshot_side(false);
}
