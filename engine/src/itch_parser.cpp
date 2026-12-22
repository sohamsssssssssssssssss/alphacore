#include "itch_parser.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <fstream>
#include <vector>

#include "engine.hpp"
#include "flat_price_map.hpp"

namespace itch {
namespace {

inline std::uint32_t read_be_u32(const std::uint8_t* p) {
    return (static_cast<std::uint32_t>(p[0]) << 24u) |
           (static_cast<std::uint32_t>(p[1]) << 16u) |
           (static_cast<std::uint32_t>(p[2]) << 8u) |
           static_cast<std::uint32_t>(p[3]);
}

inline std::uint64_t read_be_u64(const std::uint8_t* p) {
    return (static_cast<std::uint64_t>(p[0]) << 56u) |
           (static_cast<std::uint64_t>(p[1]) << 48u) |
           (static_cast<std::uint64_t>(p[2]) << 40u) |
           (static_cast<std::uint64_t>(p[3]) << 32u) |
           (static_cast<std::uint64_t>(p[4]) << 24u) |
           (static_cast<std::uint64_t>(p[5]) << 16u) |
           (static_cast<std::uint64_t>(p[6]) << 8u) |
           static_cast<std::uint64_t>(p[7]);
}

}  // namespace

std::size_t ItchParser::parse(const std::uint8_t* buf, std::size_t len, MessageHandler& handler) const {
    if (buf == nullptr || len == 0) {
        return 0;
    }

    std::size_t off = 0;
    while (off < len) {
        const char type = static_cast<char>(buf[off]);
        std::size_t msg_size = 0;

        switch (type) {
            case 'A': msg_size = kAddSize; break;
            case 'M': msg_size = kModifySize; break;
            case 'D': msg_size = kDeleteSize; break;
            case 'T': msg_size = kTradeSize; break;
            default: return off;
        }

        if (len - off < msg_size) {
            return off;
        }

        const std::uint8_t* p = buf + off + 1;
        if (type == 'A') {
            AddMessage msg{};
            msg.order_id = read_be_u64(p);
            msg.timestamp_ns = read_be_u64(p + 8);
            msg.symbol_id = read_be_u32(p + 16);
            msg.side = static_cast<char>(p[20]);
            msg.price = static_cast<std::int64_t>(read_be_u64(p + 21));
            msg.qty = read_be_u32(p + 29);
            handler.on_add(msg);
        } else if (type == 'M') {
            ModifyMessage msg{};
            msg.order_id = read_be_u64(p);
            msg.timestamp_ns = read_be_u64(p + 8);
            msg.new_qty = read_be_u32(p + 16);
            msg.new_price = static_cast<std::int64_t>(read_be_u64(p + 20));
            handler.on_modify(msg);
        } else if (type == 'D') {
            DeleteMessage msg{};
            msg.order_id = read_be_u64(p);
            msg.timestamp_ns = read_be_u64(p + 8);
            handler.on_delete(msg);
        } else {
            TradeMessage msg{};
            msg.buy_order_id = read_be_u64(p);
            msg.sell_order_id = read_be_u64(p + 8);
            msg.timestamp_ns = read_be_u64(p + 16);
            msg.price = static_cast<std::int64_t>(read_be_u64(p + 24));
            msg.qty = read_be_u32(p + 32);
            handler.on_trade(msg);
        }

        off += msg_size;
    }

    return off;
}

class ItchReplayer::EngineHandler final : public MessageHandler {
public:
    explicit EngineHandler(ItchReplayer& replayer) : replayer_(replayer) {}

    void on_add(const AddMessage& msg) override {
        const Side side = (msg.side == 'S') ? Side::ASK : Side::BID;
        Order order(msg.order_id, msg.price, msg.qty, side, msg.symbol_id);
        order.source = replayer_.source_;
        order.tracked = true;
        if (send(order)) {
            const auto [first, last] = replayer_.live_.equal_range(msg.order_id);
            const auto it =
                std::find_if(first, last, [&](const auto& e) { return e.second.symbol_id == msg.symbol_id; });
            if (it == last) {
                replayer_.live_.emplace(msg.order_id, Live{msg.symbol_id, 1, false});
            } else {
                ++it->second.orders;
                it->second.deleted = false;
            }
        }
        replayer_.collect_closed();
        ++count_;
    }

    // new_qty is read as the new open quantity; the format does not say.
    void on_modify(const ModifyMessage& msg) override {
        request(msg.order_id, msg.new_qty == 0 ? CommandType::Cancel : CommandType::Replace, msg.new_price,
                msg.new_qty);
        ++count_;
    }

    void on_delete(const DeleteMessage& msg) override {
        if (request(msg.order_id, CommandType::Cancel, 0, 0)) {  // else kept as it was, to be retried
            const auto [first, last] = replayer_.live_.equal_range(msg.order_id);
            for (auto it = first; it != last; ++it) {
                it->second.deleted = true;
            }
            replayer_.recent_.erase(msg.order_id);  // closed before this D was seen
        }
        ++count_;
    }

    // With both sides added here the engine has already matched them; only a one-sided execution is news.
    void on_trade(const TradeMessage& msg) override {
        const bool buy = added(msg.buy_order_id);
        const bool sell = added(msg.sell_order_id);
        if (buy != sell) {
            request(buy ? msg.buy_order_id : msg.sell_order_id, CommandType::Execute, 0, msg.qty);
        }
        ++count_;
    }

    std::size_t count() const { return count_; }
    std::size_t rejected() const { return rejected_; }

private:
    bool send(const Order& order) {
        if (replayer_.engine_.route(order)) {
            return true;
        }
        ++rejected_;
        return false;
    }

    // Added here, and not deleted since.
    bool added(std::uint64_t order_id) const {
        const auto [first, last] = replayer_.live_.equal_range(order_id);
        return replayer_.recent_.count(order_id) != 0 ||
               std::any_of(first, last, [](const auto& e) { return !e.second.deleted; });
    }

    // Nothing is sent for an id this replayer did not add. False if the engine refused to queue it.
    bool request(std::uint64_t order_id, CommandType type, std::int64_t price, std::uint32_t qty) {
        const auto [first, last] = replayer_.live_.equal_range(order_id);
        bool sent = true;
        for (auto it = first; it != last; ++it) {
            Order order;
            order.command = type;
            order.order_id = order_id;
            order.symbol_id = it->second.symbol_id;
            order.price = price;
            order.qty = qty;
            order.source = replayer_.source_;
            order.quiet = true;  // a replay has nobody waiting for reports
            sent = send(order) && sent;
        }
        return sent;
    }

    ItchReplayer& replayer_;
    std::size_t count_{0};
    std::size_t rejected_{0};
};

ItchReplayer::ItchReplayer(MatchingEngine& engine) : engine_(engine), source_(engine.new_source()) {
    engine_.track_closes(source_);
}

ItchReplayer::~ItchReplayer() {
    engine_.forget_closes(source_);
}

void ItchReplayer::collect_closed() {
    for (const auto& [order_id, symbol_id] : engine_.take_closed(source_)) {
        const auto [first, last] = live_.equal_range(order_id);
        const auto it =
            std::find_if(first, last, [&, symbol = symbol_id](const auto& e) { return e.second.symbol_id == symbol; });
        if (it == last || --it->second.orders > 0) {
            continue;
        }
        if (!it->second.deleted) {
            recent_.insert(order_id);
            recent_order_.push_back(order_id);
            if (recent_order_.size() > kRecentClosed) {
                if (const auto old = recent_.find(recent_order_.front()); old != recent_.end()) {  // a D drops ids
                    recent_.erase(old);
                }
                recent_order_.pop_front();
            }
        }
        live_.erase(it);
    }
}

bool ItchReplayer::replay_file(const std::string& path, std::size_t chunk_size) {
    return replay_file_count(path, chunk_size) > 0;
}

std::size_t ItchReplayer::replay_file_count(const std::string& path, std::size_t chunk_size) {
    if (chunk_size < ItchParser::kTradeSize) {
        chunk_size = ItchParser::kTradeSize;
    }

    std::ifstream in(path, std::ios::binary);
    if (!in) {
        return false;
    }

    ItchParser parser;
    EngineHandler handler(*this);
    rejected_ = 0;

    std::vector<std::uint8_t> buf(chunk_size + ItchParser::kTradeSize);
    std::size_t carry = 0;
    while (in) {
        in.read(reinterpret_cast<char*>(buf.data() + carry),
                static_cast<std::streamsize>(chunk_size));
        const std::streamsize got = in.gcount();
        if (got <= 0) {
            break;
        }

        const std::size_t total = carry + static_cast<std::size_t>(got);
        const std::size_t consumed = parser.parse(buf.data(), total, handler);
        rejected_ = handler.rejected();
        carry = total - consumed;
        // A truncated message is shorter than the largest one; more means an unknown type byte,
        // and carrying it would overflow buf on the next read.
        if (carry >= ItchParser::kTradeSize) {
            return 0;
        }
        if (carry > 0) {
            std::copy(buf.begin() + static_cast<std::ptrdiff_t>(consumed),
                      buf.begin() + static_cast<std::ptrdiff_t>(total),
                      buf.begin());
        }
    }

    collect_closed();
    if (carry != 0) {
        return 0;
    }
    return handler.count();
}

}  // namespace itch
