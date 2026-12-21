#pragma once

#include <atomic>
#include <cstdint>
#include <deque>
#include <memory>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <vector>

#include "flat_price_map.hpp"
#include "mpsc_queue.hpp"
#include "pool.hpp"
#include <vector>

struct Trade {
    std::uint64_t buy_order_id;
    std::uint64_t sell_order_id;
    std::int64_t price;
    std::uint32_t qty;
    std::uint64_t timestamp_ns;
};

// Trades a stopping worker could not fit in the output queue; pop_trade() returns them after the queued ones.
struct TradeOverflow {
    std::mutex mutex;
    std::deque<Trade> trades;
    std::atomic<bool> used{false};
};

class WorkerThread {
public:
    WorkerThread(std::int64_t min_price, std::int64_t max_price, std::int64_t tick_size,
                 MpscQueue<Trade, (1u << 20)>* out,
                 std::atomic<std::uint64_t>* rejected,
                 TradeOverflow* overflow,
                 std::int64_t price_band_center = 0,
                 std::int64_t price_band_half_width = 0);
    ~WorkerThread();

    WorkerThread(const WorkerThread&) = delete;
    WorkerThread& operator=(const WorkerThread&) = delete;

    bool enqueue(const Order& order);
    void start();
    void request_stop();
    void join();

    // Appends one snapshot per symbol this worker has a book for.
    void snapshot(std::vector<BookSnapshot>& out) const;

private:
    // shortcut: fixed cap, orders for further symbols are rejected; make it configurable if a worker needs more.
    static constexpr std::size_t kMaxBooks = 1024;

    struct Book {
        Book(std::int64_t min_price, std::int64_t max_price, std::int64_t tick_size, FlatPriceMap::OrderIndex* index)
            : bids(min_price, max_price, tick_size, false, index),
              asks(min_price, max_price, tick_size, false, index) {}
        FlatPriceMap bids;
        FlatPriceMap asks;
    };

    void run();
    void handle_order(const Order& incoming);
    void match_bid(Book& book, Order* bid);
    void match_ask(Book& book, Order* ask);
    void publish_trade(std::uint64_t buy_id, std::uint64_t sell_id, std::int64_t px, std::uint32_t qty);

#ifdef ALPHACORE_FAULT_INJECT
    bool check_order_safety(Book& book, const Order& incoming);
#endif

    std::atomic<bool> running_;
    std::thread thread_;

    MpscQueue<Order, 65536> in_queue_;
    const std::int64_t min_price_;
    const std::int64_t max_price_;
    const std::int64_t tick_size_;
    FlatPriceMap::OrderIndex order_index_;  // shared by all books: one lookup finds any live id
    std::unordered_map<std::uint32_t, std::unique_ptr<Book>> books_;

    // Held by the worker while it changes books_, released while it waits for room in the trade queue.
    mutable std::mutex books_mutex_;
    mutable std::atomic<int> snapshot_waiters_{0};
    std::unique_lock<std::mutex> books_lock_{books_mutex_, std::defer_lock};  // worker thread only
    Pool<Order, 100000> pool_;
    MpscQueue<Trade, (1u << 20)>* out_trades_;
    std::atomic<std::uint64_t>* rejected_;
    TradeOverflow* overflow_;
    bool spilling_{false};  // worker thread only; once set, later trades follow to keep their order

#ifdef ALPHACORE_FAULT_INJECT
    std::int64_t price_band_center_;
    std::int64_t price_band_half_width_;
#endif
};

class MatchingEngine {
public:
    explicit MatchingEngine(std::size_t num_threads = std::thread::hardware_concurrency(),
                            std::int64_t min_price = 1,
                            std::int64_t max_price = 1'000'001,
                            std::int64_t tick_size = 1,
                            std::int64_t price_band = 0);
    ~MatchingEngine();

    MatchingEngine(const MatchingEngine&) = delete;
    MatchingEngine& operator=(const MatchingEngine&) = delete;

    void start();
    void stop();
    // False means rejected and not queued: price outside [min_price, max_price) or off the tick grid.
    bool route(const Order& order);
    // Orders rejected so far, by route() or (duplicate live order id) by a worker.
    std::uint64_t rejected_orders() const { return rejected_.load(std::memory_order_relaxed); }

    bool pop_trade(Trade& trade);
    std::vector<BookSnapshot> snapshot_all() const;

private:
    std::size_t route_worker(std::uint32_t symbol_id) const;

    std::atomic<bool> started_;
    TradeOverflow overflow_;
    std::vector<std::unique_ptr<WorkerThread>> workers_;
    MpscQueue<Trade, (1u << 20)> trades_out_;
    std::int64_t price_band_;
    const std::int64_t min_price_;
    const std::int64_t max_price_;
    const std::int64_t tick_size_;
    std::atomic<std::uint64_t> rejected_{0};
};
