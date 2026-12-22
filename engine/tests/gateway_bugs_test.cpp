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

// The gateway's first order id is 1, which the test server has already put in the book.
bool reject_duplicate(std::uint16_t port) {
    Client c(port);
    c.order("DUP", "1", "10");
    return expect(c.report(), {"11=DUP", "54=1", "58=duplicate order id", "39=8"});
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
    return expect(after.report(), {"11=BUY", "39=2"});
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
    Gateway gateway(engine, port);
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

struct Case {
    std::string name;
    std::function<bool(std::uint16_t)> run;
    std::function<std::unique_ptr<MatchingEngine>()> make = plain_engine;
    std::function<void(MatchingEngine&, std::uint16_t)> seed = [](MatchingEngine&, std::uint16_t) {};
    std::function<bool(MatchingEngine&)> verify = [](MatchingEngine&) { return true; };  // in the server, at the end
    unsigned timeout_s = 60;
};

std::vector<Case> cases() {
    std::vector<Case> all = {
        {"partial_fill", partial_fill},
        {"max_u32_qty", max_u32_qty},
        {"fd_reuse", fd_reuse},
        {"reject_price", reject_price},
        {"reject_duplicate", reject_duplicate, plain_engine,
         [](MatchingEngine& e, std::uint16_t) { e.route(Order(1, 50, 1, Side::BID, 999)); }},
        {"sigpipe", sigpipe},
        {"restart_new_object", after_restart, plain_engine,
         [](MatchingEngine& e, std::uint16_t port) {
             const std::uint16_t own = port + 1000;  // so the case's client cannot reach this one
             Gateway first(e, own);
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
            Gateway gateway(*engine, port);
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
