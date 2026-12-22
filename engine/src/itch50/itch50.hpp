#pragma once
// NASDAQ TotalView-ITCH 5.0: decoder, order book and the checks of engine/ITCH50.md.
// Layouts and page numbers are in that file. Builds the book the feed describes; matches nothing.
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <map>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace itch50 {

inline constexpr std::uint64_t kOpen = 34'200'000'000'000ULL;   // 09:30:00, ns since midnight
inline constexpr std::uint64_t kClose = 57'600'000'000'000ULL;  // 16:00:00

// Why an execute was not the first order at the best price; the first that applies, in this order.
enum Cause { kCrossPrint, kNotTrading, kNoOpeningCross, kBetterPriceCrossed, kBetterPrice, kNotFirstC, kNotFirstE, kCauses };
// Where a crossed or locked episode started.
enum Bucket { kHalted, kBeforeCross, kContinuous, kBuckets };

// 0 for a type the spec does not have.
inline std::size_t message_length(std::uint8_t type) {
    switch (type) {
        case 'S': case 'W': return 12;
        case 'D': case 'B': return 19;
        case 'Y': case 'N': return 20;
        case 'h': return 21;
        case 'X': return 23;
        case 'H': return 25;
        case 'L': return 26;
        case 'K': return 28;
        case 'E': return 31;
        case 'V': case 'J': case 'U': return 35;
        case 'A': case 'C': return 36;
        case 'R': return 39;
        case 'F': case 'Q': return 40;
        case 'P': return 44;
        case 'O': return 48;
        case 'I': return 50;
        default: return 0;
    }
}

struct Results {
    std::array<std::uint64_t, 256> count{};
    std::uint64_t unknown_type = 0, wrong_length = 0;  // either one stops the run
    // Integrity, whole day.
    std::uint64_t unknown_order = 0, duplicate_ref = 0, over_size = 0, locate_mismatch = 0, time_backwards = 0;
    // Shares, whole day. unbalanced_symbols: added != executed + cancelled + deleted + replaced + left.
    std::uint64_t shares_added = 0, shares_executed = 0, shares_cancelled = 0, shares_deleted = 0,
                  shares_replaced = 0, shares_left = 0, unbalanced_symbols = 0;
    std::uint64_t symbols = 0, live_orders = 0, peak_orders = 0;
    // 09:30-16:00. First index: 0 = E, 1 = C.
    std::uint64_t exec[2]{};
    std::uint64_t miss[2][kCauses]{};
    std::uint64_t crossed_messages[kBuckets]{}, crossed_episodes[kBuckets]{};
    std::uint64_t locked_messages[kBuckets]{}, locked_episodes[kBuckets]{};
};

class Checker {
public:
    static constexpr std::uint64_t kLoggedPerCause = 1000;

    Checker() : symbols_(65536) {}

    // Write full books of these symbols at these times (ascending): the state after the last message <= T.
    void snapshot(std::vector<std::uint64_t> times, std::vector<std::string> names, std::FILE* out) {
        times_ = std::move(times);
        names_ = std::move(names);
        snapshots_ = out;
    }
    // Optional local detail (examples of misses, every crossed/locked episode). Holds feed data: never commit it.
    void log_to(std::FILE* log) { log_ = log; }

    // One message of message_length(m[0]) bytes (read_stream checks that). False: stop, see error.
    bool apply(const std::uint8_t* m, std::string& error) {
        const std::uint8_t type = m[0];
        ++r_.count[type];
        const std::uint16_t locate = be(m + 1, 2);
        const std::uint64_t ts = be(m + 5, 6);
        if (ts < last_ts_) ++r_.time_backwards;
        last_ts_ = ts;
        while (next_time_ < times_.size() && ts > times_[next_time_]) write_snapshot(times_[next_time_++]);
        Symbol& symbol = symbols_[locate];
        switch (type) {
            case 'S':
                events_.emplace_back(static_cast<char>(m[11]), ts);
                break;
            case 'R':
                symbol.name.assign(reinterpret_cast<const char*>(m + 11), 8);
                symbol.name.erase(symbol.name.find_last_not_of(' ') + 1);
                symbol.test = m[29] == 'T';
                locates_[symbol.name] = locate;
                ++r_.symbols;
                break;
            case 'H':
                symbol.state = static_cast<char>(m[19]);
                break;
            case 'Q':
                if (m[39] == 'O') symbol.opened = true;
                break;
            case 'A':
            case 'F': {
                if (m[19] != 'B' && m[19] != 'S') return fail(error, "side is neither B nor S");
                const std::uint64_t ref = be(m + 11, 8);
                if (orders_.count(ref)) {
                    ++r_.duplicate_ref;
                    break;
                }
                add(locate, ref, static_cast<char>(m[19]), be(m + 20, 4), be(m + 32, 4));
                after_book_change(locate, ts);
                break;
            }
            case 'E':
            case 'C': {
                Order* order = find(be(m + 11, 8), locate);
                if (!order) break;
                if (ts >= kOpen && ts < kClose) check_priority(*order, type, type == 'C' && m[31] == 'N', ts);
                r_.shares_executed += reduce(*order, be(m + 19, 4), &Symbol::executed);
                after_book_change(locate, ts);
                break;
            }
            case 'X': {
                Order* order = find(be(m + 11, 8), locate);
                if (!order) break;
                r_.shares_cancelled += reduce(*order, be(m + 19, 4), &Symbol::cancelled);
                after_book_change(locate, ts);
                break;
            }
            case 'D': {
                Order* order = find(be(m + 11, 8), locate);
                if (!order) break;
                r_.shares_deleted += reduce(*order, order->shares, &Symbol::deleted);
                after_book_change(locate, ts);
                break;
            }
            case 'U': {
                Order* order = find(be(m + 11, 8), locate);
                if (!order) break;
                const std::uint64_t ref = be(m + 19, 8);
                if (ref != order->ref && orders_.count(ref)) {
                    ++r_.duplicate_ref;
                    break;
                }
                const char side = order->side;
                r_.shares_replaced += reduce(*order, order->shares, &Symbol::replaced);
                add(locate, ref, side, be(m + 27, 4), be(m + 31, 4));
                after_book_change(locate, ts);
                break;
            }
            default:
                break;  // no effect on the book: counted only
        }
        return true;
    }

    // Records a message the framing refused, so the count shows in the results.
    void refused(bool unknown) { ++(unknown ? r_.unknown_type : r_.wrong_length); }

    // Remaining snapshots, open episodes, and conservation by walking the final book.
    void finish() {
        while (next_time_ < times_.size()) write_snapshot(times_[next_time_++]);
        std::vector<std::uint64_t> left(symbols_.size());
        for (const auto& [ref, order] : orders_) left[order.locate] += order.shares;
        r_.live_orders = orders_.size();
        r_.shares_left = 0;
        r_.unbalanced_symbols = 0;
        for (std::size_t i = 0; i < symbols_.size(); ++i) {
            Symbol& s = symbols_[i];
            r_.shares_left += left[i];
            r_.unbalanced_symbols += s.added != s.executed + s.cancelled + s.deleted + s.replaced + left[i];
            if (s.quote) end_episode(s, last_ts_);
        }
    }

    const Results& results() const { return r_; }
    // System events in feed order: code and time.
    const std::vector<std::pair<char, std::uint64_t>>& events() const { return events_; }

private:
    struct Order {
        std::uint64_t ref;
        std::uint32_t shares;
        std::uint32_t price;
        std::uint16_t locate;
        char side;
        Order* prev;
        Order* next;
    };
    struct Level {
        Order* head = nullptr;
        Order* tail = nullptr;
    };
    using Side = std::map<std::uint32_t, Level>;  // by price: best bid is last, best ask is first
    struct Symbol {
        std::string name;
        Side bids, asks;
        std::uint64_t added = 0, executed = 0, cancelled = 0, deleted = 0, replaced = 0;
        std::uint64_t since = 0;
        int quote = 0;  // 0 normal, 1 locked, 2 crossed (inside the window)
        Bucket bucket = kContinuous;
        char state = 'H';  // p.8: a symbol absent from the pre-opening spin is halted
        bool opened = false, test = false;
    };

    static std::uint64_t be(const std::uint8_t* p, int bytes) {
        std::uint64_t value = 0;
        for (int i = 0; i < bytes; ++i) value = value << 8 | p[i];
        return value;
    }
    static bool fail(std::string& error, const char* what) {
        error = what;
        return false;
    }
    static Bucket bucket_of(const Symbol& s) { return s.state != 'T' ? kHalted : !s.opened ? kBeforeCross : kContinuous; }

    Order* find(std::uint64_t ref, std::uint16_t locate) {
        const auto it = orders_.find(ref);
        if (it == orders_.end()) {
            ++r_.unknown_order;
            return nullptr;
        }
        if (it->second.locate != locate) {
            ++r_.locate_mismatch;
            return nullptr;
        }
        return &it->second;
    }

    void add(std::uint16_t locate, std::uint64_t ref, char side, std::uint32_t shares, std::uint32_t price) {
        Symbol& s = symbols_[locate];
        Order& order = orders_[ref];
        order = {ref, shares, price, locate, side, nullptr, nullptr};
        Level& level = (side == 'B' ? s.bids : s.asks)[price];
        order.prev = level.tail;
        (level.tail ? level.tail->next : level.head) = &order;
        level.tail = &order;
        s.added += shares;
        r_.shares_added += shares;
        r_.peak_orders = std::max<std::uint64_t>(r_.peak_orders, orders_.size());
    }

    // Takes shares off an order, removing it at zero. Returns what was taken (less than asked only if over-size).
    std::uint64_t reduce(Order& order, std::uint32_t shares, std::uint64_t Symbol::*total) {
        Symbol& s = symbols_[order.locate];
        if (shares > order.shares) {
            ++r_.over_size;
            shares = order.shares;
        }
        order.shares -= shares;
        s.*total += shares;
        if (order.shares == 0) {
            Side& side = order.side == 'B' ? s.bids : s.asks;
            const auto level = side.find(order.price);
            (order.prev ? order.prev->next : level->second.head) = order.next;
            (order.next ? order.next->prev : level->second.tail) = order.prev;
            if (!level->second.head) side.erase(level);
            orders_.erase(order.ref);
        }
        return shares;
    }

    void check_priority(const Order& order, std::uint8_t type, bool cross_print, std::uint64_t ts) {
        Symbol& s = symbols_[order.locate];
        const int kind = type == 'C';
        ++r_.exec[kind];
        const bool bid = order.side == 'B';
        const auto& best = bid ? *s.bids.rbegin() : *s.asks.begin();
        if (best.second.head == &order) return;
        const bool crossed = !s.bids.empty() && !s.asks.empty() && s.bids.rbegin()->first > s.asks.begin()->first;
        const Cause cause = cross_print                 ? kCrossPrint
                            : s.state != 'T'            ? kNotTrading
                            : !s.opened                 ? kNoOpeningCross
                            : best.first != order.price ? (crossed ? kBetterPriceCrossed : kBetterPrice)
                            : kind                      ? kNotFirstC
                                                        : kNotFirstE;
        const std::uint64_t seen = ++r_.miss[kind][cause];
        if (log_ && seen <= kLoggedPerCause) {
            std::size_t ahead = 0;
            for (const Order* o = order.prev; o; o = o->prev) ++ahead;
            std::fprintf(log_, "miss cause=%d type=%c symbol=%s ts=%llu side=%c price=%u best=%u ahead=%zu ref=%llu head=%llu\n",
                         cause, type, s.name.c_str(), static_cast<unsigned long long>(ts), order.side, order.price,
                         best.first, ahead, static_cast<unsigned long long>(order.ref),
                         static_cast<unsigned long long>(best.second.head->ref));
        }
    }

    void end_episode(const Symbol& s, std::uint64_t ts) {
        if (log_)
            std::fprintf(log_, "episode %s bucket=%d symbol=%s test=%d start=%llu end=%llu\n",
                         s.quote == 2 ? "crossed" : "locked", s.bucket, s.name.c_str(), s.test,
                         static_cast<unsigned long long>(s.since), static_cast<unsigned long long>(ts));
    }

    void after_book_change(std::uint16_t locate, std::uint64_t ts) {
        if (ts < kOpen || ts >= kClose) return;
        Symbol& s = symbols_[locate];
        int quote = 0;
        if (!s.bids.empty() && !s.asks.empty()) {
            const std::uint32_t bid = s.bids.rbegin()->first, ask = s.asks.begin()->first;
            quote = bid > ask ? 2 : bid == ask ? 1 : 0;
        }
        const bool entered = quote != s.quote;
        if (entered) {
            if (s.quote) end_episode(s, ts);
            s.quote = quote;
            s.since = ts;
            s.bucket = bucket_of(s);
        }
        if (quote == 2) {
            ++r_.crossed_messages[bucket_of(s)];
            r_.crossed_episodes[s.bucket] += entered;
        } else if (quote == 1) {
            ++r_.locked_messages[bucket_of(s)];
            r_.locked_episodes[s.bucket] += entered;
        }
    }

    // "HH:MM:SS SYMBOL B|S price reference shares", bids then asks, best price first, queue order.
    void write_snapshot(std::uint64_t t) {
        const unsigned seconds = static_cast<unsigned>(t / 1'000'000'000);
        for (const std::string& name : names_) {
            const auto found = locates_.find(name);
            if (found == locates_.end()) continue;
            const Symbol& s = symbols_[found->second];
            auto level = [&](char side, std::uint32_t price, const Level& l) {
                for (const Order* o = l.head; o; o = o->next)
                    std::fprintf(snapshots_, "%02u:%02u:%02u %s %c %u %llu %u\n", seconds / 3600, seconds / 60 % 60,
                                 seconds % 60, name.c_str(), side, price, static_cast<unsigned long long>(o->ref),
                                 o->shares);
            };
            for (auto it = s.bids.rbegin(); it != s.bids.rend(); ++it) level('B', it->first, it->second);
            for (const auto& [price, l] : s.asks) level('S', price, l);
        }
    }

    std::vector<Symbol> symbols_;                     // by stock locate
    std::unordered_map<std::uint64_t, Order> orders_;  // live orders only; nodes do not move
    std::unordered_map<std::string, std::uint16_t> locates_;
    std::vector<std::pair<char, std::uint64_t>> events_;
    std::vector<std::uint64_t> times_;
    std::vector<std::string> names_;
    std::size_t next_time_ = 0;
    std::uint64_t last_ts_ = 0;
    std::FILE* snapshots_ = nullptr;
    std::FILE* log_ = nullptr;
    Results r_;
};

// Reads a BinaryFILE stream to its end marker. False, with the reason and message number, on anything else.
inline bool read_stream(std::FILE* in, Checker& checker, std::string& error) {
    std::uint8_t message[64];  // the longest message is 50
    std::uint64_t index = 0;
    auto fail = [&](const std::string& what) {
        error = what + " (message " + std::to_string(index) + ")";
        return false;
    };
    for (;; ++index) {
        std::uint8_t prefix[2];
        const std::size_t got = std::fread(prefix, 1, 2, in);
        if (got == 0) return fail("incomplete: no end marker");
        if (got == 1) return fail("truncated length prefix");
        const std::size_t length = prefix[0] << 8 | prefix[1];
        if (length == 0) return std::fgetc(in) == EOF ? true : fail("data after the end marker");
        if (std::fread(message, 1, 1, in) != 1) return fail("truncated message");
        const std::size_t expected = message_length(message[0]);
        if (expected == 0) {
            checker.refused(true);
            return fail("unknown message type " + std::to_string(message[0]));
        }
        if (length != expected) {
            checker.refused(false);
            return fail(std::string("wrong length ") + std::to_string(length) + " for type " +
                        static_cast<char>(message[0]));
        }
        if (std::fread(message + 1, 1, length - 1, in) != length - 1) return fail("truncated message");
        std::string why;
        if (!checker.apply(message, why)) return fail(why);
    }
}

}  // namespace itch50
