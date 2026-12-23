// Regression tests for gateway bugs. Each case forks a server (engine + gateway)
// and drives it as a FIX client, so a crash in one case cannot mask the others.
// Usage: gateway_bugs_test [case-name-prefix]
#include <iostream>

#ifdef __linux__
#include <arpa/inet.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#include <chrono>
#include <cstdint>
#include <functional>
#include <memory>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#include "../src/engine.hpp"
#include "../src/gateway.hpp"

namespace {

using Clock = std::chrono::steady_clock;

struct Client {
    int fd = -1;
    std::string buf;

    explicit Client(std::uint16_t port) {
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(port);
        inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
        const auto deadline = Clock::now() + std::chrono::seconds(20);
        while (Clock::now() < deadline) {
            fd = ::socket(AF_INET, SOCK_STREAM, 0);
            if (::connect(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) == 0) {
                return;
            }
            ::close(fd);
            fd = -1;
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        }
    }

    ~Client() {
        if (fd >= 0) {
            ::close(fd);
        }
    }

    void order(const std::string& id, const char* side, const std::string& qty, const std::string& px = "100",
               const std::string& symbol = "TEST") {
        std::string m;
        for (const std::string& f : {std::string("8=FIX.4.4"), std::string("35=D"), "11=" + id,
                                     std::string("54=") + side, "38=" + qty, "44=" + px,
                                     "55=" + symbol, std::string("10=000")}) {
            m += f;
            m += '\x01';
        }
        (void)::send(fd, m.data(), m.size(), MSG_NOSIGNAL);
    }

    static std::string frame(const std::vector<std::string>& fields) {
        std::string m;
        for (const std::string& f : fields) {
            m += f;
            m += '\x01';
        }
        return m;
    }
    static std::string cancel_msg(const std::string& id, const std::string& orig, const char* side = "1",
                                  const std::string& symbol = "TEST") {
        return frame({"8=FIX.4.4", "35=F", "11=" + id, "41=" + orig, std::string("54=") + side, "55=" + symbol,
                      "10=000"});
    }
    static std::string replace_msg(const std::string& id, const std::string& orig, const std::string& qty,
                                   const std::string& px, const char* side = "1") {
        return frame({"8=FIX.4.4", "35=G", "11=" + id, "41=" + orig, std::string("54=") + side, "38=" + qty,
                      "44=" + px, "55=TEST", "10=000"});
    }
    static std::string new_msg(const std::string& id, const char* side, const std::string& qty,
                               const std::string& px) {
        return frame({"8=FIX.4.4", "35=D", "11=" + id, std::string("54=") + side, "38=" + qty, "44=" + px,
                      "55=TEST", "10=000"});
    }
    void write(const std::string& m) {
        for (std::size_t off = 0; off < m.size();) {
            const ssize_t n = ::send(fd, m.data() + off, m.size() - off, MSG_NOSIGNAL);
            if (n <= 0) {
                return;
            }
            off += static_cast<std::size_t>(n);
        }
    }
    void cancel(const std::string& id, const std::string& orig, const char* side = "1",
                const std::string& symbol = "TEST") {
        write(cancel_msg(id, orig, side, symbol));
    }
    void replace(const std::string& id, const std::string& orig, const std::string& qty, const std::string& px,
                 const char* side = "1") {
        write(replace_msg(id, orig, qty, px, side));
    }

    // Writes many crossing orders at once, then resets the connection without reading the reports.
    void burst_and_reset(int orders) {
        std::string m;
        for (int i = 0; i < orders; ++i) {
            const bool buy = i == 0;
            for (const std::string& f : {std::string("35=D"), "11=X" + std::to_string(i), std::string(buy ? "54=1" : "54=2"),
                                         std::string(buy ? "38=100000" : "38=1"), std::string("44=100"),
                                         std::string("55=TEST"), std::string("10=000")}) {
                m += f;
                m += '\x01';
            }
        }
        (void)::send(fd, m.data(), m.size(), MSG_NOSIGNAL);
        pollfd first{fd, POLLIN, 0};  // reset as soon as the fills start, while the rest are being sent
        (void)::poll(&first, 1, 1000);
        const linger reset{1, 0};
        ::setsockopt(fd, SOL_SOCKET, SO_LINGER, &reset, sizeof(reset));
        ::close(fd);
        fd = -1;
    }

    // Next execution report (39= is its last field), or "" on timeout / EOF.
    std::string report(int timeout_ms = 3000) {
        const auto deadline = Clock::now() + std::chrono::milliseconds(timeout_ms);
        for (;;) {
            const auto tag = buf.find("\x01" "39=");
            const auto end = tag == std::string::npos ? tag : buf.find('\x01', tag + 1);
            if (end != std::string::npos) {
                const std::string r = buf.substr(0, end + 1);
                buf.erase(0, end + 1);
                return r;
            }
            const auto left = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - Clock::now()).count();
            pollfd p{fd, POLLIN, 0};
            if (left <= 0 || ::poll(&p, 1, static_cast<int>(left)) <= 0) {
                return "";
            }
            char tmp[1024];
            const ssize_t n = ::recv(fd, tmp, sizeof(tmp), 0);
            if (n <= 0) {
                return "";
            }
            buf.append(tmp, static_cast<std::size_t>(n));
        }
    }
};

std::string printable(std::string s) {
    for (char& c : s) {
        if (c == '\x01') {
            c = '|';
        }
    }
    return s.empty() ? "<no report>" : s;
}

bool has(const std::string& report, const std::string& field) {
    return ("\x01" + report).find("\x01" + field + "\x01") != std::string::npos;
}

bool expect(const std::string& report, const std::vector<std::string>& fields) {
    for (const auto& f : fields) {
        if (!has(report, f)) {
            std::cout << "  expected " << f << ", got " << printable(report) << "\n";
            return false;
        }
    }
    return true;
}

bool partial_fill(std::uint16_t port) {
    Client c(port);
    c.order("REST", "1", "10");
    c.order("S1", "2", "4");
    c.order("S2", "2", "6");

    // Per trade the buy report is sent before the sell report.
    return expect(c.report(), {"11=REST", "32=4", "39=1"}) && expect(c.report(), {"11=S1", "32=4", "39=2"}) &&
           expect(c.report(), {"11=REST", "32=6", "39=2"}) && expect(c.report(), {"11=S2", "32=6", "39=2"});
}

// A rejected order is answered with a reason, and must neither kill the gateway nor reach the book.
bool bad_field(std::uint16_t port, const std::string& qty, const std::string& px, const std::string& reason) {
    Client c(port);
    c.order("BAD", "1", qty, px);
    if (!expect(c.report(), {"11=BAD", "58=" + reason, "39=8"})) {
        return false;
    }
    c.order("SELL", "2", "10");
    c.order("GOOD", "1", "10");
    // If BAD reached the book it takes SELL first, so its report comes before GOOD's.
    return expect(c.report(), {"11=GOOD", "32=10", "39=2"}) && expect(c.report(), {"11=SELL", "32=10", "39=2"});
}

bool max_u32_qty(std::uint16_t port) {
    Client c(port);
    c.order("BIG", "1", "4294967295");
    c.order("SELL", "2", "10");
    return expect(c.report(), {"11=BIG", "32=10", "39=1"}) && expect(c.report(), {"11=SELL", "32=10", "39=2"});
}

// A new connection that reuses a closed client's descriptor must not get its fills.
bool fd_reuse(std::uint16_t port) {
    {
        Client a(port);
        a.order("A", "1", "10");
        ::shutdown(a.fd, SHUT_WR);
        if (!a.report().empty()) {  // returns at EOF: the gateway has closed its side
            std::cout << "  unexpected report for A\n";
            return false;
        }
    }
    Client b(port);
    b.order("B", "2", "10");
    // A's fill would be sent before B's, so it would be the first report here.
    return expect(b.report(), {"11=B", "32=10", "39=2"});
}

// The engine said no: the submitter gets 39=8 with a reason, and later orders still work.
bool reject_price(std::uint16_t port) {
    Client c(port);
    c.order("HIGH", "1", "10", "5000");
    if (!expect(c.report(), {"11=HIGH", "58=price out of range", "39=8"})) {
        return false;
    }
    c.order("BUY", "1", "10");
    c.order("SELL", "2", "10");
    return expect(c.report(), {"11=BUY", "39=2"}) && expect(c.report(), {"11=SELL", "39=2"});
}

// The test server has a caller's buy of 1 at 50 under id 1. A gateway order gets an id no caller can hold, so
// it is not refused as a duplicate, and a fill of the caller's order is not reported to the client as its own.
bool caller_id_is_not_the_gateways(std::uint16_t port) {
    Client c(port);
    c.order("MINE", "1", "10");
    c.cancel("C", "MINE");
    if (!expect(c.report(), {"11=C", "41=MINE", "14=0", "39=4"})) {
        return false;
    }
    c.order("TAKE", "2", "1", "50");  // fills the caller's order
    return expect(c.report(), {"11=TAKE", "31=50", "39=2"}) && c.report(500).empty();
}

// A D, F or G short of a price, quantity, symbol or usable side is answered, not dropped.
bool missing_fields(std::uint16_t port) {
    Client c(port);
    auto send = [&](std::vector<std::string> fields) {
        fields.push_back("10=000");
        c.write(Client::frame(fields));
        return c.report();
    };
    const std::string d = "35=D", side = "54=1", qty = "38=10", px = "44=100", sym = "55=TEST";
    if (!expect(send({d, "11=A", side, qty, sym}), {"11=A", "54=1", "58=missing price", "39=8"}) ||
        !expect(send({d, "11=A", side, px, sym}), {"11=A", "58=missing quantity", "39=8"}) ||
        !expect(send({d, "11=A", side, qty, px}), {"11=A", "58=missing symbol", "39=8"}) ||
        !expect(send({d, "11=A", side, qty, px, "55="}), {"11=A", "58=missing symbol", "39=8"})) {
        return false;
    }
    for (const std::vector<std::string>& fields : {std::vector<std::string>{d, "11=A", qty, px, sym},
                                                  std::vector<std::string>{d, "11=A", "54=7", qty, px, sym}}) {
        const std::string r = send(fields);
        if (!expect(r, {"11=A", "58=missing or invalid side", "39=8"}) || r.find("\x01" "54=") != std::string::npos) {
            return false;  // there is no side to echo
        }
    }
    c.order("A", "1", "10");  // none of the rejects took the ClOrdID
    if (!expect(send({"35=F", "11=C", "41=A", side}), {"35=9", "11=C", "434=1", "58=missing symbol", "39=0"}) ||
        !expect(send({"35=F", "11=C", "41=A", "54=7", sym}), {"35=9", "58=missing or invalid side", "39=0"}) ||
        !expect(send({"35=G", "11=C", "41=A", side, qty, sym}), {"35=9", "434=2", "58=missing price", "39=0"})) {
        return false;
    }
    c.cancel("C", "A");
    return expect(c.report(), {"11=C", "41=A", "39=4"});
}

// An order takes 1,000 replaces, sent here without waiting for replies, then refuses more. Every ClOrdID it has
// taken stays in use until it closes, and it can still be cancelled.
bool replace_limit(std::uint16_t port) {
    Client c(port);
    c.order("R0", "1", "10", "50");
    std::string burst;
    for (int i = 1; i <= 1001; ++i) {
        burst += Client::replace_msg("R" + std::to_string(i), "R" + std::to_string(i - 1), "10", i % 2 ? "51" : "50");
    }
    c.write(burst);
    int replaced = 0, refused = 0;
    for (int i = 1; i <= 1001; ++i) {
        const std::string r = c.report();
        replaced += has(r, "39=5");
        refused += has(r, "35=9") && has(r, "11=R1001") && has(r, "58=too many replaces");
    }
    if (replaced != 1000 || refused != 1) {
        std::cout << "  replaced " << replaced << ", refused " << refused << "\n";
        return false;
    }
    c.order("R0", "1", "1", "40");
    if (!expect(c.report(), {"11=R0", "58=duplicate ClOrdID", "39=8"})) {
        return false;
    }
    c.cancel("C", "R0");  // an early name still names the order
    if (!expect(c.report(), {"11=C", "41=R0", "39=4"})) {
        return false;
    }
    c.order("R0", "1", "1", "40");  // closed: its names are free, and the count starts again
    c.replace("R1", "R0", "1", "41");
    return expect(c.report(), {"11=R1", "41=R0", "39=5"});
}

bool reject_book_limit(std::uint16_t port) {
    Client c(port);
    c.order("ONE", "1", "10", "100", "AAA");
    c.order("TWO", "1", "10", "100", "BBB");
    return expect(c.report(), {"11=TWO", "58=book limit", "39=8"});
}

std::unique_ptr<MatchingEngine> plain_engine() {
    return std::make_unique<MatchingEngine>(1, 1, 1000, 1);
}

// Fills for a client that has reset must not raise SIGPIPE in the gateway's process.
bool sigpipe(std::uint16_t port) {
    for (int round = 0; round < 20; ++round) {
        Client c(port);
        if (c.fd < 0) {
            return false;  // the gateway is gone
        }
        c.burst_and_reset(2000);
    }
    Client after(port);
    after.order("BUY", "1", "1", "500", "OTHER");
    after.order("SELL", "2", "1", "500", "OTHER");
    // The gateway may still be working through the bursts, which takes tens of seconds in an ASan build.
    return expect(after.report(120'000), {"11=BUY", "39=2"});
}

// Leaves a buy of 9 at price 50 resting. The fill of 1 shows the gateway has routed both orders.
bool leave_resting_order(Gateway& gateway, std::uint16_t port) {
    gateway.start();
    Client c(port);
    c.order("OLD", "1", "10", "50");
    c.order("OLDSELL", "2", "1", "50");
    const bool ok = expect(c.report(), {"11=OLD", "39=1"}) && expect(c.report(), {"11=OLDSELL", "39=2"});
    gateway.stop();
    return ok;
}

// Orders after a restart must be accepted, and a fill of the old resting order must not reach them.
bool after_restart(std::uint16_t port) {
    Client c(port);
    c.order("NEW", "2", "5", "60");
    c.order("TAKE", "1", "5", "60");
    c.order("HIT", "2", "9", "50");  // takes what is left of the order from before the restart
    return expect(c.report(), {"11=TAKE", "39=2"}) && expect(c.report(), {"11=NEW", "39=2"}) &&
           expect(c.report(), {"11=HIT", "32=9", "39=2"});
}

void restart_same_object(MatchingEngine& engine, std::uint16_t port) {
    Gateway gateway(engine, port, 1, false);  // the resting order must outlive its client
    if (!leave_resting_order(gateway, port)) {
        std::exit(1);
    }
    gateway.start();
    const bool ok = after_restart(port);
    gateway.stop();
    engine.stop();
    std::exit(ok ? 0 : 1);
}

// Decimals that are whole numbers of engine units are the same price, not a truncation of it.
bool decimal_price(std::uint16_t port, const std::string& px) {
    Client c(port);
    c.order("BUY", "1", "10", px);
    c.order("SELL", "2", "10", "100");
    return expect(c.report(), {"11=BUY", "31=100", "39=2"}) && expect(c.report(), {"11=SELL", "39=2"});
}

// End to end: a worker-side reject reaches only the client that sent the order, and both carry on trading.
bool reject_goes_to_its_submitter(std::uint16_t port) {
    Client a(port);
    a.order("A1", "1", "10", "100", "AAA");
    a.order("A2", "2", "1", "100", "AAA");  // its fill shows A1 has been routed
    if (!expect(a.report(), {"11=A1", "39=1"}) || !expect(a.report(), {"11=A2", "39=2"})) {
        return false;
    }
    Client b(port);
    b.order("B1", "1", "5", "100", "BBB");  // the one book the engine allows is taken
    if (!expect(b.report(), {"11=B1", "58=book limit", "39=8"})) {
        return false;
    }
    b.order("B2", "2", "9", "100", "AAA");
    return expect(a.report(), {"11=A1", "32=9", "39=2"}) && expect(b.report(), {"11=B2", "32=9", "39=2"});
}

// More worker-side rejects in one write than the engine queues: the gateway must keep up and drop none.
bool reject_flood(std::uint16_t port) {
    Client c(port);
    c.order("KEEP", "1", "1", "100", "AAA");
    std::string flood;
    for (int i = 0; i < 80'000; ++i) {
        for (const std::string& f : {std::string("35=D"), "11=F" + std::to_string(i), std::string("54=1"),
                                     std::string("38=1"), std::string("44=100"), std::string("55=BBB"),
                                     std::string("10=000")}) {
            flood += f;
            flood += '\x01';
        }
    }
    for (std::size_t off = 0; off < flood.size();) {
        const ssize_t n = ::send(c.fd, flood.data() + off, flood.size() - off, MSG_NOSIGNAL);
        if (n <= 0) {
            return false;
        }
        off += static_cast<std::size_t>(n);
    }
    while (!c.report(2000).empty()) {  // until the gateway has gone quiet
        c.buf.clear();
    }
    return true;
}

bool gw_cancel(std::uint16_t port) {
    Client c(port);
    c.order("BUY", "1", "10");
    c.cancel("C1", "BUY");
    if (!expect(c.report(), {"35=8", "11=C1", "41=BUY", "14=0", "151=0", "39=4"})) {
        return false;
    }
    c.cancel("C2", "BUY");  // already cancelled
    if (!expect(c.report(), {"35=9", "11=C2", "41=BUY", "434=1", "58=unknown or closed order", "39=8"})) {
        return false;
    }
    c.order("SELL", "2", "3");
    c.order("BUY2", "1", "3");
    return expect(c.report(), {"11=BUY2", "39=2"}) && expect(c.report(), {"11=SELL", "39=2"});
}

bool gw_cancel_after_partial_fill(std::uint16_t port) {
    Client c(port);
    c.order("BUY", "1", "10");
    c.order("SELL", "2", "4");
    if (!expect(c.report(), {"11=BUY", "39=1"}) || !expect(c.report(), {"11=SELL", "39=2"})) {
        return false;
    }
    c.cancel("C", "BUY");
    return expect(c.report(), {"11=C", "41=BUY", "14=4", "151=0", "39=4"});
}

// Order, fill and cancel in one write: the fill is reported first, then the cancel is refused.
bool gw_cancel_after_fill(std::uint16_t port) {
    Client c(port);
    c.write(Client::new_msg("BUY", "1", "5", "100") + Client::new_msg("SELL", "2", "5", "100") +
            Client::cancel_msg("C", "BUY"));
    std::vector<std::string> got{c.report(), c.report(), c.report()};
    int fills = 0, refused = 0;
    for (const auto& r : got) {
        fills += has(r, "39=2");
        refused += has(r, "35=9") && has(r, "11=C") && has(r, "58=unknown or closed order");
    }
    if (fills != 2 || refused != 1) {
        for (const auto& r : got) std::cout << "  got " << printable(r) << "\n";
        return false;
    }
    c.order("C", "1", "1");  // the refused cancel's ClOrdID is free again
    c.order("S", "2", "1");
    return expect(c.report(), {"11=C", "39=2"}) && expect(c.report(), {"11=S", "39=2"});
}

bool gw_cancel_other_clients_order(std::uint16_t port) {
    Client a(port), b(port);
    a.order("A1", "1", "10");
    a.order("A2", "2", "1");  // its fill shows A1 has been routed
    if (!expect(a.report(), {"11=A1", "39=1"}) || !expect(a.report(), {"11=A2", "39=2"})) {
        return false;
    }
    b.cancel("X", "A1");
    b.replace("Y", "A1", "1", "100");
    if (!expect(b.report(), {"35=9", "11=X", "434=1", "39=8"}) ||
        !expect(b.report(), {"35=9", "11=Y", "434=2", "39=8"})) {
        return false;
    }
    b.order("B", "2", "9");
    return expect(a.report(), {"11=A1", "32=9", "39=2"}) && expect(b.report(), {"11=B", "39=2"});
}

bool gw_replace(std::uint16_t port) {
    Client c(port);
    c.order("A", "1", "10");
    c.replace("B", "A", "8", "101");
    if (!expect(c.report(), {"35=8", "11=B", "41=A", "44=101", "38=8", "14=0", "151=8", "39=5"})) {
        return false;
    }
    c.order("S", "2", "8", "101");
    return expect(c.report(), {"11=B", "31=101", "39=2"}) && expect(c.report(), {"11=S", "39=2"});
}

// A crossing replace is acknowledged before the fill it causes.
bool gw_replace_crosses(std::uint16_t port) {
    Client c(port);
    c.order("S", "2", "4", "105");
    c.order("A", "1", "10");
    c.replace("B", "A", "10", "110");
    return expect(c.report(), {"11=B", "41=A", "151=10", "39=5"}) && expect(c.report(), {"11=B", "32=4", "39=1"}) &&
           expect(c.report(), {"11=S", "39=2"});
}

bool gw_replace_below_filled_cancels(std::uint16_t port) {
    Client c(port);
    c.order("A", "1", "10");
    c.order("S", "2", "4");
    if (!expect(c.report(), {"11=A", "39=1"}) || !expect(c.report(), {"11=S", "39=2"})) {
        return false;
    }
    c.replace("B", "A", "4", "100");
    return expect(c.report(), {"11=B", "41=A", "14=4", "151=0", "39=4"});
}

// Order, replace and cancel of the replacement, all before any reply.
bool gw_replace_then_cancel(std::uint16_t port) {
    Client c(port);
    c.write(Client::new_msg("A", "1", "10", "100") + Client::replace_msg("B", "A", "12", "100") +
            Client::cancel_msg("C", "B"));
    return expect(c.report(), {"11=B", "41=A", "38=12", "39=5"}) && expect(c.report(), {"11=C", "41=B", "39=4"});
}

bool gw_replace_refused_leaves_the_order(std::uint16_t port) {
    Client c(port);
    c.order("A", "1", "10");
    c.replace("B", "A", "5", "5000");  // outside the engine's range
    if (!expect(c.report(), {"35=9", "11=B", "41=A", "434=2", "58=price out of range"})) {
        return false;
    }
    c.replace("B", "A", "5", "100", "2");  // wrong side; "B" is free again
    if (!expect(c.report(), {"35=9", "11=B", "58=does not match the order"})) {
        return false;
    }
    c.order("S", "2", "10");
    return expect(c.report(), {"11=A", "32=10", "39=2"}) && expect(c.report(), {"11=S", "39=2"});
}

bool gw_duplicate_cl_ord_id(std::uint16_t port) {
    Client c(port);
    c.order("A", "1", "10");
    c.order("A", "1", "10");
    if (!expect(c.report(), {"11=A", "58=duplicate ClOrdID", "39=8"})) {
        return false;
    }
    c.cancel("A", "A");  // the cancel's own id is in use too
    return expect(c.report(), {"35=9", "11=A", "58=duplicate ClOrdID"});
}

// 10000 units to the dollar: prices arrive and leave in dollars, exactly.
bool gw_scaled_price(std::uint16_t port) {
    Client c(port);
    c.order("BUY", "1", "10", "100.25");
    c.order("SELL", "2", "10", "100.250000");
    if (!expect(c.report(), {"11=BUY", "31=100.2500", "39=2"}) || !expect(c.report(), {"11=SELL", "39=2"})) {
        return false;
    }
    c.order("R", "1", "10", "100.25");
    c.replace("R2", "R", "10", "99.5");
    if (!expect(c.report(), {"11=R2", "44=99.5000", "39=5"})) {
        return false;
    }
    c.order("FINE", "1", "1", "100.00001");
    c.order("HUGE", "1", "1", "922337203685478");  // overflows int64 once scaled
    return expect(c.report(), {"11=FINE", "58=price is not a whole number of engine units", "39=8"}) &&
           expect(c.report(), {"11=HUGE", "58=invalid price", "39=8"});
}

// With a one-cent tick, half a cent is refused, not rounded.
bool gw_off_tick_price(std::uint16_t port) {
    Client c(port);
    c.order("HALF", "1", "1", "100.005");
    return expect(c.report(), {"11=HALF", "58=price off tick", "39=8"});
}

bool gw_start_needs_a_price_scale(std::uint16_t port) {
    auto engine = std::make_unique<MatchingEngine>(1, 1, 1000, 1);
    for (const std::int64_t units : {std::int64_t{0}, std::int64_t{-1}, std::int64_t{3}, std::int64_t{10'000'000'000}}) {
        Gateway gateway(*engine, static_cast<std::uint16_t>(port + 2000), units);
        try {
            gateway.start();
        } catch (const std::invalid_argument&) {
            continue;
        }
        std::cout << "  started with units_per_currency " << units << "\n";
        return false;
    }
    Gateway unset(*engine, static_cast<std::uint16_t>(port + 2000));
    try {
        unset.start();
    } catch (const std::invalid_argument&) {
        return true;
    }
    return false;
}

// A client that reads late still gets every reply, the confirmation of its cancel among them.
bool gw_slow_reader(std::uint16_t port) {
    Client c(port);
    const int small = 4096;
    ::setsockopt(c.fd, SOL_SOCKET, SO_RCVBUF, &small, sizeof(small));
    c.order("REAL", "1", "10");
    constexpr int kUnknown = 60'000;
    std::string flood;
    for (int i = 0; i < kUnknown; ++i) {
        flood += Client::cancel_msg("U" + std::to_string(i), "nothing");
    }
    flood += Client::cancel_msg("DONE", "REAL");
    for (std::size_t off = 0; off < flood.size();) {
        const ssize_t n = ::send(c.fd, flood.data() + off, flood.size() - off, MSG_NOSIGNAL);
        if (n <= 0) {
            return false;
        }
        off += static_cast<std::size_t>(n);
    }
    std::this_thread::sleep_for(std::chrono::seconds(1));
    int replies = 0;
    for (std::string r = c.report(); !r.empty(); r = c.report()) {
        ++replies;
        if (has(r, "11=DONE")) {
            return expect(r, {"39=4"}) && replies == kUnknown + 1;
        }
    }
    std::cout << "  " << replies << " replies, none for the cancel\n";
    return false;
}

// --- Cancel on disconnect. These drive the engine and the gateway themselves. ---

std::size_t resting(const MatchingEngine& e) {
    std::size_t n = 0;
    for (const BookSnapshot& b : e.snapshot_all()) {
        for (const BookSideSnapshot* side : {&b.bids, &b.asks}) {
            for (const auto& level : side->levels) {
                n += level.orders.size();
            }
        }
    }
    return n;
}

bool wait_resting(const MatchingEngine& e, std::size_t want) {
    const auto deadline = Clock::now() + std::chrono::seconds(300);
    while (resting(e) != want) {
        if (Clock::now() > deadline) {
            std::cout << "  " << resting(e) << " orders resting, want " << want << "\n";
            return false;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(100));  // a snapshot holds the book lock
    }
    return true;
}

std::string buys(int n, const char* prefix, const char* px) {
    std::string m;
    for (int i = 0; i < n; ++i) {
        m += Client::new_msg(prefix + std::to_string(i), "1", "1", px);
    }
    return m;
}

// Returns once the gateway has read everything sent on c so far: the last message is refused without the engine.
bool gateway_has_read(Client& c) {
    c.write(Client::frame({"35=D", "11=PROBE", "10=000"}));
    const auto start = Clock::now();
    for (;;) {
        const std::string r = c.report(300'000);  // tens of thousands of orders can be ahead of it under ASan
        if (r.empty() || has(r, "11=PROBE")) {
            std::cout << "  probe waited "
                      << std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - start).count() << " ms\n";
        }
        if (r.empty()) {
            return false;
        }
        if (has(r, "11=PROBE")) {
            return true;
        }
    }
}

// A worker's whole order pool rests under one client; its disconnect gives every slot back.
bool frees_slots(MatchingEngine& engine, Gateway&, std::uint16_t port) {
    Client b(port);
    {
        Client a(port);
        a.write(buys(100'000, "A", "50"));
        if (!wait_resting(engine, 100'000)) {
            return false;
        }
        b.order("FULL", "1", "1", "40");
        if (!expect(b.report(), {"11=FULL", "58=order pool full"})) {
            return false;
        }
    }
    if (!wait_resting(engine, 0)) {
        return false;
    }
    b.write(buys(100'000, "B", "40"));
    return wait_resting(engine, 100'000) && engine.reject_count(RejectReason::OrderPoolFull) == 1;
}

// New orders still queued when their client goes, with the queue full, so no cancel fits until the worker runs.
bool queued_new(MatchingEngine& engine, Gateway&, std::uint16_t port) {
    engine.stop();  // the queue only fills from here
    Client b(port);
    b.order("KEEP", "1", "1", "60");
    if (!gateway_has_read(b)) {
        return false;
    }
    {
        Client a(port);
        a.write(buys(70'000, "A", "50"));  // more than the queue holds
        if (!gateway_has_read(a) || engine.reject_count(RejectReason::QueueFull) == 0) {
            std::cout << "  no probe reply, or the queue never filled: " << engine.reject_count(RejectReason::QueueFull)
                      << " queue-full rejects\n";
            return false;
        }
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(500));  // the gateway sees the close
    engine.start();
    std::this_thread::sleep_for(std::chrono::seconds(2));
    if (!wait_resting(engine, 1)) {
        return false;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(500));
    const auto books = engine.snapshot_all();
    const bool only_keep = resting(engine) == 1 && books.size() == 1 && books[0].bids.levels.at(0).price == 60;
    if (!only_keep) {
        std::cout << "  " << resting(engine) << " orders resting in " << books.size() << " books\n";
    }
    return only_keep;
}

// stop() closes the connections, so it cancels their orders too.
bool stop_cancels(MatchingEngine& engine, Gateway& gateway, std::uint16_t port) {
    Client a(port);
    a.write(buys(100'000, "A", "50"));
    if (!wait_resting(engine, 100'000)) {
        return false;
    }
    gateway.stop();
    return wait_resting(engine, 0);
}

// Only the client that left loses its orders, the filled part aside, and whoever gets its descriptor hears nothing.
bool disconnect_leaves_others(std::uint16_t port) {
    Client b(port);
    {
        Client a(port);
        a.order("A1", "1", "10", "50");
        a.order("A2", "1", "10", "51");
        a.order("AS", "2", "1", "51");  // part of A2 trades
        b.order("B1", "1", "5", "49");
        if (!expect(a.report(), {"11=A2", "39=1"}) || !expect(a.report(), {"11=AS", "39=2"}) || !gateway_has_read(b)) {
            return false;
        }
        ::shutdown(a.fd, SHUT_WR);
        if (!a.report().empty()) {  // returns at EOF: the gateway has queued the cancels and closed its side
            return false;
        }
    }
    Client c(port);
    c.order("C", "2", "100", "49");
    return expect(c.report(), {"11=C", "32=5", "39=1"}) && expect(b.report(), {"11=B1", "39=2"}) &&
           c.report(500).empty();
}

using Scenario = bool (*)(MatchingEngine&, Gateway&, std::uint16_t);

// stop() cancels a connected client's orders too, but has no request of the client's to answer.
bool stop_answers_no_request(MatchingEngine& engine, Gateway& gateway, std::uint16_t port) {
    Client a(port);
    a.write(buys(20'000, "A", "50"));  // more than one batch of cancels
    if (!wait_resting(engine, 20'000)) {
        return false;
    }
    gateway.stop();
    for (std::string r = a.report(); !r.empty(); r = a.report()) {
        if (has(r, "11=")) {  // an empty ClOrdID
            std::cout << "  " << r << "\n";
            return false;
        }
    }
    return wait_resting(engine, 0);
}

std::function<void(MatchingEngine&, std::uint16_t)> scenario(Scenario run) {
    return [run](MatchingEngine& engine, std::uint16_t port) {
        const std::uint16_t own = port + 2000;  // so the case's client cannot reach this one
        bool ok = false;
        {
            Gateway gateway(engine, own, 1);
            gateway.start();
            ok = run(engine, gateway, own);
        }
        engine.stop();
        std::exit(ok ? 0 : 1);
    };
}

struct Case {
    std::string name;
    std::function<bool(std::uint16_t)> run;
    std::function<std::unique_ptr<MatchingEngine>()> make = plain_engine;
    std::function<void(MatchingEngine&, std::uint16_t)> seed = [](MatchingEngine&, std::uint16_t) {};
    std::function<bool(MatchingEngine&)> verify = [](MatchingEngine&) { return true; };  // in the server, at the end
    unsigned timeout_s = 60;
    std::int64_t units = 1;  // Gateway units_per_currency
    bool cancel_on_disconnect = true;
};

std::vector<Case> cases() {
    std::vector<Case> all = {
        {"partial_fill", partial_fill},
        {"max_u32_qty", max_u32_qty},
        {"fd_reuse", fd_reuse},
        {"reject_price", reject_price},
        {"caller_id_is_not_the_gateways", caller_id_is_not_the_gateways, plain_engine,
         [](MatchingEngine& e, std::uint16_t) {
             const auto symbol = static_cast<std::uint32_t>(std::hash<std::string>{}("TEST"));
             e.route(Order(1, 50, 1, Side::BID, symbol));
         }},
        {"disconnect_frees_slots", [](std::uint16_t) { return true; }, plain_engine, scenario(frees_slots),
         [](MatchingEngine&) { return true; }, 600},
        {"disconnect_with_news_queued", [](std::uint16_t) { return true; }, plain_engine, scenario(queued_new),
         [](MatchingEngine&) { return true; }, 600},
        {"disconnect_on_stop", [](std::uint16_t) { return true; }, plain_engine, scenario(stop_cancels),
         [](MatchingEngine&) { return true; }, 600},
        {"disconnect_leaves_others", disconnect_leaves_others},
        {"missing_fields", missing_fields},
        {"disconnect_on_stop_reports", [](std::uint16_t) { return true; }, plain_engine,
         scenario(stop_answers_no_request), [](MatchingEngine&) { return true; }, 600},
        {"replace_limit", replace_limit},
        {"sigpipe", sigpipe, plain_engine, [](MatchingEngine&, std::uint16_t) {},
         [](MatchingEngine&) { return true; }, 600},
        {"restart_new_object", after_restart, plain_engine,
         [](MatchingEngine& e, std::uint16_t port) {
             const std::uint16_t own = port + 1000;  // so the case's client cannot reach this one
             Gateway first(e, own, 1, false);
             if (!leave_resting_order(first, own)) {
                 std::exit(1);
             }
         }},
        {"restart_same_object", [](std::uint16_t) { return true; }, plain_engine, restart_same_object},
        {"reject_goes_to_its_submitter", reject_goes_to_its_submitter,
         [] { return std::make_unique<MatchingEngine>(1, 1, 1000, 1, 0, 1); }},
        {"reject_flood", reject_flood,
         [] { return std::make_unique<MatchingEngine>(1, 1, 1000, 1, 0, 1); },
         [](MatchingEngine&, std::uint16_t) {},
         [](MatchingEngine& e) {
             std::cout << "  rejects dropped before the gateway read them: " << e.rejects_dropped() << std::endl;
             return e.rejects_dropped() == 0;
         },
         600},  // slow under the sanitizers
        {"reject_book_limit", reject_book_limit,
         [] { return std::make_unique<MatchingEngine>(1, 1, 1000, 1, 0, 1); }},
    };
    all[2].cancel_on_disconnect = false;  // fd_reuse: A's order must still be there for B to fill
    for (const auto& [name, run] : std::vector<std::pair<std::string, bool (*)(std::uint16_t)>>{
             {"cancel", gw_cancel},
             {"cancel_after_partial_fill", gw_cancel_after_partial_fill},
             {"cancel_after_fill", gw_cancel_after_fill},
             {"cancel_other_clients_order", gw_cancel_other_clients_order},
             {"replace", gw_replace},
             {"replace_crosses", gw_replace_crosses},
             {"replace_below_filled_cancels", gw_replace_below_filled_cancels},
             {"replace_then_cancel", gw_replace_then_cancel},
             {"replace_refused_leaves_the_order", gw_replace_refused_leaves_the_order},
             {"duplicate_cl_ord_id", gw_duplicate_cl_ord_id},
             {"start_needs_a_price_scale", gw_start_needs_a_price_scale}}) {
        all.push_back({"gw_" + name, run});
    }
    all.push_back({"gw_slow_reader", gw_slow_reader});
    all.back().timeout_s = 600;  // slow under the sanitizers
    all.push_back({"gw_scaled_price", gw_scaled_price, [] { return std::make_unique<MatchingEngine>(1); }});
    all.back().units = 10'000;
    all.push_back({"gw_off_tick_price", gw_off_tick_price,
                   [] { return std::make_unique<MatchingEngine>(1, 100, 100'000'100, 100); }});
    all.back().units = 10'000;
    const auto bad = [&all](const std::string& name, const std::string& qty, const std::string& px,
                            const std::string& reason) {
        all.push_back({"bad_field_" + name,
                       [qty, px, reason](std::uint16_t port) { return bad_field(port, qty, px, reason); }});
    };
    const std::string q = "invalid quantity", p = "invalid price", frac = "price is not a whole number of engine units";
    bad("qty_text", "abc", "100", q);
    bad("qty_empty", "", "100", q);
    bad("qty_over_u64", "99999999999999999999", "100", q);
    bad("qty_over_u32", "4294967306", "100", q);  // truncates to 10
    bad("qty_negative", "-5", "100", q);
    bad("qty_trailing", "10abc", "100", q);
    bad("px_text", "10", "abc", p);
    bad("px_empty", "10", "", p);
    bad("px_over_i64", "10", "99999999999999999999", p);
    bad("px_trailing", "10", "100abc", p);
    bad("px_no_integer_part", "10", ".00", p);
    bad("px_two_points", "10", "100.0.0", p);
    bad("px_decimal", "10", "100.5", frac);
    bad("px_tiny_fraction", "10", "100.0000000000000000000001", frac);
    for (const char* px : {"100.00", "100.", "100.000000000000000000000000"}) {
        all.push_back({"decimal_price_" + std::string(px),
                       [px](std::uint16_t port) { return decimal_price(port, px); }});
    }
    return all;
}

bool run_case(const Case& test, std::uint16_t port) {
    int stop_pipe[2];
    if (::pipe(stop_pipe) != 0) {
        return false;
    }
    std::cout.flush();
    const pid_t server = ::fork();  // parent never starts a thread, so fork is safe
    if (server == 0) {
        ::close(stop_pipe[1]);
        ::alarm(test.timeout_s);
        ::signal(SIGPIPE, SIG_DFL);  // the default kills the process; the test must not hide that
        {
            auto engine = test.make();
            engine->start();
            test.seed(*engine, port);
            Gateway gateway(*engine, port, test.units, test.cancel_on_disconnect);
            gateway.start();
            char byte;
            (void)!::read(stop_pipe[0], &byte, 1);  // EOF when the parent is done
            gateway.stop();
            engine->stop();
            if (!test.verify(*engine)) {
                std::exit(1);
            }
        }
        std::exit(0);
    }
    ::close(stop_pipe[0]);
    const bool client_ok = test.run(port);
    ::close(stop_pipe[1]);

    int status = 0;
    ::waitpid(server, &status, 0);  // bounded by the child's alarm()
    const bool server_ok = WIFEXITED(status) && WEXITSTATUS(status) == 0;
    if (WIFSIGNALED(status)) {
        std::cout << "  gateway process killed by signal " << WTERMSIG(status) << "\n";
    } else if (!server_ok) {
        std::cout << "  gateway process exit status " << WEXITSTATUS(status) << "\n";
    }
    return client_ok && server_ok;
}

}  // namespace

int main(int argc, char** argv) {
    const std::string filter = argc > 1 ? argv[1] : "";
    int failed = 0;
    std::uint16_t port = 19100;
    for (const auto& test : cases()) {
        ++port;
        if (test.name.rfind(filter, 0) != 0) {
            continue;
        }
        const bool ok = run_case(test, port);
        std::cout << test.name << ": " << (ok ? "PASS" : "FAIL") << std::endl;
        failed += ok ? 0 : 1;
    }
    return failed == 0 ? 0 : 1;
}

#else

int main() {
    std::cout << "gateway_bugs_test: SKIP (the gateway is Linux-only; other platforms build a stub)\n";
    return 0;
}

#endif
