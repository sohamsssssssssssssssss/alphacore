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
                           MpscQueue<Event, (1u << 20)>* out,
                           RejectLog* rejects,
                           TradeOverflow* overflow,
                           CloseLog* closes,
                           std::int64_t price_band_center,
                           std::int64_t price_band_half_width,
                           std::size_t max_books)
    : running_(false), thread_(), in_queue_(), min_price_(min_price), max_price_(max_price), tick_size_(tick_size),
      max_books_(max_books), pool_(), out_(out), rejects_(rejects), overflow_(overflow), closes_(closes)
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
            Order* top = best_ask->head;
            if (incoming.price >= top->price && top->session_id == incoming.session_id && top->session_id != 0) {
                return false; // self-trade detected
            }
        }
    } else {
        PriceLevel* best_bid = book.bids.best_bid();
        if (best_bid && best_bid->head) {
            Order* top = best_bid->head;
            if (incoming.price <= top->price && top->session_id == incoming.session_id && top->session_id != 0) {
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
            if (incoming.price >= top->price && top->account_id == incoming.account_id && top->account_id != 0) {
                return false; // wash-trade detected
            }
        }
    } else {
        PriceLevel* best_bid = book.bids.best_bid();
        if (best_bid && best_bid->head) {
            Order* top = best_bid->head;
            if (incoming.price <= top->price && top->account_id == incoming.account_id && top->account_id != 0) {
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
    if (incoming.command != CommandType::New) {
        handle_request(incoming);
        return;
    }
    // A second live order with the same id would make remove() unlink the wrong one.
    if (order_index_.find(incoming.order_id) != nullptr) {
        rejects_->queue(incoming, RejectReason::DuplicateOrderId);
        closes_->add(incoming);
        return;
    }

    Book* book = find_or_create_book(incoming.symbol_id);
    if (book == nullptr) {
        rejects_->queue(incoming, RejectReason::BookLimit);
        closes_->add(incoming);
        return;
    }
#ifdef ALPHACORE_FAULT_INJECT
    if (!check_order_safety(*book, incoming)) {
        rejects_->queue(incoming, RejectReason::SafetyCheck);
        closes_->add(incoming);
        note_emptiness(*book, incoming.symbol_id);
        return;
    }
#endif
    Order taker = incoming;
    taker.filled = 0;
    match_and_rest(*book, taker);
    note_emptiness(*book, incoming.symbol_id);
}

// Cancel, modify, replace, execute: everything that acts on a resting order. CANCEL_MODIFY_SPEC.md.
void WorkerThread::handle_request(const Order& request) {
    Order* live = order_index_.find(request.order_id);
    if (live == nullptr || live->symbol_id != request.symbol_id) {
        refuse(request, RejectReason::UnknownOrder);
        return;
    }
    if (live->source != 0 && live->source != request.source) {
        refuse(request, RejectReason::NotOwner);
        return;
    }
    // A resting order's book exists: only empty books are re-keyed.
    Book& book = *books_.at(request.symbol_id);
    FlatPriceMap& side = live->side == Side::BID ? book.bids : book.asks;
    const auto close = [&] {
        side.remove(live->price, live->order_id);
        closes_->add(*live);
        pool_.release(live);
        note_emptiness(book, request.symbol_id);
    };

    if (request.command == CommandType::Execute) {
        const std::uint32_t qty = std::min(request.qty, live->qty);
        live->filled += qty;
        side.reduce(*live, qty);
        if (live->qty == 0) {
            close();
        }
        return;
    }

    std::uint32_t open = 0;  // stays 0 for a cancel
    if (request.command == CommandType::Replace) {
        open = request.qty;
    } else if (request.command == CommandType::Modify && request.qty > live->filled) {
        open = request.qty - live->filled;
    }

    if (open == 0) {
        const std::int64_t price = live->price;
        const std::uint32_t filled = live->filled;
        const std::uint32_t removed = live->qty;
        close();
        publish_report(request, ReportKind::Cancelled, price, filled, removed);
        return;
    }
    if (request.price == live->price && open <= live->qty) {
        side.reduce(*live, live->qty - open);  // keeps priority
        publish_report(request, ReportKind::Replaced, request.price, live->filled, open);
        return;
    }

    // Priority is lost: the order comes back as an incoming one, keeping its fills.
    Order taker = *live;
    taker.price = request.price;
    taker.qty = open;
#ifdef ALPHACORE_FAULT_INJECT
    if (!check_order_safety(book, taker)) {
        refuse(request, RejectReason::SafetyCheck);
        return;
    }
#endif
    // Before the order leaves the book: publishing may release books_lock_, and a snapshot must still see it.
    publish_report(request, ReportKind::Replaced, taker.price, taker.filled, open);
    side.remove(live->price, live->order_id);
    pool_.release(live);  // match_and_rest takes it back if anything has to rest
    match_and_rest(book, taker);
    note_emptiness(book, request.symbol_id);
}

void WorkerThread::note_emptiness(const Book& book, std::uint32_t symbol_id) {
    if (book.bids.empty() && book.asks.empty()) {
        empty_books_.insert(symbol_id);
    } else if (!empty_books_.empty()) {
        empty_books_.erase(symbol_id);
    }
}

// A pool slot is taken only for what has to rest, so an order that can trade does so even when the pool is
// full. A remainder left after trading consumed a resting order, which freed a slot.
void WorkerThread::match_and_rest(Book& book, Order& taker) {
    if (taker.side == Side::BID) {
        match_bid(book, taker);
    } else {
        match_ask(book, taker);
    }
    if (taker.qty == 0) {
        closes_->add(taker);
        return;
    }
    Order* live = pool_.acquire(taker);
    if (live == nullptr) {
        rejects_->queue(taker, RejectReason::OrderPoolFull);
        closes_->add(taker);
        return;
    }
    live->prev = nullptr;
    live->next = nullptr;
    (live->side == Side::BID ? book.bids : book.asks).insert(live->price, live);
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

void WorkerThread::match_bid(Book& book, Order& bid) {
    while (bid.qty > 0) {
        PriceLevel* level = book.asks.best_ask();
        if (level == nullptr || level->head == nullptr) {
            break;
        }

        Order* ask = level->head;
        if (ask->price > bid.price) {
            break;
        }

        const std::uint32_t fill_qty = (bid.qty < ask->qty) ? bid.qty : ask->qty;
        const std::int64_t fill_px = ask->price;

        bid.qty -= fill_qty;
        bid.filled += fill_qty;
        ask->qty -= fill_qty;
        ask->filled += fill_qty;
        level->total_qty -= fill_qty;

        // Book is made consistent first: publishing may release books_lock_.
        const std::uint64_t ask_id = ask->order_id;
        if (ask->qty == 0) {
            book.asks.remove(ask->price, ask_id);
            closes_->add(*ask);
            pool_.release(ask);
        }
        publish_trade(bid.order_id, ask_id, fill_px, fill_qty);
    }
}

void WorkerThread::match_ask(Book& book, Order& ask) {
    while (ask.qty > 0) {
        PriceLevel* level = book.bids.best_bid();
        if (level == nullptr || level->head == nullptr) {
            break;
        }

        Order* bid = level->head;
        if (bid->price < ask.price) {
            break;
        }

        const std::uint32_t fill_qty = (ask.qty < bid->qty) ? ask.qty : bid->qty;
        const std::int64_t fill_px = bid->price;

        ask.qty -= fill_qty;
        ask.filled += fill_qty;
        bid->qty -= fill_qty;
        bid->filled += fill_qty;
        level->total_qty -= fill_qty;

        // Book is made consistent first: publishing may release books_lock_.
        const std::uint64_t bid_id = bid->order_id;
        if (bid->qty == 0) {
            book.bids.remove(bid->price, bid_id);
            closes_->add(*bid);
            pool_.release(bid);
        }
        publish_trade(bid_id, ask.order_id, fill_px, fill_qty);
    }
}

void WorkerThread::publish_trade(std::uint64_t buy_id,
                                 std::uint64_t sell_id,
                                 std::int64_t px,
                                 std::uint32_t qty) {
    publish(Trade{buy_id, sell_id, px, qty, now_ns()});
}

void WorkerThread::publish_report(const Order& request, ReportKind kind, std::int64_t price, std::uint32_t filled,
                                  std::uint32_t leaves) {
    if (!request.quiet) {
        publish(Report{kind, RejectReason::UnknownOrder, request.order_id, request.symbol_id, request.source, price,
                       filled, leaves});
    }
}

void WorkerThread::refuse(const Order& request, RejectReason reason) {
    rejects_->count(reason);
    if (!request.quiet) {
        const ReportKind kind =
            request.command == CommandType::Cancel ? ReportKind::CancelRejected : ReportKind::ModifyRejected;
        publish(Report{kind, reason, request.order_id, request.symbol_id, request.source, 0, 0, 0});
    }
}

void WorkerThread::publish(const Event& event) {
    bool waited = false;
    std::size_t unread = 0;                                 // overflowed events, when last seen
    std::uint64_t popped = 0;                               // consumer pops, when last seen
    std::chrono::steady_clock::time_point stuck_since{};
    for (;;) {
        const std::size_t pending = spilling_ ? overflow_->pending.load(std::memory_order_acquire) : 0;
        spilling_ = pending > 0;
        if (!spilling_ && out_->push(event)) {
            if (waited) {
                stalled_.store(false, std::memory_order_relaxed);
            }
            return;
        }
        // Stopping: the consumer may be the thread waiting in stop(), so never block it.
        if (!running_.load(std::memory_order_acquire)) {
            spilling_ = true;
            std::lock_guard<std::mutex> lock(overflow_->mutex);
            overflow_->events.push_back(event);
            overflow_->pending.store(overflow_->events.size(), std::memory_order_release);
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
    : started_(false), workers_(), events_out_(), price_band_(price_band),
      min_price_(min_price), max_price_(max_price), tick_size_(tick_size) {
    // Books are built later, on the worker threads, where a throw would terminate the process.
    FlatPriceMap::check_range(min_price, max_price, tick_size);
    const std::size_t threads = (num_threads == 0) ? 1 : num_threads;
    workers_.reserve(threads);
    for (std::size_t i = 0; i < threads; ++i) {
        workers_.push_back(std::make_unique<WorkerThread>(min_price, max_price, tick_size, &events_out_, &rejects_, &overflow_, &closes_, 500,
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
    if (order.command == CommandType::New && order.order_id >= kIssuedIdBase) {
        rejects_.count(RejectReason::ReservedOrderId);
        if (why != nullptr) {
            *why = RejectReason::ReservedOrderId;
        }
        return false;
    }
    return admit(order, why);
}

bool MatchingEngine::admit(const Order& order, RejectReason* why) {
    const auto reject = [&](RejectReason reason) {
        rejects_.count(reason);
        if (why != nullptr) {
            *why = reason;
        }
        return false;
    };
    // Checked here because a bad price would otherwise throw on the worker thread.
    const bool priced = order.command == CommandType::New || order.command == CommandType::Modify ||
                        order.command == CommandType::Replace;
    if (priced && (order.price < min_price_ || order.price >= max_price_)) {
        return reject(RejectReason::PriceOutOfRange);
    }
    if (priced && (order.price - min_price_) % tick_size_ != 0) {
        return reject(RejectReason::PriceOffTick);
    }
    if (order.qty == 0 && (order.command == CommandType::New || order.command == CommandType::Execute)) {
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

bool MatchingEngine::cancel(std::uint64_t order_id, std::uint32_t symbol_id, std::uint32_t owner,
                            RejectReason* why) {
    Order request;
    request.command = CommandType::Cancel;
    request.order_id = order_id;
    request.symbol_id = symbol_id;
    request.source = owner;
    return route(request, why);
}

bool MatchingEngine::modify(std::uint64_t order_id, std::uint32_t symbol_id, std::int64_t price,
                            std::uint32_t total_qty, std::uint32_t owner, RejectReason* why) {
    Order request;
    request.command = CommandType::Modify;
    request.order_id = order_id;
    request.symbol_id = symbol_id;
    request.price = price;
    request.qty = total_qty;
    request.source = owner;
    return route(request, why);
}

namespace {
template <typename T>
void raise_to(std::atomic<T>& counter, T at_least) {
    T seen = counter.load(std::memory_order_relaxed);
    while (seen < at_least && !counter.compare_exchange_weak(seen, at_least, std::memory_order_relaxed)) {
    }
}
}  // namespace

bool MatchingEngine::replay(const Order& command, RejectReason* why) {
    // Only an issued New moves the id counter: a cancel may name any id at all.
    if (command.command == CommandType::New && command.order_id >= kIssuedIdBase) {
        raise_to<std::uint64_t>(next_order_id_, command.order_id + 1);
    }
    raise_to<std::uint32_t>(next_source_, command.source + 1);
    return admit(command, why);
}

bool MatchingEngine::pop_event(Event& event) {
    // Read the count first: a worker's queued events are then visible before its overflowed ones.
    const bool overflowed = overflow_.pending.load(std::memory_order_acquire) > 0;
    if (events_out_.pop(event)) {
        if (overflowed) {
            overflow_.popped.fetch_add(1, std::memory_order_relaxed);
        }
        return true;
    }
    if (!overflowed) {
        return false;
    }
    std::lock_guard<std::mutex> lock(overflow_.mutex);
    if (overflow_.events.empty()) {
        return false;
    }
    event = overflow_.events.front();
    overflow_.events.pop_front();
    overflow_.pending.store(overflow_.events.size(), std::memory_order_release);
    return true;
}

bool MatchingEngine::pop_trade(Trade& trade) {
    Event event;
    while (pop_event(event)) {
        if (const Trade* t = std::get_if<Trade>(&event)) {
            trade = *t;
            return true;
        }
        std::lock_guard<std::mutex> lock(reports_mutex_);
        if (reports_aside_.size() == RejectLog::kMaxQueued) {
            reports_aside_.pop_front();
            reports_dropped_.fetch_add(1, std::memory_order_relaxed);
        }
        reports_aside_.push_back(std::get<Report>(event));
    }
    return false;
}

bool MatchingEngine::pop_report(Report& report) {
    std::lock_guard<std::mutex> lock(reports_mutex_);
    if (reports_aside_.empty()) {
        return false;
    }
    report = reports_aside_.front();
    reports_aside_.pop_front();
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
