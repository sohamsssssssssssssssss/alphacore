#pragma once

#include <cstddef>
#include <cstdint>
#include <deque>
#include <string>
#include <unordered_map>
#include <unordered_set>

class MatchingEngine;

namespace itch {

struct AddMessage {
    std::uint64_t order_id;
    std::uint64_t timestamp_ns;
    std::uint32_t symbol_id;
    char side;
    std::int64_t price;
    std::uint32_t qty;
};

struct ModifyMessage {
    std::uint64_t order_id;
    std::uint64_t timestamp_ns;
    std::uint32_t new_qty;
    std::int64_t new_price;
};

struct DeleteMessage {
    std::uint64_t order_id;
    std::uint64_t timestamp_ns;
};

struct TradeMessage {
    std::uint64_t buy_order_id;
    std::uint64_t sell_order_id;
    std::uint64_t timestamp_ns;
    std::int64_t price;
    std::uint32_t qty;
};

class MessageHandler {
public:
    virtual ~MessageHandler() = default;

    virtual void on_add(const AddMessage& msg) = 0;
    virtual void on_modify(const ModifyMessage& msg) = 0;
    virtual void on_delete(const DeleteMessage& msg) = 0;
    virtual void on_trade(const TradeMessage& msg) = 0;
};

class ItchParser {
public:
    static constexpr std::size_t kAddSize = 34;
    static constexpr std::size_t kModifySize = 29;
    static constexpr std::size_t kDeleteSize = 17;
    static constexpr std::size_t kTradeSize = 37;

    std::size_t parse(const std::uint8_t* buf, std::size_t len, MessageHandler& handler) const;
};

class ItchReplayer {
public:
    // A closed order's id is still known until this many later ones have closed: an executed message for an
    // execution the engine matched itself can follow it, and must still be recognised.
    static constexpr std::size_t kRecentClosed = 65536;

    explicit ItchReplayer(MatchingEngine& engine);
    ~ItchReplayer();

    bool replay_file(const std::string& path, std::size_t chunk_size = (1u << 20));
    std::size_t replay_file_count(const std::string& path, std::size_t chunk_size = (1u << 20));
    // Adds the engine refused outright during the last replay. Rejects found on a worker thread are not
    // included: see MatchingEngine::pop_reject().
    std::size_t rejected() const { return rejected_; }
    // Order ids it is holding for later M, D and T messages.
    std::size_t tracked() const { return live_.size() + recent_.size(); }

private:
    class EngineHandler;
    // One entry per (id, symbol) with an order still in the engine.
    struct Live {
        std::uint32_t symbol_id;
        std::uint32_t orders;  // New commands sent and not yet closed: more than one after the feed reuses an id
        bool deleted;          // a D has been sent for it
    };
    void collect_closed();

    MatchingEngine& engine_;
    std::size_t rejected_{0};
    std::uint32_t source_;  // owner of the orders this replayer adds
    // Modify, delete and executed messages name no symbol: order id -> symbol, for the orders added here.
    // More than one symbol only if the feed reused a live id; the request then goes to each.
    std::unordered_multimap<std::uint64_t, Live> live_;
    std::unordered_multiset<std::uint64_t> recent_;  // ids that closed without a D
    std::deque<std::uint64_t> recent_order_;         // recent_, oldest first
};

}  // namespace itch
