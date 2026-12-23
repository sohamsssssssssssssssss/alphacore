#pragma once

#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <deque>
#include <memory>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <variant>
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

enum class RejectReason : std::uint8_t {
    PriceOutOfRange,
    PriceOffTick,
    ZeroQty,
    DuplicateOrderId,
    BookLimit,
    OrderPoolFull,
    SafetyCheck,
    QueueFull,
    EngineStopping,
    UnknownOrder,
    NotOwner,
    ReservedOrderId,
    Count,
};

inline const char* to_string(RejectReason reason) {
    static constexpr const char* kNames[] = {"price out of range", "price off tick", "zero quantity",
                                             "duplicate order id", "book limit",     "order pool full",
                                             "safety check",       "queue full",
                                             "engine stopping",    "unknown or closed order",
                                             "not the owner",
                                             "reserved order id"};
    return kNames[static_cast<std::size_t>(reason)];
}

struct Reject {
    std::uint64_t order_id;
    std::uint32_t symbol_id;
    std::uint32_t source;  // Order::source of the rejected order
    RejectReason reason;
};

enum class ReportKind : std::uint8_t { Cancelled, Replaced, CancelRejected, ModifyRejected };

// The answer to a cancel or modify.
struct Report {
    ReportKind kind;
    RejectReason reason;  // for the two rejects
    std::uint64_t order_id;
    std::uint32_t symbol_id;
    std::uint32_t source;  // of the request
    std::int64_t price;    // resting price (Cancelled) or new price (Replaced)
    std::uint32_t filled;  // cumulative
    std::uint32_t leaves;  // quantity removed (Cancelled) or now open (Replaced)
};

// Trades and reports, in the order each worker produced them.
using Event = std::variant<Trade, Report>;

// Rejects counted by reason. Those found on a worker are also queued for pop_reject(); the queue is bounded,
// and a full one drops the oldest entry rather than block the worker. The mutex is only taken for rejects.
class RejectLog {
public:
    static constexpr std::size_t kMaxQueued = 65536;

    void count(RejectReason reason) {
        counts_[static_cast<std::size_t>(reason)].fetch_add(1, std::memory_order_relaxed);
    }
    void queue(const Order& order, RejectReason reason) {
        count(reason);
        std::lock_guard<std::mutex> lock(mutex_);
        if (queued_.size() == kMaxQueued) {
            queued_.pop_front();
            dropped_.fetch_add(1, std::memory_order_relaxed);
        }
        queued_.push_back({order.order_id, order.symbol_id, order.source, reason});
        pending_.store(queued_.size(), std::memory_order_release);
    }
    bool pop(Reject& out) {
        if (pending_.load(std::memory_order_acquire) == 0) {
            return false;
        }
        std::lock_guard<std::mutex> lock(mutex_);
        if (queued_.empty()) {
            return false;
        }
        out = queued_.front();
        queued_.pop_front();
        pending_.store(queued_.size(), std::memory_order_release);
        return true;
    }
    std::uint64_t counted(RejectReason reason) const {
        return counts_[static_cast<std::size_t>(reason)].load(std::memory_order_relaxed);
    }
    std::uint64_t dropped() const { return dropped_.load(std::memory_order_relaxed); }

private:
    std::array<std::atomic<std::uint64_t>, static_cast<std::size_t>(RejectReason::Count)> counts_{};
    std::atomic<std::uint64_t> dropped_{0};
    std::atomic<std::size_t> pending_{0};
    std::mutex mutex_;
    std::deque<Reject> queued_;
};

// Tells a source that one of its tracked New orders has left the engine: filled, cancelled or rejected.
// Every such order is reported exactly once. The mutex is only taken for tracked orders.
class CloseLog {
public:
    using Closed = std::vector<std::pair<std::uint64_t, std::uint32_t>>;  // order id, symbol id

    void open(std::uint32_t source) {
        std::lock_guard<std::mutex> lock(mutex_);
        closed_[source];
    }
    void forget(std::uint32_t source) {
        std::lock_guard<std::mutex> lock(mutex_);
        closed_.erase(source);
    }
    void add(const Order& order) {
        if (!order.tracked) {
            return;
        }
        std::lock_guard<std::mutex> lock(mutex_);
        const auto it = closed_.find(order.source);
        if (it != closed_.end()) {
            it->second.emplace_back(order.order_id, order.symbol_id);
        }
    }
    Closed take(std::uint32_t source) {
        std::lock_guard<std::mutex> lock(mutex_);
        Closed out;
        const auto it = closed_.find(source);
        if (it != closed_.end()) {
            out.swap(it->second);
        }
        return out;
    }

private:
    std::mutex mutex_;
    std::unordered_map<std::uint32_t, Closed> closed_;
};

// Events a stopping worker could not fit in the output queue; pop_event() returns them after the queued ones.
// While any are left after a restart, workers wait instead of queueing newer trades ahead of them.
struct TradeOverflow {
    std::mutex mutex;
    std::deque<Event> events;
    std::atomic<std::size_t> pending{0};  // events.size(), readable without the mutex
    std::atomic<std::uint64_t> popped{0};  // pops made while trades were set aside: the consumer is alive
};

// FIFO lock: whoever asks first gets it next, so neither side of a hand-off can be starved.
class TicketMutex {
public:
    void lock() {
        const std::uint32_t ticket = next_.fetch_add(1, std::memory_order_relaxed);
        for (auto s = serving_.load(std::memory_order_acquire); s != ticket;
             s = serving_.load(std::memory_order_acquire)) {
            serving_.wait(s, std::memory_order_acquire);
        }
    }
    void unlock() {
        serving_.fetch_add(1, std::memory_order_release);
        serving_.notify_all();
    }

private:
    std::atomic<std::uint32_t> next_{0};
    std::atomic<std::uint32_t> serving_{0};
};

class Sequencer;

class WorkerThread {
    friend class Sequencer;  // reads the configuration

public:
    WorkerThread(std::int64_t min_price, std::int64_t max_price, std::int64_t tick_size,
                 MpscQueue<Event, (1u << 20)>* out,
                 RejectLog* rejects,
                 TradeOverflow* overflow,
                 CloseLog* closes,
                 std::int64_t price_band_center = 0,
                 std::int64_t price_band_half_width = 0,
                 std::size_t max_books = 16384);
    ~WorkerThread();

    WorkerThread(const WorkerThread&) = delete;
    WorkerThread& operator=(const WorkerThread&) = delete;

    bool enqueue(const Order& order);
    // True while no trade has left this worker for kStallLimit because nobody is popping them.
    bool stalled() const { return stalled_.load(std::memory_order_relaxed); }
    void start();
    void request_stop();
    void join();

    // Appends one snapshot per symbol this worker has a book for.
    void snapshot(std::vector<BookSnapshot>& out) const;

private:
    struct Book {
        Book(std::int64_t min_price, std::int64_t max_price, std::int64_t tick_size, OrderIndex* index,
             ChunkPool* chunks)
            : bids(min_price, max_price, tick_size, false, index, chunks),
              asks(min_price, max_price, tick_size, false, index, chunks) {}
        FlatPriceMap bids;
        FlatPriceMap asks;
    };

    void run();
    void handle_order(const Order& incoming);
    void handle_request(const Order& request);
    Book* find_or_create_book(std::uint32_t symbol_id);
    void note_emptiness(const Book& book, std::uint32_t symbol_id);
    void match_and_rest(Book& book, Order& taker);
    void match_bid(Book& book, Order& bid);
    void match_ask(Book& book, Order& ask);
    void publish_trade(std::uint64_t buy_id, std::uint64_t sell_id, std::int64_t px, std::uint32_t qty);
    void publish_report(const Order& request, ReportKind kind, std::int64_t price, std::uint32_t filled,
                        std::uint32_t leaves);
    void refuse(const Order& request, RejectReason reason);
    void publish(const Event& event);

#ifdef ALPHACORE_FAULT_INJECT
    bool check_order_safety(Book& book, const Order& incoming);
#endif

    static constexpr std::chrono::seconds kStallLimit{1};

    std::atomic<bool> running_;
    std::atomic<bool> stalled_{false};
    std::thread thread_;

    MpscQueue<Order, 65536> in_queue_;
    const std::int64_t min_price_;
    const std::int64_t max_price_;
    const std::int64_t tick_size_;
    OrderIndex order_index_;  // shared by all books: one lookup finds any live id
    ChunkPool chunk_pool_;    // shared too; chunks in use or pooled never exceed the order pool's size
    std::unordered_map<std::uint32_t, std::unique_ptr<Book>> books_;
    std::unordered_set<std::uint32_t> empty_books_;  // symbols whose book holds no order: reusable at the cap
    const std::size_t max_books_;

    // Held by the worker while it changes books_, released while it waits for room in the trade queue.
    // snapshot_gate_ lets one snapshot at a time queue for books_mutex_, so the worker gets a batch between any two.
    mutable std::mutex snapshot_gate_;
    mutable TicketMutex books_mutex_;
    std::unique_lock<TicketMutex> books_lock_{books_mutex_, std::defer_lock};  // worker thread only
    Pool<Order, 100000> pool_;
    MpscQueue<Event, (1u << 20)>* out_;
    RejectLog* rejects_;
    TradeOverflow* overflow_;
    CloseLog* closes_;
    bool spilling_{false};  // set while overflowed trades are ahead of this worker's next one

#ifdef ALPHACORE_FAULT_INJECT
    std::int64_t price_band_center_;
    std::int64_t price_band_half_width_;
#endif
};

// Memory is bounded per worker, whatever is sent:
//   resting orders   at most 100,000 (the order pool); more are rejected with OrderPoolFull
//   price levels     one 6 KiB chunk per 256 prices with a resting order, so at most 100,000 chunks
//                    (about 700 MiB measured with every order in a chunk of its own). Chunks are kept for reuse.
//   books            at most max_books_per_worker, under 1 KiB each when empty; more are rejected with BookLimit
//   order id index   at most 128 MiB for ids below 2^24, plus one hash entry per live larger id
//   input queue      65,536 commands
//   request rejects  counted only; their reports share the event queue
// Per engine: the event queue (2^20 trades or reports, 56 MiB), up to 65,536 queued rejects and as many reports set
// aside by pop_trade(), and any events stop() had to set aside.
// The price range itself costs nothing.
class MatchingEngine {
public:
    explicit MatchingEngine(std::size_t num_threads = std::thread::hardware_concurrency(),
                            std::int64_t min_price = 1,
                            // Exclusive. In ITCH units (1/10000 dollar) the default takes $0.0001 to $10,000;
                            // dearer stocks need a wider range (at most 2^28 ticks) or a coarser tick.
                            // Unused prices cost nothing.
                            std::int64_t max_price = 100'000'001,
                            std::int64_t tick_size = 1,
                            std::int64_t price_band = 0,
                            // Symbols per worker. At the cap a new symbol takes over an empty book, else is rejected.
                            std::size_t max_books_per_worker = 16384);
    ~MatchingEngine();

    MatchingEngine(const MatchingEngine&) = delete;
    MatchingEngine& operator=(const MatchingEngine&) = delete;

    void start();
    void stop();
    // False means rejected and not queued, with the reason in *why. True means queued: a worker can still
    // reject it (duplicate id, book limit, full pool), which pop_reject() reports.
    // A full input queue blocks, as back-pressure, unless it cannot clear: the engine is not running, or the
    // worker's trades have gone unpopped for a second. Then this returns false with QueueFull.
    bool route(const Order& order, RejectReason* why = nullptr);
    bool pop_reject(Reject& reject) { return rejects_.pop(reject); }
    std::uint64_t reject_count(RejectReason reason) const { return rejects_.counted(reason); }
    // All rejects so far, from route() and from workers.
    std::uint64_t rejected_orders() const;
    // Worker-side rejects that fell off the full queue before anyone popped them (still counted).
    std::uint64_t rejects_dropped() const { return rejects_.dropped(); }
    // A tag for Order::source, so that a submitter can pick its own rejects out of pop_reject().
    std::uint32_t new_source() { return next_source_.fetch_add(1, std::memory_order_relaxed); }
    // Unique for this engine's lifetime, so ids survive a gateway restart. Issued ids start at kIssuedIdBase,
    // and route() refuses a New with an id from there up, so a caller's own ids cannot collide with them.
    // Only the gateway and replay() add orders under issued ids.
    static constexpr std::uint64_t kIssuedIdBase = 1ull << 63;
    std::uint64_t new_order_id() { return next_order_id_.fetch_add(1, std::memory_order_relaxed); }

    // For a source that must forget closed orders: call track_closes(), set Order::tracked on its New orders,
    // and take_closed() regularly (the list grows until taken). forget_closes() before the source goes away.
    void track_closes(std::uint32_t source) { closes_.open(source); }
    void forget_closes(std::uint32_t source) { closes_.forget(source); }
    CloseLog::Closed take_closed(std::uint32_t source) { return closes_.take(source); }

    // Cancel / modify, on the same worker queue as adds. owner is Order::source of the resting order; see
    // CANCEL_MODIFY_SPEC.md. The answer arrives as a Report. False: refused before queueing.
    bool cancel(std::uint64_t order_id, std::uint32_t symbol_id, std::uint32_t owner = 0,
                RejectReason* why = nullptr);
    bool modify(std::uint64_t order_id, std::uint32_t symbol_id, std::int64_t price, std::uint32_t total_qty,
                std::uint32_t owner = 0, RejectReason* why = nullptr);
    // route() for a journaled or replicated command: also moves the id and owner counters past the command's.
    bool replay(const Order& command, RejectReason* why = nullptr);

    bool pop_event(Event& event);
    // Only trades; reports met on the way are kept for pop_report() (the oldest dropped past 65,536).
    bool pop_trade(Trade& trade);
    bool pop_report(Report& report);
    std::uint64_t reports_dropped() const { return reports_dropped_.load(std::memory_order_relaxed); }
    std::vector<BookSnapshot> snapshot_all() const;

private:
    friend class Gateway;
    friend class Sequencer;  // the configuration and the counters
    // route() without the reserved-id check.
    bool admit(const Order& order, RejectReason* why);
    std::size_t route_worker(std::uint32_t symbol_id) const;

    std::atomic<bool> started_;
    std::atomic<bool> stopping_{false};
    std::mutex lifecycle_;  // start() and stop() may be called from different threads
    TradeOverflow overflow_;
    std::vector<std::unique_ptr<WorkerThread>> workers_;
    MpscQueue<Event, (1u << 20)> events_out_;
    std::mutex reports_mutex_;
    std::deque<Report> reports_aside_;  // set aside by pop_trade()
    std::int64_t price_band_;
    const std::int64_t min_price_;
    const std::int64_t max_price_;
    const std::int64_t tick_size_;
    RejectLog rejects_;
    CloseLog closes_;  // workers_ point at it
    std::atomic<std::uint64_t> reports_dropped_{0};
    std::atomic<std::uint32_t> next_source_{1};
    std::atomic<std::uint64_t> next_order_id_{kIssuedIdBase};
};
