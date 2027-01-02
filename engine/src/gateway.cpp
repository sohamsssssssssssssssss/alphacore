#include "gateway.hpp"

#include "sequencer.hpp"

#include <charconv>
#include <chrono>
#include <cstring>
#include <deque>
#include <memory>
#include <stdexcept>
#include <string>
#include <thread>
#include <cstdio>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#ifdef __linux__
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <sys/epoll.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

Gateway::Gateway(MatchingEngine& engine, std::uint16_t port, std::int64_t units_per_currency,
                 bool cancel_on_disconnect, Sequencer* journal)
    : engine_(engine), port_(port), units_per_currency_(units_per_currency),
      cancel_on_disconnect_(cancel_on_disconnect), journal_(journal), running_(false), thread_() {}

Gateway::~Gateway() {
    stop();
}

void Gateway::start() {
    std::int64_t power = 1;
    while (power < units_per_currency_ && power < 1'000'000'000) {
        power *= 10;
    }
    if (power != units_per_currency_) {
        throw std::invalid_argument("Gateway needs units_per_currency: a power of ten from 1 to 10^9");
    }
    bool expected = false;
    if (!running_.compare_exchange_strong(expected, true, std::memory_order_acq_rel)) {
        return;
    }
    // Recovered orders of connections that died with the last process go before any client is accepted.
    if (journal_ != nullptr && cancel_on_disconnect_) {
        const auto discard = [this] {
            Event event;
            while (engine_.pop_event(event)) {
            }
        };
        if (!journal_->cancel_issued_orders(discard)) {
            running_.store(false, std::memory_order_release);
            throw std::runtime_error("Gateway could not journal the cancels of recovered orders");
        }
    }
    thread_ = std::thread(&Gateway::run, this);
}

void Gateway::stop() {
    bool expected = true;
    if (!running_.compare_exchange_strong(expected, false, std::memory_order_acq_rel)) {
        return;
    }
    if (thread_.joinable()) {
        thread_.join();
    }
}

#ifdef __linux__
namespace {

struct ConnState {
    int fd;
    std::uint64_t session;  // never reused, unlike fd
    std::string buffer;
    // ClOrdIDs in use on this connection -> engine order id. A client can only name orders listed here.
    std::unordered_map<std::string, std::uint64_t> names;
    std::string out;       // replies; [sent, end) is still waiting for the socket
    std::size_t sent{0};
    bool want_write{false};
};

// Replaces one order takes, accepted and waiting together. Each adds a ClOrdID that is held until the order
// closes, so this bounds them.
constexpr std::uint32_t kMaxReplaces = 1000;

struct OrderMeta {
    int fd;
    std::uint64_t session;
    std::string cl_ord_id;  // the latest acknowledged one
    Side side;
    std::uint32_t symbol_id;
    std::uint32_t leaves_qty;
    std::uint32_t filled;
    std::vector<std::string> names;  // every ClOrdID that refers to this order
    std::uint32_t replaces{0};  // accepted or waiting for the engine
};

// A cancel or replace the engine has not answered yet. It answers each order's requests in turn, and can do
// so after the order has closed, so these are kept apart from OrderMeta.
struct Request {
    int fd;
    std::uint64_t session;
    std::string cl_ord_id;
    std::string orig_cl_ord_id;
    Side side;
    bool replace;
};

bool set_nonblocking(int fd) {
    const int flags = fcntl(fd, F_GETFL, 0);
    if (flags < 0) {
        return false;
    }
    return fcntl(fd, F_SETFL, flags | O_NONBLOCK) == 0;
}

std::vector<std::string> split_fix_fields(const std::string& msg) {
    std::vector<std::string> fields;
    std::size_t start = 0;
    while (start < msg.size()) {
        const std::size_t pos = msg.find('\x01', start);
        if (pos == std::string::npos) {
            break;
        }
        if (pos > start) {
            fields.push_back(msg.substr(start, pos - start));
        }
        start = pos + 1;
    }
    return fields;
}

// Whole field must be an integer that fits T; `out` is untouched otherwise.
template <typename T>
bool parse_int(const std::string& val, T& out) {
    const char* end = val.data() + val.size();
    const auto [ptr, ec] = std::from_chars(val.data(), end, out);
    return ec == std::errc() && ptr == end;
}

// A FIX decimal in currency, as engine price units. Exact: never rounds or truncates.
// Returns null, or the reason it cannot be taken.
const char* parse_price(const std::string& val, std::int64_t units, std::int64_t& out) {
    const auto point = val.find('.');
    std::int64_t whole = 0;
    if (!parse_int(val.substr(0, point), whole)) {
        return "invalid price";
    }
    std::int64_t fraction = 0;
    if (point != std::string::npos) {
        const std::string digits = val.substr(point + 1);
        if (digits.find_first_not_of("0123456789") != std::string::npos) {
            return "invalid price";
        }
        std::size_t used = 0;
        for (std::int64_t place = units / 10; place > 0; place /= 10, ++used) {
            if (used < digits.size()) {
                fraction += (digits[used] - '0') * place;
            }
        }
        if (used < digits.size() && digits.find_first_not_of('0', used) != std::string::npos) {
            return "price is not a whole number of engine units";
        }
    }
    std::int64_t scaled = 0;
    if (__builtin_mul_overflow(whole, units, &scaled) ||
        __builtin_add_overflow(scaled, val[0] == '-' ? -fraction : fraction, &out)) {
        return "invalid price";
    }
    return nullptr;
}

std::string format_price(std::int64_t px, std::int64_t units) {
    if (units == 1) {
        return std::to_string(px);
    }
    const auto magnitude = px < 0 ? 0 - static_cast<std::uint64_t>(px) : static_cast<std::uint64_t>(px);
    const auto divisor = static_cast<std::uint64_t>(units);
    // units + remainder is "1" followed by the zero-padded fraction.
    return (px < 0 ? "-" : "") + std::to_string(magnitude / divisor) + "." +
           std::to_string(divisor + magnitude % divisor).substr(1);
}

struct Message {
    char type{0};  // D new, F cancel, G replace
    std::string cl_ord_id;
    std::string orig_cl_ord_id;
    Side side{Side::BID};
    bool has_side{false};  // 54 was 1 or 2
    std::uint32_t qty{0};
    std::int64_t price{0};
    std::uint32_t symbol_id{0};
    const char* error{nullptr};  // a field that is missing or cannot be taken
};

// False: not a D, F or G, or without the ids a reply would name, ignore it.
bool parse_message(const std::string& text, std::int64_t units, Message& out) {
    std::string symbol, qty, price;
    bool has_qty = false;
    bool has_price = false;

    for (const auto& field : split_fix_fields(text)) {
        const auto eq = field.find('=');
        if (eq == std::string::npos) {
            continue;
        }
        const std::string tag = field.substr(0, eq);
        const std::string val = field.substr(eq + 1);

        if (tag == "35") {
            out.type = (val == "D" || val == "F" || val == "G") ? val[0] : 0;
        } else if (tag == "11") {
            out.cl_ord_id = val;
        } else if (tag == "41") {
            out.orig_cl_ord_id = val;
        } else if (tag == "54") {
            if (val == "1" || val == "2") {
                out.side = val == "1" ? Side::BID : Side::ASK;
                out.has_side = true;
            }
        } else if (tag == "38") {
            qty = val;
            has_qty = true;
        } else if (tag == "44") {
            price = val;
            has_price = true;
        } else if (tag == "55") {
            symbol = val;
        }
    }

    const bool priced = out.type == 'D' || out.type == 'G';
    if (out.type == 0 || out.cl_ord_id.empty() || (out.type != 'D' && out.orig_cl_ord_id.empty())) {
        return false;
    }
    if (!out.has_side) {
        out.error = "missing or invalid side";
    } else if (symbol.empty()) {
        out.error = "missing symbol";
    } else if (priced && !has_qty) {
        out.error = "missing quantity";
    } else if (priced && !has_price) {
        out.error = "missing price";
    } else if (priced) {
        if (!parse_int(qty, out.qty)) {
            out.error = "invalid quantity";
        }
        if (const char* why = parse_price(price, units, out.price)) {
            out.error = why;
        }
    }
    out.symbol_id = static_cast<std::uint32_t>(std::hash<std::string>{}(symbol));
    return true;
}

std::string side_field(Side side) { return side == Side::BID ? "54=1\x01" : "54=2\x01"; }

// 39= is the last field of every report.
std::string build_exec_report(const std::string& cl_ord_id, Side side, std::uint32_t qty, const std::string& px,
                              bool filled) {
    std::string fix;
    fix.reserve(128);
    fix += "35=8\x01";
    fix += "11=" + cl_ord_id + "\x01";
    fix += side_field(side);
    fix += "32=" + std::to_string(qty) + "\x01";
    fix += "31=" + px + "\x01";
    fix += filled ? "39=2\x01" : "39=1\x01";
    return fix;
}

std::string build_reject(const std::string& cl_ord_id, Side side, const char* reason, bool has_side = true) {
    std::string fix = "35=8\x01";
    fix += "11=" + cl_ord_id + "\x01";
    if (has_side) {
        fix += side_field(side);
    }
    fix += std::string("58=") + reason + "\x01";
    fix += "39=8\x01";
    return fix;
}

std::string build_cancel_reject(const Request& request, const char* reason, const char* status) {
    std::string fix = "35=9\x01";
    fix += "11=" + request.cl_ord_id + "\x01";
    fix += "41=" + request.orig_cl_ord_id + "\x01";
    fix += request.replace ? "434=2\x01" : "434=1\x01";
    fix += std::string("58=") + reason + "\x01";
    fix += std::string("39=") + status + "\x01";
    return fix;
}

}  // namespace

void Gateway::run() {
    int server_fd = -1;
    int epoll_fd = -1;
    std::unordered_map<int, ConnState> conns;
    std::unordered_map<std::uint64_t, OrderMeta> order_meta;
    std::uint64_t next_session = 1;
    const std::uint32_t source = engine_.new_source();

    server_fd = ::socket(AF_INET, SOCK_STREAM, 0);
    if (server_fd < 0) {
        return;
    }

    int one = 1;
    setsockopt(server_fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));

    if (!set_nonblocking(server_fd)) {
        ::close(server_fd);
        return;
    }

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons(port_);

    if (::bind(server_fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
        ::close(server_fd);
        return;
    }

    if (::listen(server_fd, 256) != 0) {
        ::close(server_fd);
        return;
    }

    epoll_fd = epoll_create1(0);
    if (epoll_fd < 0) {
        ::close(server_fd);
        return;
    }

    epoll_event ev{};
    ev.events = EPOLLIN;
    ev.data.fd = server_fd;
    if (epoll_ctl(epoll_fd, EPOLL_CTL_ADD, server_fd, &ev) != 0) {
        ::close(epoll_fd);
        ::close(server_fd);
        return;
    }

    std::vector<epoll_event> events(128);

    std::unordered_map<std::uint64_t, std::deque<Request>> requests;

    auto find_conn = [&](int fd, std::uint64_t session) -> ConnState* {
        const auto it = conns.find(fd);
        return it != conns.end() && it->second.session == session ? &it->second : nullptr;
    };
    // A client this far behind is disconnected, so that it knows it has missed replies.
    constexpr std::size_t kMaxUnsent = 16u << 20;
    auto flush = [&](ConnState& conn) {
        while (conn.sent < conn.out.size()) {
            // A client that has reset gives EPIPE, not a process-killing SIGPIPE. Linux only, like the gateway.
            const ssize_t n = ::send(conn.fd, conn.out.data() + conn.sent, conn.out.size() - conn.sent, MSG_NOSIGNAL);
            if (n > 0) {
                conn.sent += static_cast<std::size_t>(n);
                continue;
            }
            if (n < 0 && errno == EINTR) {
                continue;
            }
            if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK) && conn.out.size() - conn.sent <= kMaxUnsent) {
                break;
            }
            ::shutdown(conn.fd, SHUT_RDWR);  // broken or too far behind; the read side then closes it
            conn.sent = conn.out.size();
        }
        if (conn.sent == conn.out.size()) {
            conn.out.clear();
            conn.sent = 0;
        } else if (conn.sent > conn.out.size() / 2) {
            conn.out.erase(0, conn.sent);
            conn.sent = 0;
        }
        const bool want_write = !conn.out.empty();
        if (want_write != conn.want_write) {
            epoll_event change{};
            change.events = want_write ? EPOLLIN | EPOLLOUT : EPOLLIN;
            change.data.fd = conn.fd;
            (void)epoll_ctl(epoll_fd, EPOLL_CTL_MOD, conn.fd, &change);
            conn.want_write = want_write;
        }
    };
    // Nothing is sent once the submitting connection has gone, even if its descriptor was reused.
    auto send_to = [&](int fd, std::uint64_t session, const std::string& msg) {
        if (ConnState* conn = find_conn(fd, session)) {
            conn->out += msg;
            flush(*conn);
        }
    };
    auto close_order = [&](std::uint64_t oid) {
        const auto it = order_meta.find(oid);
        if (it == order_meta.end()) {
            return;
        }
        if (ConnState* conn = find_conn(it->second.fd, it->second.session)) {
            for (const std::string& name : it->second.names) {
                conn->names.erase(name);
            }
        }
        order_meta.erase(it);
    };
    auto send_reject = [&](std::uint64_t oid, RejectReason reason) {
        const auto it = order_meta.find(oid);
        if (it != order_meta.end()) {
            send_to(it->second.fd, it->second.session,
                    build_reject(it->second.cl_ord_id, it->second.side, to_string(reason)));
            close_order(oid);
        }
    };

    auto drain_rejects = [&] {
        Reject rejected{};
        while (engine_.pop_reject(rejected)) {
            if (rejected.source == source) {
                send_reject(rejected.order_id, rejected.reason);
            }
        }
    };

    // Refuses a cancel or replace and frees its ClOrdID.
    auto send_cancel_reject = [&](std::uint64_t oid, const Request& request, const char* reason) {
        const auto meta = order_meta.find(oid);
        const char* status = meta == order_meta.end() ? "8" : meta->second.filled > 0 ? "1" : "0";
        send_to(request.fd, request.session, build_cancel_reject(request, reason, status));
    };

    // With a sequencer, refusals wait until commands appended before them are committed and applied,
    // so no reply shows the effect of an uncommitted command and replies stay in request order.
    struct HeldReply {
        std::uint64_t after_seq{0};
        int fd{-1};
        std::uint64_t session{0};
        std::string msg;        // non-empty for a pre-built reject (on_new)
        std::uint64_t oid{0};   // used when msg is empty (cancel/replace refuse)
        Request request{};
        std::string reason;
    };
    std::deque<HeldReply> held_replies;
    std::uint64_t pending_seq = 0;

    auto release_replies = [&](std::uint64_t up_to_seq) {
        while (!held_replies.empty() && held_replies.front().after_seq <= up_to_seq) {
            const HeldReply r = std::move(held_replies.front());
            held_replies.pop_front();
            if (!r.msg.empty()) {
                send_to(r.fd, r.session, r.msg);
            } else {
                send_cancel_reject(r.oid, r.request, r.reason.c_str());
            }
        }
    };

    auto refuse = [&](std::uint64_t oid, const Request& request, const char* reason) {
        if (journal_ != nullptr && pending_seq != 0) {
            held_replies.push_back({pending_seq, request.fd, request.session, "", oid, request, reason});
            return;
        }
        send_cancel_reject(oid, request, reason);
    };

    auto on_trade = [&](const Trade& tr) {
        auto fill = [&](std::uint64_t oid) {
            const auto it = order_meta.find(oid);
            if (it == order_meta.end()) {
                return;
            }
            OrderMeta& meta = it->second;
            meta.leaves_qty -= tr.qty;
            meta.filled += tr.qty;
            const bool filled = meta.leaves_qty == 0;
            send_to(meta.fd, meta.session,
                    build_exec_report(meta.cl_ord_id, meta.side, tr.qty,
                                      format_price(tr.price, units_per_currency_), filled));
            if (filled) {
                close_order(oid);
            }
        };
        fill(tr.buy_order_id);
        fill(tr.sell_order_id);
    };

    auto on_report = [&](const Report& report) {
        const auto queued = requests.find(report.order_id);
        if (report.source != source || queued == requests.end()) {
            return;
        }
        const Request request = queued->second.front();
        queued->second.pop_front();
        if (queued->second.empty()) {
            requests.erase(queued);
        }
        ConnState* conn = find_conn(request.fd, request.session);
        const auto meta = order_meta.find(report.order_id);
        const std::string head = "35=8\x01" "11=" + request.cl_ord_id + "\x01" "41=" + request.orig_cl_ord_id +
                                 "\x01" + side_field(request.side);
        const std::string filled = "14=" + std::to_string(report.filled) + "\x01";

        if (report.kind == ReportKind::Replaced && meta != order_meta.end()) {
            meta->second.cl_ord_id = request.cl_ord_id;
            meta->second.names.push_back(request.cl_ord_id);
            meta->second.leaves_qty = report.leaves;
            meta->second.filled = report.filled;
            send_to(request.fd, request.session,
                    head + "44=" + format_price(report.price, units_per_currency_) + "\x01" "38=" +
                        std::to_string(std::uint64_t{report.filled} + report.leaves) + "\x01" + filled +
                        "151=" + std::to_string(report.leaves) + "\x01" "39=5\x01");
            return;
        }
        if (conn != nullptr) {
            conn->names.erase(request.cl_ord_id);
        }
        if (report.kind == ReportKind::Cancelled) {
            send_to(request.fd, request.session, head + filled + "151=0\x01" "39=4\x01");
            close_order(report.order_id);
        } else {
            if (request.replace && meta != order_meta.end()) {
                --meta->second.replaces;
            }
            send_cancel_reject(report.order_id, request, to_string(report.reason));
        }
    };

    auto on_new = [&](ConnState& conn, const Message& msg) {
        const char* error = msg.error;
        if (error == nullptr && conn.names.count(msg.cl_ord_id) != 0) {
            error = "duplicate ClOrdID";
        }
        if (error != nullptr) {
            const std::string reply = build_reject(msg.cl_ord_id, msg.side, error, msg.has_side);
            if (journal_ != nullptr && pending_seq != 0) {
                held_replies.push_back({pending_seq, conn.fd, conn.session, reply, 0, {}, ""});
            } else {
                send_to(conn.fd, conn.session, reply);
            }
            return;
        }
        const std::uint64_t oid = engine_.new_order_id();
        order_meta.emplace(oid, OrderMeta{conn.fd, conn.session, msg.cl_ord_id, msg.side, msg.symbol_id, msg.qty, 0,
                                          {msg.cl_ord_id}});
        conn.names.emplace(msg.cl_ord_id, oid);
        Order order(oid, msg.price, msg.qty, msg.side, msg.symbol_id);
        order.source = source;
        RejectReason why{};
        if (journal_ != nullptr) {
            const std::uint64_t seq = journal_->append_issued(order, &why);
            if (seq != 0) {
                pending_seq = seq;
                return;
            }
            if (journal_->failed()) {
                close_order(oid);
                return;
            }
            const std::string reply = build_reject(msg.cl_ord_id, msg.side, to_string(why));
            close_order(oid);
            if (pending_seq != 0) {
                held_replies.push_back({pending_seq, conn.fd, conn.session, reply, 0, {}, ""});
            } else {
                send_to(conn.fd, conn.session, reply);
            }
            return;
        }
        if (!engine_.admit(order, &why)) {
            send_reject(oid, why);
        }
    };

    auto on_request = [&](ConnState& conn, const Message& msg) {
        const Request request{conn.fd,  conn.session, msg.cl_ord_id, msg.orig_cl_ord_id,
                              msg.side, msg.type == 'G'};
        const auto named = conn.names.find(msg.orig_cl_ord_id);
        const std::uint64_t oid = named == conn.names.end() ? 0 : named->second;  // no order has id 0
        const auto meta = order_meta.find(oid);
        const char* error = msg.error;
        if (conn.names.count(msg.cl_ord_id) != 0) {
            error = "duplicate ClOrdID";
        } else if (meta == order_meta.end()) {
            error = to_string(RejectReason::UnknownOrder);
        } else if (error == nullptr && (meta->second.side != msg.side || meta->second.symbol_id != msg.symbol_id)) {
            error = "does not match the order";
        } else if (error == nullptr && request.replace && meta->second.replaces >= kMaxReplaces) {
            error = "too many replaces";
        }
        if (error == nullptr) {
            RejectReason why{};
            bool queued = false;
            if (journal_ != nullptr) {
                Order command;
                command.command = request.replace ? CommandType::Modify : CommandType::Cancel;
                command.order_id = oid;
                command.symbol_id = msg.symbol_id;
                command.source = source;
                if (request.replace) {
                    command.price = msg.price;
                    command.qty = msg.qty;
                }
                const std::uint64_t seq = journal_->append(command, &why);
                if (seq != 0) {
                    pending_seq = seq;
                    queued = true;
                } else if (journal_->failed()) {
                    return;
                }
            } else if (request.replace) {
                queued = engine_.modify(oid, msg.symbol_id, msg.price, msg.qty, source, &why);
            } else {
                queued = engine_.cancel(oid, msg.symbol_id, source, &why);
            }
            if (queued) {
                conn.names.emplace(msg.cl_ord_id, oid);
                requests[oid].push_back(request);
                meta->second.replaces += request.replace ? 1 : 0;
                return;
            }
            error = to_string(why);
        }
        refuse(oid, request, error);
    };

    // Orders of closed connections still to be cancelled. They wait here while the engine cannot take a
    // command; queueing behind the order's New, on its symbol's worker, means it cannot come to rest afterwards.
    struct Orphan {
        std::uint64_t oid;
    };
    std::deque<Orphan> orphans;
    auto orphan = [&](const ConnState& conn) {
        if (!cancel_on_disconnect_) {
            return;
        }
        std::unordered_set<std::uint64_t> seen;  // an order has one name per replace
        for (const auto& [name, oid] : conn.names) {
            if (order_meta.count(oid) != 0 && seen.insert(oid).second) {
                orphans.push_back({oid});
            }
        }
    };
    // A batch at a time, so that events are read between batches. The reply is handled like any cancel's.
    auto cancel_orphans = [&] {
        for (int i = 0; i < 4096 && !orphans.empty(); ++i) {
            const Orphan& next = orphans.front();
            const auto meta = order_meta.find(next.oid);
            if (meta != order_meta.end()) {  // else it has closed meanwhile
                if (journal_ != nullptr) {
                    Order command;
                    command.command = CommandType::Cancel;
                    command.order_id = next.oid;
                    command.symbol_id = meta->second.symbol_id;
                    command.source = source;
                    const std::uint64_t seq = journal_->append(command);
                    if (seq == 0) {
                        return false;
                    }
                    pending_seq = seq;
                } else if (!engine_.cancel(next.oid, meta->second.symbol_id, source)) {
                    return false;
                }
                // Session 0 is no connection's: the client asked for nothing, so nothing is answered.
                requests[next.oid].push_back({-1, 0, "", "", meta->second.side, false});
            }
            orphans.pop_front();
        }
        return true;
    };
    // True if there was any event.
    auto drain_events = [&] {
        drain_rejects();
        Event event;
        bool any = false;
        while (engine_.pop_event(event)) {
            any = true;
            if (const Trade* trade = std::get_if<Trade>(&event)) {
                on_trade(*trade);
            } else {
                on_report(std::get<Report>(event));
            }
        }
        return any;
    };
    // Flushes the commands taken since the last call, then applies them. False: the journal has failed, and
    // nothing more can be accepted.
    auto commit = [&] {
        if (journal_ == nullptr) {
            return true;
        }
        const bool ok = journal_->commit(
            [&](const Order& command, std::uint64_t seq) {
                const auto meta = order_meta.find(command.order_id);
                if (command.command == CommandType::New && meta != order_meta.end()) {
                    send_to(meta->second.fd, meta->second.session,
                            "35=8\x01" "11=" + meta->second.cl_ord_id + "\x01" + side_field(meta->second.side) +
                                "39=0\x01");
                }
                // The engine's reject queue is bounded and drops the oldest: empty it as the batch goes.
                drain_rejects();
                release_replies(seq);
            },
            [&] {
                if (!drain_events()) {
                    std::this_thread::yield();
                }
            });
        pending_seq = 0;
        if (!ok) {
            held_replies.clear();
            std::fprintf(stderr, "gateway: the journal failed; closing every connection\n");
        }
        return ok;
    };

    while (running_.load(std::memory_order_acquire)) {
        drain_events();
        const bool more = cancel_orphans() && !orphans.empty();  // else wait, as after a refusal
        if (!commit()) {
            break;
        }

        const int n = epoll_wait(epoll_fd, events.data(), static_cast<int>(events.size()), more ? 0 : 20);
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            break;
        }

        for (int i = 0; i < n; ++i) {
            const int fd = events[static_cast<std::size_t>(i)].data.fd;

            if (fd == server_fd) {
                for (;;) {
                    sockaddr_in caddr{};
                    socklen_t clen = sizeof(caddr);
                    const int cfd = ::accept(server_fd, reinterpret_cast<sockaddr*>(&caddr), &clen);
                    if (cfd < 0) {
                        if (errno == EAGAIN || errno == EWOULDBLOCK) {
                            break;
                        }
                        break;
                    }
                    if (!set_nonblocking(cfd)) {
                        ::close(cfd);
                        continue;
                    }
                    epoll_event cev{};
                    cev.events = EPOLLIN;
                    cev.data.fd = cfd;
                    if (epoll_ctl(epoll_fd, EPOLL_CTL_ADD, cfd, &cev) != 0) {
                        ::close(cfd);
                        continue;
                    }
                    conns[cfd] = ConnState{cfd, next_session++, "", {}, "", 0, false};
                }
                continue;
            }

            auto cit = conns.find(fd);
            if (cit == conns.end()) {
                continue;
            }

            if (events[static_cast<std::size_t>(i)].events & EPOLLOUT) {
                flush(cit->second);
            }

            bool close_conn = false;
            for (;;) {
                char buf[4096];
                const ssize_t r = ::recv(fd, buf, sizeof(buf), 0);
                if (r > 0) {
                    cit->second.buffer.append(buf, static_cast<std::size_t>(r));
                    continue;
                }
                if (r == 0) {
                    close_conn = true;
                    break;
                }
                if (errno == EAGAIN || errno == EWOULDBLOCK) {
                    break;
                }
                close_conn = true;
                break;
            }

            std::size_t msg_end = std::string::npos;
            while ((msg_end = cit->second.buffer.find("10=")) != std::string::npos) {
                const std::size_t soh_after_10 = cit->second.buffer.find('\x01', msg_end);
                if (soh_after_10 == std::string::npos) {
                    break;
                }

                const std::string one_msg = cit->second.buffer.substr(0, soh_after_10 + 1);
                cit->second.buffer.erase(0, soh_after_10 + 1);

                Message msg;
                if (!parse_message(one_msg, units_per_currency_, msg)) {
                    continue;
                }
                if (msg.type == 'D') {
                    on_new(cit->second, msg);
                } else {
                    on_request(cit->second, msg);
                }
                drain_rejects();  // one write can hold more orders than the engine queues rejects
            }

            if (close_conn) {
                orphan(cit->second);
                epoll_ctl(epoll_fd, EPOLL_CTL_DEL, fd, nullptr);
                ::close(fd);
                conns.erase(fd);
            }
        }
        if (!commit()) {
            break;
        }
    }

    // Stopping closes every connection too. Give up after a while if the engine is not taking commands.
    for (const auto& kv : conns) {
        if (journal_ == nullptr || !journal_->failed()) {
            orphan(kv.second);
        }
    }
    constexpr auto kPatience = std::chrono::seconds(2);  // without any progress
    auto deadline = std::chrono::steady_clock::now() + kPatience;
    while (!orphans.empty() && std::chrono::steady_clock::now() < deadline) {
        const std::size_t before = orphans.size();
        const bool read = drain_events();
        const bool taken = cancel_orphans();
        if (!commit()) {
            break;
        }
        if (read || orphans.size() < before) {
            deadline = std::chrono::steady_clock::now() + kPatience;
        }
        if (!taken) {
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        }
    }

    if (!orphans.empty()) {
        std::fprintf(stderr, "gateway: stopped with %zu orders not cancelled; no one can cancel them now\n",
                     orphans.size());
    }

    for (auto& kv : conns) {
        epoll_ctl(epoll_fd, EPOLL_CTL_DEL, kv.first, nullptr);
        ::close(kv.first);
    }
    ::close(epoll_fd);
    ::close(server_fd);
}

#else

void Gateway::run() {
    while (running_.load(std::memory_order_acquire)) {
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
}

#endif
