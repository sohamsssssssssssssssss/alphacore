#include "flat_price_map.hpp"

#include <new>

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

FlatPriceMap::FlatPriceMap(std::int64_t min_price, std::int64_t max_price, std::int64_t tick_size, bool owns_orders,
                           OrderIndex* shared_index)
    : min_price_(min_price),
      max_price_(max_price),
      tick_size_(tick_size),
      owns_orders_(owns_orders),
      slots_(0),
      unit_tick_(tick_size == 1),
      levels_(),
      level_active_(),
      own_index_(),
      order_index_(shared_index != nullptr ? *shared_index : own_index_),
      best_bid_idx_{-1},
      best_ask_idx_{-1} {
    check_range(min_price_, max_price_, tick_size_);

    slots_ = static_cast<std::size_t>((max_price_ - min_price_) / tick_size_);
    levels_.reset(static_cast<PriceLevel*>(std::calloc(slots_, sizeof(PriceLevel))));
    level_active_.reset(static_cast<std::uint8_t*>(std::calloc(slots_, 1)));
    if (!levels_ || !level_active_) {
        throw std::bad_alloc();
    }
}

void FlatPriceMap::check_range(std::int64_t min_price, std::int64_t max_price, std::int64_t tick_size) {
    // 6 GiB of address space per side; beyond this an allocation is a configuration error.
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
    if (owns_orders_) {
        for (std::size_t i = 0; i < slots_; ++i) {
            if (level_active_[i] == 0) {
                continue;
            }
            Order* curr = levels_[i].head;
            while (curr != nullptr) {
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

    PriceLevel& level = levels_[idx];
    if (level_active_[idx] == 0) {
        level_active_[idx] = 1;
    }

    level.push_back(order);
    order_index_.set(order->order_id, order);

    const std::ptrdiff_t pidx = static_cast<std::ptrdiff_t>(idx);
    if (best_bid_idx_.value < pidx) {
        best_bid_idx_.value = pidx;
    }
    if (best_ask_idx_.value == -1 || pidx < best_ask_idx_.value) {
        best_ask_idx_.value = pidx;
    }
    return true;
}

bool FlatPriceMap::remove(std::int64_t price, std::uint64_t order_id) {
    Order* order = order_index_.find(order_id);
    if (order == nullptr) {
        return false;
    }
    const std::size_t idx = price_to_index(price);
    if (level_active_[idx] == 0) {
        return false;
    }
    PriceLevel& level = levels_[idx];

    level.unlink(order);
    order_index_.erase(order_id);
    if (owns_orders_) {
        delete order;
    }

    if (level.empty()) {
        level_active_[idx] = 0;

        // best_bid_idx_ / best_ask_idx_ are the highest / lowest active level. If both are this one, the side is
        // now empty: return without scanning, which would page in the whole of level_active_.
        const std::ptrdiff_t removed = static_cast<std::ptrdiff_t>(idx);
        if (best_bid_idx_.value == removed && best_ask_idx_.value == removed) {
            best_bid_idx_.value = -1;
            best_ask_idx_.value = -1;
            return true;
        }

        if (best_bid_idx_.value == static_cast<std::ptrdiff_t>(idx)) {
            // Scan downward to preserve nearby best-bid locality.
            best_bid_idx_.value = -1;
            for (std::ptrdiff_t i = static_cast<std::ptrdiff_t>(idx) - 1; i >= 0; --i) {
                if (level_active_[static_cast<std::size_t>(i)] != 0) {
                    best_bid_idx_.value = i;
                    break;
                }
            }
        }
        if (best_ask_idx_.value == static_cast<std::ptrdiff_t>(idx)) {
            // Scan upward to preserve nearby best-ask locality.
            best_ask_idx_.value = -1;
            for (std::ptrdiff_t i = static_cast<std::ptrdiff_t>(idx) + 1; i < static_cast<std::ptrdiff_t>(slots_); ++i) {
                if (level_active_[static_cast<std::size_t>(i)] != 0) {
                    best_ask_idx_.value = i;
                    break;
                }
            }
        }
    }

    return true;
}

PriceLevel* FlatPriceMap::best_bid() {
    const std::ptrdiff_t start = best_bid_idx_.value;
    if (start < 0) {
        return nullptr;  // empty side: no scan
    }

    for (std::ptrdiff_t i = start; i >= 0; --i) {
        if (level_active_[static_cast<std::size_t>(i)] != 0) {
            best_bid_idx_.value = i;
            return &levels_[static_cast<std::size_t>(i)];
        }
    }

    best_bid_idx_.value = -1;
    return nullptr;
}

PriceLevel* FlatPriceMap::best_ask() {
    const std::ptrdiff_t start = best_ask_idx_.value;
    if (start < 0) {
        return nullptr;  // empty side: no scan
    }

    for (std::ptrdiff_t i = start; i < static_cast<std::ptrdiff_t>(slots_); ++i) {
        if (level_active_[static_cast<std::size_t>(i)] != 0) {
            best_ask_idx_.value = i;
            return &levels_[static_cast<std::size_t>(i)];
        }
    }

    best_ask_idx_.value = -1;
    return nullptr;
}

std::int64_t FlatPriceMap::best_bid_price() const {
    for (std::ptrdiff_t i = static_cast<std::ptrdiff_t>(slots_) - 1; i >= 0; --i) {
        if (level_active_[static_cast<std::size_t>(i)] != 0) {
            return min_price_ + static_cast<std::int64_t>(i) * tick_size_;
        }
    }
    return -1;
}

std::int64_t FlatPriceMap::best_ask_price() const {
    for (std::size_t i = 0; i < slots_; ++i) {
        if (level_active_[i] != 0) {
            return min_price_ + static_cast<std::int64_t>(i) * tick_size_;
        }
    }
    return -1;
}

BookSideSnapshot FlatPriceMap::snapshot_side(bool is_bid) const {
    BookSideSnapshot snap;
    // best_ask_idx_ / best_bid_idx_ are the lowest / highest active level of this map.
    const std::ptrdiff_t lo = best_ask_idx_.value;
    const std::ptrdiff_t hi = best_bid_idx_.value;
    if (lo < 0 || hi < 0) {
        return snap;
    }
    if (is_bid) {
        for (std::ptrdiff_t i = hi; i >= lo; --i) {
            if (level_active_[static_cast<std::size_t>(i)] == 0) continue;
            const PriceLevel& lvl = levels_[static_cast<std::size_t>(i)];
            if (lvl.head == nullptr) continue;
            LevelSnapshot ls;
            ls.price = min_price_ + static_cast<std::int64_t>(i) * tick_size_;
            ls.total_qty = lvl.total_qty;
            for (const Order* o = lvl.head; o != nullptr; o = o->next) {
                OrderSnapshot os;
                os.order_id = o->order_id;
                os.price = o->price;
                os.qty = o->qty;
                os.side = Side::BID;
                os.timestamp_ns = o->timestamp_ns;
                os.session_id = o->session_id;
                os.account_id = o->account_id;
                ls.orders.push_back(os);
            }
            snap.levels.push_back(std::move(ls));
        }
    } else {
        for (std::size_t i = static_cast<std::size_t>(lo); i <= static_cast<std::size_t>(hi); ++i) {
            if (level_active_[i] == 0) continue;
            const PriceLevel& lvl = levels_[i];
            if (lvl.head == nullptr) continue;
            LevelSnapshot ls;
            ls.price = min_price_ + static_cast<std::int64_t>(i) * tick_size_;
            ls.total_qty = lvl.total_qty;
            for (const Order* o = lvl.head; o != nullptr; o = o->next) {
                OrderSnapshot os;
                os.order_id = o->order_id;
                os.price = o->price;
                os.qty = o->qty;
                os.side = Side::ASK;
                os.timestamp_ns = o->timestamp_ns;
                os.session_id = o->session_id;
                os.account_id = o->account_id;
                ls.orders.push_back(os);
            }
            snap.levels.push_back(std::move(ls));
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
