// Follow-up regressions for the engine and journal. Each case runs in a forked child under alarm(), so a
// hang or crash fails that case only. Usage: followup_test [case-name-prefix]
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#include <atomic>
#include <csignal>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <thread>
#include <memory>
#include <string>
#include <vector>

#include "../src/engine.hpp"
#include "../src/replication.hpp"

#define CHECK(cond)                                                \
    do {                                                           \
        if (!(cond)) {                                             \
            std::printf("  CHECK failed at line %d: %s\n", __LINE__, #cond); \
            return false;                                          \
        }                                                          \
    } while (0)

namespace {

// Orders the engine drops because a worker's pool (100000 resting orders) is full must be counted.
bool reject_pool_full() {
    auto e = std::make_unique<MatchingEngine>(1, 1, 1000, 1);
    e->start();
    for (std::uint64_t id = 1; id <= 100'001; ++id) e->route(Order(id, 100, 1, Side::BID, 1));
    e->stop();
    CHECK(e->rejected_orders() == 1);
    return true;
}

bool reject_zero_qty() {
    auto e = std::make_unique<MatchingEngine>(1, 1, 1000, 1);
    CHECK(!e->route(Order(1, 100, 0, Side::BID, 1)));
    CHECK(e->rejected_orders() == 1);
    return true;
}

// The default range must take ordinary US equity prices in ITCH units (1/10000 dollar).
bool default_range_covers_equities() {
    auto e = std::make_unique<MatchingEngine>(1);
    CHECK(e->route(Order(1, 1'500'000, 1, Side::BID, 1)));     // $150
    CHECK(e->route(Order(2, 100'000'000, 1, Side::ASK, 1)));   // $10,000
    CHECK(!e->route(Order(3, 100'000'001, 1, Side::ASK, 1)));
    return true;
}

double peak_rss_mib() {
    rusage usage{};
    ::getrusage(RUSAGE_SELF, &usage);
#ifdef __APPLE__
    return static_cast<double>(usage.ru_maxrss) / 1048576.0;
#else
    return static_cast<double>(usage.ru_maxrss) / 1024.0;
#endif
}

// A book's memory must follow what is resting in it, not every price it has ever traded at.
bool memory_does_not_grow_with_price_history() {
    auto e = std::make_unique<MatchingEngine>(1, 1, 1'000'001, 1);
    e->start();
    e->route(Order(1, 1, 1, Side::BID, 1));
    e->route(Order(2, 1, 1, Side::ASK, 1));
    e->stop();
    const double before = peak_rss_mib();
    e->start();
    std::uint64_t id = 2;
    for (std::int64_t price = 1; price < 1'000'001; price += 500) {
        e->route(Order(++id, price, 1, Side::BID, 1));
        e->route(Order(++id, price, 1, Side::ASK, 1));
    }
    e->stop();
    const double grown = peak_rss_mib() - before;
    std::printf("  one book traded across 2000 prices: peak RSS grew %.1f MiB\n", grown);
    CHECK(grown < 16.0);
    return true;
}

// The on-disk format is [u32 big-endian length][payload]. Returns false if the file is not whole records.
bool parse_journal(const std::string& path, std::vector<std::string>& records) {
    std::ifstream in(path, std::ios::binary);
    const std::string data((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    records.clear();
    std::size_t off = 0;
    while (off + 4 <= data.size()) {
        std::size_t len = 0;
        for (int i = 0; i < 4; ++i) len = (len << 8) | static_cast<std::uint8_t>(data[off + i]);
        if (len > data.size() - off - 4) return false;
        records.push_back(data.substr(off + 4, len));
        off += 4 + len;
    }
    return off == data.size();
}

std::string temp_journal(const char* name) {
    const std::string path = "/tmp/alphacore_followup_" + std::string(name) + "_" + std::to_string(::getpid());
    std::remove(path.c_str());
    return path;
}

bool append(ReplicationLog& log, std::size_t len, char fill) {
    const std::vector<std::uint8_t> entry(len, static_cast<std::uint8_t>(fill));
    return log.append(entry.data(), entry.size());
}

void limit_file_size(rlim_t bytes) {
    rlimit limit{};
    ::getrlimit(RLIMIT_FSIZE, &limit);
    limit.rlim_cur = bytes;
    ::setrlimit(RLIMIT_FSIZE, &limit);
}

// A write that fails part way must not leave a partial record for later appends to land after.
bool journal_failed_write_leaves_no_partial_record() {
    std::signal(SIGXFSZ, SIG_IGN);
    const std::string path = temp_journal("torn");
    LeaderLease lease(0, kUnsafeForRestarts);
    lease.promote();
    ReplicationLog log(path, lease);
    CHECK(append(log, 16, 'a'));
    limit_file_size(40);  // 20 bytes used: the next record only partly fits
    CHECK(!append(log, 64, 'b'));
    limit_file_size(RLIM_INFINITY);
    CHECK(append(log, 16, 'c'));
    std::vector<std::string> records;
    CHECK(parse_journal(path, records));
    CHECK(records == (std::vector<std::string>{std::string(16, 'a'), std::string(16, 'c')}));
    std::remove(path.c_str());
    return true;
}

// A process that died mid-write left a partial record; the next one must not append after it.
bool journal_torn_tail_is_trimmed_before_appending() {
    const std::string path = temp_journal("tail");
    std::ofstream(path, std::ios::binary) << std::string("\0\0\0\2ok\0\0\0\x20half", 14);
    CHECK(!ReplicationLog::read_journal(path).complete);
    CHECK(ReplicationLog::read_journal(path).records.size() == 1);
    LeaderLease lease(0, kUnsafeForRestarts);
    lease.promote();
    ReplicationLog log(path, lease);
    CHECK(append(log, 3, 'n'));
    CHECK(ReplicationLog::read_journal(path).complete);
    std::vector<std::string> records;
    CHECK(parse_journal(path, records));
    CHECK(records == (std::vector<std::string>{"ok", "nnn"}));
    std::remove(path.c_str());
    return true;
}

// A length that no record can have is corruption, not a torn tail: touch nothing.
bool journal_corrupt_file_is_refused_untouched() {
    const std::string path = temp_journal("corrupt");
    const std::string bytes("\xff\xff\xff\xffjunk", 8);
    std::ofstream(path, std::ios::binary) << bytes;
    LeaderLease lease(0, kUnsafeForRestarts);
    lease.promote();
    ReplicationLog log(path, lease);
    CHECK(!append(log, 3, 'n'));
    std::ifstream in(path, std::ios::binary);
    CHECK(std::string((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>()) == bytes);
    std::remove(path.c_str());
    return true;
}

bool journal_concurrent_appends_stay_whole() {
    constexpr int kThreads = 8, kEach = 100;
    const std::string path = temp_journal("concurrent");
    LeaderLease lease(0, kUnsafeForRestarts);
    lease.promote();
    {
        ReplicationLog log(path, lease);
        std::vector<std::thread> threads;
        for (int t = 0; t < kThreads; ++t) {
            threads.emplace_back([&log, t] {
                for (int i = 0; i < kEach; ++i) append(log, 20'000, static_cast<char>('A' + t));
            });
        }
        for (auto& thread : threads) thread.join();
    }
    std::vector<std::string> records;
    CHECK(parse_journal(path, records));
    CHECK(records.size() == kThreads * kEach);
    for (const auto& r : records) CHECK(r == std::string(20'000, r[0]));
    std::remove(path.c_str());
    return true;
}

// Fills the trade queue and leaves 5 trades spilled by stop(), with nothing popped.
std::uint64_t fill_and_stop(MatchingEngine& e) {
    std::uint64_t id = 1;
    e.start();
    for (int i = 0; i < (1 << 20) + 5; ++i) {
        e.route(Order(id++, 100, 1, Side::ASK, 1));
        e.route(Order(id++, 100, 1, Side::BID, 1));
    }
    e.stop();
    return id;
}

// After a restart with unread overflow the worker cannot progress: a producer must get an error, not hang,
// and must be able to carry on once it has drained the trades.
bool producer_is_not_blocked_after_restart() {
    auto e = std::make_unique<MatchingEngine>(1, 1, 1000, 1);
    std::uint64_t id = fill_and_stop(*e);
    e->start();
    bool refused = false;
    // Crossing pairs: only a worker with a trade to publish has to wait.
    for (int i = 0; i < 200'000 && !refused; ++i) {
        refused = !e->route(Order(id++, 100, 1, i % 2 == 0 ? Side::ASK : Side::BID, 2));
    }
    CHECK(refused);
    Trade t;
    while (e->pop_trade(t)) {
    }
    ::usleep(100'000);
    CHECK(e->route(Order(id++, 100, 1, Side::BID, 3)));
    e->stop();
    return true;
}

bool producer_is_not_blocked_by_a_stopped_engine() {
    auto e = std::make_unique<MatchingEngine>(1, 1, 1000, 1);
    int accepted = 0;
    while (accepted < 100'000 && e->route(Order(accepted + 1, 100, 1, Side::BID, 1))) ++accepted;
    CHECK(accepted > 0 && accepted < 100'000);
    return true;
}

// Ordinary back-pressure still blocks: a consumer that pauses must not cause rejects.
bool slow_consumer_causes_no_rejects() {
    auto e = std::make_unique<MatchingEngine>(1, 1, 1000, 1);
    e->start();
    constexpr int kPairs = (1 << 20) + 100'000;
    std::thread consumer([&] {
        std::this_thread::sleep_for(std::chrono::milliseconds(300));
        Trade t;
        for (int n = 0; n < kPairs;) {
            if (e->pop_trade(t)) ++n;
        }
    });
    std::uint64_t id = 1;
    int refused = 0;
    for (int i = 0; i < kPairs; ++i) {
        refused += !e->route(Order(id++, 100, 1, Side::ASK, 1));
        refused += !e->route(Order(id++, 100, 1, Side::BID, 1));
    }
    consumer.join();
    e->stop();
    CHECK(refused == 0);
    return true;
}

std::string slurp(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

// A length that runs past the end of the file looks like a torn tail, but may be damage with good records
// behind it. Whatever is cut from the journal must still exist somewhere.
bool journal_trim_keeps_the_cut_bytes() {
    const std::string path = temp_journal("aside");
    const std::string good("\0\0\0\2ok", 6);
    const std::string cut = std::string("\0\0\x03\xe8half", 8) + good + good;  // claims 1000 bytes
    std::ofstream(path, std::ios::binary) << good + cut;
    const std::string aside = path + ".tail-" + std::to_string(good.size());
    std::remove(aside.c_str());
    LeaderLease lease(0, kUnsafeForRestarts);
    lease.promote();
    ReplicationLog log(path, lease);
    CHECK(append(log, 3, 'n'));
    CHECK(slurp(aside) == cut);
    CHECK(slurp(path) == good + std::string("\0\0\0\3nnn", 7));
    std::remove(path.c_str());
    std::remove(aside.c_str());
    return true;
}

// An append that waits behind a blocked send must not be journaled if the lease lapses while it waits.
bool journal_nothing_after_the_lease_lapses() {
    const int server = ::socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    ::inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
    socklen_t len = sizeof(addr);
    CHECK(::bind(server, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) == 0 && ::listen(server, 1) == 0);
    CHECK(::getsockname(server, reinterpret_cast<sockaddr*>(&addr), &len) == 0);
    const std::string path = temp_journal("lapse");
    LeaderLease lease(0, kUnsafeForRestarts);
    lease.promote();
    ReplicationLog log(path, lease);
    CHECK(log.connect_to_backup("127.0.0.1", ntohs(addr.sin_port)));
    const int conn = ::accept(server, nullptr, nullptr);  // never read from
    std::thread filler([&log] {
        for (int i = 0; i < 64; ++i) append(log, 1 << 20, 'b');
    });
    ::usleep(500'000);  // the filler is now blocked in send()
    std::atomic<int> late{-1};
    std::thread waiter([&] { late = append(log, 7, 'M'); });
    ::usleep(200'000);
    lease.accept(lease.epoch() + 1);
    ::close(conn);
    ::close(server);
    waiter.join();
    filler.join();
    CHECK(late == 0);
    CHECK(slurp(path).find("MMMMMMM") == std::string::npos);
    std::remove(path.c_str());
    return true;
}

// stop() drains the input queue, so route() has to refuse once it has begun or it may never finish.
bool stop_returns_while_producers_keep_submitting() {
    auto e = std::make_unique<MatchingEngine>(2, 1, 1000, 1, 0, 1);
    e->start();
    std::atomic<bool> quit{false};
    std::atomic<std::uint64_t> id{1};
    std::vector<std::thread> threads;
    for (int p = 0; p < 3; ++p) {
        threads.emplace_back([&] {
            while (!quit) {
                const std::uint64_t i = id++;
                e->route(Order(i, 100, 1, Side::BID, static_cast<std::uint32_t>(i % 12)));  // most hit the book cap
            }
        });
    }
    threads.emplace_back([&] {
        Reject r{};
        Trade t{};
        while (!quit) {
            e->pop_reject(r);
            e->pop_trade(t);
        }
    });
    ::usleep(300'000);
    ::alarm(20);
    e->stop();
    quit = true;
    for (auto& thread : threads) thread.join();
    return true;
}

// A consumer still working through the trade queue is making progress, even while the overflow waits.
bool no_queue_full_while_the_consumer_is_popping() {
    auto e = std::make_unique<MatchingEngine>(1, 1, 1000, 1);
    std::uint64_t id = fill_and_stop(*e);
    e->start();
    std::atomic<bool> quit{false}, hurry{false};
    std::thread consumer([&] {
        Trade t;
        while (!quit) {
            e->pop_trade(t);
            if (!hurry) std::this_thread::sleep_for(std::chrono::microseconds(20));
        }
    });
    e->route(Order(id++, 100, 1, Side::ASK, 2));
    e->route(Order(id++, 100, 1, Side::BID, 2));
    std::atomic<int> refused{0};
    std::thread producer([&] {  // blocks, as back-pressure, until the consumer has got through the queue
        while (refused == 0 && !hurry) refused += !e->route(Order(id++, 50, 1, Side::BID, 3));
    });
    std::this_thread::sleep_for(std::chrono::seconds(3));
    hurry = true;
    producer.join();
    quit = true;
    consumer.join();
    CHECK(refused == 0);
    return true;
}

struct Case {
    const char* name;
    bool (*run)();
};

const std::vector<Case> kCases = {
    {"reject_pool_full", reject_pool_full},
    {"reject_zero_qty", reject_zero_qty},
    {"default_range_covers_equities", default_range_covers_equities},
    {"memory_does_not_grow_with_price_history", memory_does_not_grow_with_price_history},
    {"journal_failed_write_leaves_no_partial_record", journal_failed_write_leaves_no_partial_record},
    {"journal_torn_tail_is_trimmed_before_appending", journal_torn_tail_is_trimmed_before_appending},
    {"journal_corrupt_file_is_refused_untouched", journal_corrupt_file_is_refused_untouched},
    {"journal_concurrent_appends_stay_whole", journal_concurrent_appends_stay_whole},
    {"producer_is_not_blocked_after_restart", producer_is_not_blocked_after_restart},
    {"producer_is_not_blocked_by_a_stopped_engine", producer_is_not_blocked_by_a_stopped_engine},
    {"slow_consumer_causes_no_rejects", slow_consumer_causes_no_rejects},
    {"journal_trim_keeps_the_cut_bytes", journal_trim_keeps_the_cut_bytes},
    {"journal_nothing_after_the_lease_lapses", journal_nothing_after_the_lease_lapses},
    {"stop_returns_while_producers_keep_submitting", stop_returns_while_producers_keep_submitting},
    {"no_queue_full_while_the_consumer_is_popping", no_queue_full_while_the_consumer_is_popping},
};

}  // namespace

int main(int argc, char** argv) {
    const std::string filter = argc > 1 ? argv[1] : "";
    int failed = 0;
    for (const auto& c : kCases) {
        if (std::string(c.name).rfind(filter, 0) != 0) continue;
        std::fflush(stdout);
        const pid_t child = ::fork();
        if (child == 0) {
            ::alarm(120);
            const bool ok = c.run();
            std::fflush(stdout);
            ::_exit(ok ? 0 : 1);
        }
        int status = 0;
        ::waitpid(child, &status, 0);
        const bool ok = WIFEXITED(status) && WEXITSTATUS(status) == 0;
        if (WIFSIGNALED(status)) std::printf("  killed by signal %d\n", WTERMSIG(status));
        std::printf("%s: %s\n", c.name, ok ? "PASS" : "FAIL");
        failed += ok ? 0 : 1;
    }
    return failed == 0 ? 0 : 1;
}
