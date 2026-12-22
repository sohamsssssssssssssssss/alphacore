#include "engine.hpp"

#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <new>
#include <thread>

#ifdef __APPLE__
#include <pthread.h>
#include <pthread/qos.h>
#endif

namespace {
std::uint64_t now_ns() {
    return static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::steady_clock::now().time_since_epoch())
            .count());
}
}  // namespace

// Set current thread to high QoS (performance cores on Apple Silicon)
static inline void set_perf_qos() {
#ifdef __APPLE__
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
#endif
}

WorkerThread::WorkerThread(std::int64_t min_price,
                           std::int64_t max_price,
                           std::int64_t tick_size,
                           MpscQueue<Trade, (1u << 20)>* out,
                           RejectLog* rejects,
                           TradeOverflow* overflow,
                           std::int64_t price_band_center,
                           std::int64_t price_band_half_width,
                           std::size_t max_books)
    : running_(false), thread_(), in_queue_(), min_price_(min_price), max_price_(max_price), tick_size_(tick_size),
      max_books_(max_books), pool_(), out_trades_(out), rejects_(rejects), overflow_(overflow)
#ifdef ALPHACORE_FAULT_INJECT
      , price_band_center_(price_band_center), price_band_half_width_(price_band_half_width)
#endif
{}

WorkerThread::~WorkerThread() {
    request_stop();
    join();
}

bool WorkerThread::enqueue(const Order& order) {
    return in_queue_.push(order);
}

void WorkerThread::start() {
    spilling_ = overflow_->pending.load(std::memory_order_acquire) > 0;
    stalled_.store(false, std::memory_order_relaxed);
    running_.store(true, std::memory_order_release);
    thread_ = std::thread([this]() {
        set_perf_qos();
        run();
    });
}

void WorkerThread::request_stop() {
    running_.store(false, std::memory_order_release);
}

void WorkerThread::join() {
    if (thread_.joinable()) {
        thread_.join();
    }
}

#ifdef ALPHACORE_FAULT_INJECT
bool WorkerThread::check_order_safety(Book& book, const Order& incoming) {
    // --- CHECK 1: Self-trade prevention ---
    // Reject an order if it would trade against a resting order from the same session.
    if (incoming.side == Side::BID) {
        PriceLevel* best_ask = book.asks.best_ask();
        if (best_ask && best_ask->head) {
            // The best ask's head is the order at the front of the queue
            Order* top = best_ask->head;
            if (top->session_id == incoming.session_id && top->session_id != 0) {
                return false; // self-trade detected
            }
        }
    } else {
        PriceLevel* best_bid = book.bids.best_bid();
        if (best_bid && best_bid->head) {
            Order* top = best_bid->head;
            if (top->session_id == incoming.session_id && top->session_id != 0) {
                return false; // self-trade detected
            }
        }
    }

    // --- CHECK 2: Wash-trade heuristic ---
    // Flag same-account cross: both sides of the potential trade belong to same account.
    if (incoming.side == Side::BID) {
        PriceLevel* best_ask = book.asks.best_ask();
        if (best_ask && best_ask->head) {
            Order* top = best_ask->head;
            if (top->account_id == incoming.account_id && top->account_id != 0) {
                return false; // wash-trade detected
            }
        }
    } else {
        PriceLevel* best_bid = book.bids.best_bid();
        if (best_bid && best_bid->head) {
            Order* top = best_bid->head;
            if (top->account_id == incoming.account_id && top->account_id != 0) {
                return false; // wash-trade detected
            }
        }
    }

    // --- CHECK 3: Limit-up / limit-down price band ---
    // Reject orders with price outside [center - half_width, center + half_width].
    if (price_band_half_width_ > 0) {
        const std::int64_t low = price_band_center_ - price_band_half_width_;
        const std::int64_t high = price_band_center_ + price_band_half_width_;
        if (incoming.price < low || incoming.price > high) {
            return false; // price outside band
        }
    }

    return true;
}
#endif

void WorkerThread::snapshot(std::vector<BookSnapshot>& out) const {
    std::lock_guard<std::mutex> gate(snapshot_gate_);
    std::lock_guard<TicketMutex> lock(books_mutex_);
    for (const auto& [symbol_id, book] : books_) {
        out.push_back({symbol_id, book->bids.snapshot_bids(), book->asks.snapshot_asks()});
    }
}

void WorkerThread::run() {
    Order incoming(0, 1, 0, Side::BID, 0);
    // One lock per batch, not per order. False only when the queue is empty.
    auto drain_batch = [&] {
        if (!in_queue_.pop(incoming)) {
            return false;
        }
        books_lock_.lock();
        int n = 0;
        do {
            handle_order(incoming);
        } while (++n < 256 && in_queue_.pop(incoming));
        books_lock_.unlock();
        return true;
    };

    while (running_.load(std::memory_order_acquire)) {
        if (!drain_batch()) {
            std::this_thread::yield();
        }
    }
    // Stopping: drain everything.
    while (drain_batch()) {
    }
}

void WorkerThread::handle_order(const Order& incoming) {
    // A second live order with the same id would make remove() unlink the wrong one.
    if (order_index_.find(incoming.order_id) != nullptr) {
        rejects_->queue(incoming, RejectReason::DuplicateOrderId);
        return;
    }

    Book* book = find_or_create_book(incoming.symbol_id);
    if (book == nullptr) {
        rejects_->queue(incoming, RejectReason::BookLimit);
        return;
    }
    place_order(*book, incoming);
    if (book->bids.empty() && book->asks.empty()) {
        empty_books_.insert(incoming.symbol_id);
    } else if (!empty_books_.empty()) {
        empty_books_.erase(incoming.symbol_id);
    }
}

WorkerThread::Book* WorkerThread::find_or_create_book(std::uint32_t symbol_id) {
    const auto it = books_.find(symbol_id);
    if (it != books_.end()) {
        return it->second.get();
    }
    if (books_.size() < max_books_) {
        try {
            return books_.emplace(symbol_id, std::make_unique<Book>(min_price_, max_price_, tick_size_, &order_index_,
                                                              &chunk_pool_))
                .first->second.get();
        } catch (const std::bad_alloc&) {
            // Out of memory: fall through and reuse an empty book.
        }
    }
    if (empty_books_.empty()) {
        return nullptr;
    }
    // Re-key an empty book instead of freeing it: nothing to allocate or zero.
    auto node = books_.extract(*empty_books_.begin());
    empty_books_.erase(empty_books_.begin());
    node.key() = symbol_id;
    return books_.insert(std::move(node)).position->second.get();
}

void WorkerThread::place_order(Book& book, const Order& incoming) {
#ifdef ALPHACORE_FAULT_INJECT
    if (!check_order_safety(book, incoming)) {
        rejects_->queue(incoming, RejectReason::SafetyCheck);
        return;
    }
#endif

    Order* live = pool_.acquire(incoming.order_id, incoming.price, incoming.qty, incoming.side,
                                incoming.symbol_id, incoming.timestamp_ns,
                                incoming.session_id, incoming.account_id);
    // Before any matching, so a rejected order never trades.
    if (live == nullptr) {
        rejects_->queue(incoming, RejectReason::OrderPoolFull);
        return;
    }

    if (live->side == Side::BID) {
        match_bid(book, live);
    } else {
        match_ask(book, live);
    }
}

void WorkerThread::match_bid(Book& book, Order* bid) {
    while (bid->qty > 0) {
        PriceLevel* best_ask_level = book.asks.best_ask();
        if (best_ask_level == nullptr || best_ask_level->head == nullptr) {
            break;
        }

        Order* ask = best_ask_level->head;
        if (ask->price > bid->price) {
            break;
        }

        const std::uint32_t fill_qty = (bid->qty < ask->qty) ? bid->qty : ask->qty;
        const std::int64_t fill_px = ask->price;

        bid->qty -= fill_qty;
        ask->qty -= fill_qty;
        best_ask_level->total_qty -= fill_qty;

        // Book is made consistent first: publish_trade may release books_lock_.
        const std::uint64_t ask_id = ask->order_id;
        if (ask->qty == 0) {
            book.asks.remove(ask->price, ask_id);
            pool_.release(ask);
        }
        publish_trade(bid->order_id, ask_id, fill_px, fill_qty);
    }

    if (bid->qty > 0) {
        book.bids.insert(bid->price, bid);
    } else {
        pool_.release(bid);
    }
}

void WorkerThread::match_ask(Book& book, Order* ask) {
    while (ask->qty > 0) {
        PriceLevel* best_bid_level = book.bids.best_bid();
        if (best_bid_level == nullptr || best_bid_level->head == nullptr) {
            break;
        }

        Order* bid = best_bid_level->head;
        if (bid->price < ask->price) {
            break;
        }

        const std::uint32_t fill_qty = (ask->qty < bid->qty) ? ask->qty : bid->qty;
        const std::int64_t fill_px = bid->price;

        ask->qty -= fill_qty;
        bid->qty -= fill_qty;
        best_bid_level->total_qty -= fill_qty;

        const std::uint64_t bid_id = bid->order_id;
        if (bid->qty == 0) {
            book.bids.remove(bid->price, bid_id);
            pool_.release(bid);
        }
        publish_trade(bid_id, ask->order_id, fill_px, fill_qty);
    }

    if (ask->qty > 0) {
        book.asks.insert(ask->price, ask);
    } else {
        pool_.release(ask);
    }
}

void WorkerThread::publish_trade(std::uint64_t buy_id,
                                 std::uint64_t sell_id,
                                 std::int64_t px,
                                 std::uint32_t qty) {
    Trade t{buy_id, sell_id, px, qty, now_ns()};
    bool waited = false;
    std::size_t unread = 0;                                 // overflowed trades, when last seen
    std::uint64_t popped = 0;                               // consumer pops, when last seen
    std::chrono::steady_clock::time_point stuck_since{};
    for (;;) {
        const std::size_t pending = spilling_ ? overflow_->pending.load(std::memory_order_acquire) : 0;
        spilling_ = pending > 0;
        if (!spilling_ && out_trades_->push(t)) {
            if (waited) {
                stalled_.store(false, std::memory_order_relaxed);
            }
            return;
        }
        // Stopping: the consumer may be the thread waiting in stop(), so never block it.
        if (!running_.load(std::memory_order_acquire)) {
            spilling_ = true;
            std::lock_guard<std::mutex> lock(overflow_->mutex);
            overflow_->trades.push_back(t);
            overflow_->pending.store(overflow_->trades.size(), std::memory_order_release);
            return;
        }
        const auto now = std::chrono::steady_clock::now();
        const std::uint64_t pops = overflow_->popped.load(std::memory_order_relaxed);
        if (!waited || pending < unread || pops != popped) {  // first wait, or the consumer is still popping
            waited = true;
            unread = pending;
            popped = pops;
            stuck_since = now;
            stalled_.store(false, std::memory_order_relaxed);
        } else if (now - stuck_since >= kStallLimit) {
            stalled_.store(true, std::memory_order_relaxed);
        }
        books_lock_.unlock();  // the consumer may be in snapshot_all()
        std::this_thread::yield();
        books_lock_.lock();
    }
}

MatchingEngine::MatchingEngine(std::size_t num_threads,
                               std::int64_t min_price,
                               std::int64_t max_price,
                               std::int64_t tick_size,
                               std::int64_t price_band,
                               std::size_t max_books_per_worker)
    : started_(false), workers_(), trades_out_(), price_band_(price_band),
      min_price_(min_price), max_price_(max_price), tick_size_(tick_size) {
    // Books are built later, on the worker threads, where a throw would terminate the process.
    FlatPriceMap::check_range(min_price, max_price, tick_size);
    const std::size_t threads = (num_threads == 0) ? 1 : num_threads;
    workers_.reserve(threads);
    for (std::size_t i = 0; i < threads; ++i) {
        workers_.push_back(std::make_unique<WorkerThread>(min_price, max_price, tick_size, &trades_out_, &rejects_, &overflow_, 500,
                                                          price_band_, max_books_per_worker));
    }
}

MatchingEngine::~MatchingEngine() {
    stop();
}

void MatchingEngine::start() {
    std::lock_guard<std::mutex> lifecycle(lifecycle_);
    bool expected = false;
    if (!started_.compare_exchange_strong(expected, true, std::memory_order_acq_rel)) {
        return;
    }

    for (auto& w : workers_) {
        w->start();
    }
}

void MatchingEngine::stop() {
    std::lock_guard<std::mutex> lifecycle(lifecycle_);
    bool expected = true;
    if (!started_.compare_exchange_strong(expected, false, std::memory_order_acq_rel)) {
        return;
    }

    // Refuse new orders while draining, or producers could keep a worker busy for ever.
    stopping_.store(true, std::memory_order_release);
    for (auto& w : workers_) {
        w->request_stop();
    }
    for (auto& w : workers_) {
        w->join();
    }
    stopping_.store(false, std::memory_order_release);
}

std::size_t MatchingEngine::route_worker(std::uint32_t symbol_id) const {
    return static_cast<std::size_t>(std::hash<std::uint32_t>{}(symbol_id) % workers_.size());
}

std::uint64_t MatchingEngine::rejected_orders() const {
    std::uint64_t total = 0;
    for (std::size_t i = 0; i < static_cast<std::size_t>(RejectReason::Count); ++i) {
        total += rejects_.counted(static_cast<RejectReason>(i));
    }
    return total;
}

bool MatchingEngine::route(const Order& order, RejectReason* why) {
    const auto reject = [&](RejectReason reason) {
        rejects_.count(reason);
        if (why != nullptr) {
            *why = reason;
        }
        return false;
    };
    // Checked here because a bad price would otherwise throw on the worker thread.
    if (order.price < min_price_ || order.price >= max_price_) {
        return reject(RejectReason::PriceOutOfRange);
    }
    if ((order.price - min_price_) % tick_size_ != 0) {
        return reject(RejectReason::PriceOffTick);
    }
    if (order.qty == 0) {
        return reject(RejectReason::ZeroQty);
    }
    if (stopping_.load(std::memory_order_acquire)) {
        return reject(RejectReason::EngineStopping);
    }
    const std::size_t idx = route_worker(order.symbol_id);
    while (!workers_[idx]->enqueue(order)) {
        if (!started_.load(std::memory_order_acquire) || workers_[idx]->stalled()) {
            return reject(RejectReason::QueueFull);
        }
        std::this_thread::yield();
    }
    return true;
}

bool MatchingEngine::pop_trade(Trade& trade) {
    // Read the count first: a worker's queued trades are then visible before its overflowed ones.
    const bool overflowed = overflow_.pending.load(std::memory_order_acquire) > 0;
    if (trades_out_.pop(trade)) {
        if (overflowed) {
            overflow_.popped.fetch_add(1, std::memory_order_relaxed);
        }
        return true;
    }
    if (!overflowed) {
        return false;
    }
    std::lock_guard<std::mutex> lock(overflow_.mutex);
    if (overflow_.trades.empty()) {
        return false;
    }
    trade = overflow_.trades.front();
    overflow_.trades.pop_front();
    overflow_.pending.store(overflow_.trades.size(), std::memory_order_release);
    return true;
}

std::vector<BookSnapshot> MatchingEngine::snapshot_all() const {
    std::vector<BookSnapshot> result;
    for (const auto& w : workers_) {
        w->snapshot(result);
    }
    std::sort(result.begin(), result.end(),
              [](const BookSnapshot& a, const BookSnapshot& b) { return a.symbol_id < b.symbol_id; });
    return result;
}

// stubs
bool MatchingEngine::cancel(std::uint64_t, std::uint32_t, std::uint32_t, RejectReason*) { return false; }
bool MatchingEngine::modify(std::uint64_t, std::uint32_t, std::int64_t, std::uint32_t, std::uint32_t, RejectReason*) {
    return false;
}
bool MatchingEngine::replay(const Order&, RejectReason*) { return false; }
bool MatchingEngine::pop_event(Event&) { return false; }
bool MatchingEngine::pop_report(Report&) { return false; }
