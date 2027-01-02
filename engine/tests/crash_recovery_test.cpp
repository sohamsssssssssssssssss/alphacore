// Crash recovery (engine/CRASH_RECOVERY.md): a real process is SIGKILLed at random points and must come back with
// the same book, every acknowledged command and no trade twice.
//   crash_recovery_test [--scenarios N] [--seed S]     everything (default 110 scenarios, 500+ kills)
//                       [--stride K]                  whole recoveries of damaged files at every K-th byte only
//   crash_recovery_test --million                      time and memory to recover 1,000,000 commands
#include <fcntl.h>
#include <signal.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <memory>
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "cancel_reference.hpp"
#include "durable_file.hpp"
#include "sequencer.hpp"

#ifdef __linux__
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>

#include "gateway.hpp"
#endif

struct SequencerTestAccess {
    static std::uint64_t append_issued(Sequencer& s, const Order& o) { return s.append_issued(o); }
};

namespace fs = std::filesystem;
namespace hooks = sequencer_test_hooks;

namespace {

int failures = 0;
std::string g_self;
std::string g_dir;
std::size_t g_stride = 1;  // for the slow sanitizer builds in CI

#define CHECK(cond, what)                                                                    \
    do {                                                                                     \
        if (!(cond)) {                                                                       \
            std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, std::string(what).c_str());   \
            ++failures;                                                                      \
        }                                                                                    \
    } while (0)

constexpr std::uint32_t kSymbols = 4;
constexpr std::size_t kWorkers = 2;
constexpr std::size_t kHeaderBytes = 56;
constexpr std::size_t kRecordBytes = 68;

// Command number `seq` of a stream: a pure function, so any process can recompute what was sent.
Order command_at(std::uint64_t seed, std::uint64_t seq) {
    std::mt19937_64 rng(seed * 1'000'003 + seq);
    const auto pick = [&](std::uint64_t n) { return rng() % n; };
    Order o;
    const std::uint64_t kind = seq == 1 ? 0 : pick(100);
    if (kind < 60) {
        o.order_id = seq;
        o.symbol_id = static_cast<std::uint32_t>(pick(kSymbols));
        o.side = pick(2) ? Side::BID : Side::ASK;
        o.price = 95 + static_cast<std::int64_t>(pick(11));
        o.qty = 1 + static_cast<std::uint32_t>(pick(100));
        o.source = 1 + static_cast<std::uint32_t>(pick(3));
        o.timestamp_ns = seq * 7;
        return o;
    }
    const std::uint64_t target = seq - 1 - pick(std::min<std::uint64_t>(seq - 1, 40));
    const Order t = command_at(seed, target);  // if it was not a New, the id is unknown and refused
    o.order_id = target;
    o.symbol_id = t.symbol_id;
    o.source = pick(10) == 0 ? 9 : t.source;  // now and then the wrong owner
    o.price = 95 + static_cast<std::int64_t>(pick(11));
    o.qty = 1 + static_cast<std::uint32_t>(pick(150));
    o.command = kind < 72   ? CommandType::Cancel
                : kind < 86 ? CommandType::Modify
                : kind < 94 ? CommandType::Replace
                            : CommandType::Execute;
    return o;
}

bool same_command(const Order& a, const Order& b) {
    return a.command == b.command && a.order_id == b.order_id && a.symbol_id == b.symbol_id && a.price == b.price &&
           a.qty == b.qty && a.side == b.side && a.source == b.source && a.timestamp_ns == b.timestamp_ns;
}

// ---- books as one comparable line ----------------------------------------------------------------------------

std::string dump_engine(const MatchingEngine& engine) {
    std::ostringstream out;
    for (const BookSnapshot& b : engine.snapshot_all()) {
        if (b.bids.levels.empty() && b.asks.levels.empty()) continue;
        out << 'S' << b.symbol_id;
        for (const auto* side : {&b.bids, &b.asks}) {
            out << '|';
            for (const auto& level : side->levels)
                for (const auto& o : level.orders)
                    out << o.order_id << ',' << level.price << ',' << o.qty << ',' << o.filled << ',' << o.source
                        << ';';
        }
    }
    return out.str();
}

std::string trade_key(std::uint64_t buy, std::uint64_t sell, std::int64_t px, std::uint32_t qty) {
    return difftest::trade_line(buy, sell, px, qty);
}

struct Expected {
    std::string book;
    std::set<std::string> trades;
};

Expected reference(const std::vector<Order>& commands, std::size_t n) {
    difftest::CancelReference ref(kSymbols);
    std::vector<std::string> events, rejects;
    for (std::size_t i = 0; i < n; ++i) ref.apply(commands[i], events, rejects);
    Expected e;
    for (const auto& line : events)
        if (line.rfind("trade ", 0) == 0) e.trades.insert(line);
    std::ostringstream out;
    for (std::uint32_t s = 0; s < kSymbols; ++s) {
        const difftest::Book& b = ref.book(s);
        if (b.bids.empty() && b.asks.empty()) continue;
        out << 'S' << s;
        const auto side = [&](const auto& levels) {
            out << '|';
            for (const auto& [px, queue] : levels)
                for (const auto& o : queue)
                    out << o.id << ',' << px << ',' << o.open << ',' << o.filled << ',' << o.owner << ';';
        };
        side(b.bids);
        side(b.asks);
    }
    e.book = out.str();
    return e;
}

std::vector<Order> stream(std::uint64_t seed, std::size_t n) {
    std::vector<Order> out;
    for (std::size_t i = 1; i <= n; ++i) out.push_back(command_at(seed, i));
    return out;
}

// The book once the workers have caught up with everything applied.
std::string settled_dump(MatchingEngine& engine) {
    engine.stop();
    const std::string book = dump_engine(engine);
    engine.start();
    return book;
}

// ---- the process that gets killed ----------------------------------------------------------------------------
// Reports on stdout, one write() per line:  R recovery done, B book, F flushed size, A acknowledged seq,
// T trade, E finished, S step counts.

void say(const std::string& line) {
    const std::string full = line + "\n";
    for (std::size_t off = 0; off < full.size();) {
        const ssize_t n = ::write(1, full.data() + off, full.size() - off);
        if (n <= 0) ::_exit(3);
        off += static_cast<std::size_t>(n);
    }
}

// --child <journal> <seed> <total> <snapshot_every> <kill step or -> <nth> <split>
int child(char** a) {
    const std::string path = a[0];
    const std::uint64_t seed = std::strtoull(a[1], nullptr, 10);
    const std::uint64_t total = std::strtoull(a[2], nullptr, 10);
    const std::uint64_t every = std::strtoull(a[3], nullptr, 10);
    const std::string kill_step = a[4];
    long nth = std::strtol(a[5], nullptr, 10);
    hooks::split = std::strtoull(a[6], nullptr, 10);

    const auto at = [&](const char* step) {
        if (kill_step == step && --nth == 0) ::raise(SIGKILL);
    };
    hooks::step = [&](const char* step) {
        if (std::strcmp(step, "flushed") == 0) {
            struct stat st{};
            if (::stat(path.c_str(), &st) == 0) say("F " + std::to_string(st.st_size));
        }
        at(step);
        return true;
    };

    const auto owned = std::make_unique<MatchingEngine>(kWorkers);
    MatchingEngine& engine = *owned;
    Sequencer seq(engine, path, {every});
    say("R " + std::to_string(seq.last_seq()) + " " + std::to_string(seq.recovery().snapshot_seq));
    say("B " + dump_engine(engine));

    const auto publish = [&] {
        Event event;
        while (engine.pop_event(event))
            if (const Trade* t = std::get_if<Trade>(&event))
                say("T " + trade_key(t->buy_order_id, t->sell_order_id, t->price, t->qty));
        Reject r{};
        while (engine.pop_reject(r)) {
        }
    };

    std::mt19937_64 rng(seed ^ seq.last_seq());
    std::uint64_t next = seq.last_seq() + 1;
    while (next <= total) {
        const std::uint64_t batch = std::min<std::uint64_t>(1 + rng() % 6, total - next + 1);
        for (std::uint64_t i = 0; i < batch; ++i, ++next)
            if (seq.append(command_at(seed, next)) != next) return 4;
        const bool ok = seq.commit(
            [&](const Order&, std::uint64_t s) {
                at("ack-before");
                say("A " + std::to_string(s));
                at("ack-after");
            },
            publish);
        if (!ok) return 5;
        publish();
        at("published");
    }
    engine.stop();  // drains the workers
    publish();
    say("E " + dump_engine(engine));
    return 0;
}

struct Run {
    bool killed = false;
    int exit_code = -1;
    std::vector<std::string> lines;
};

// kill_after_us >= 0: an outside SIGKILL after that long.
Run run_self(const std::vector<std::string>& args, long kill_after_us = -1) {
    int fds[2];
    if (::pipe(fds) != 0) std::abort();
    std::vector<char*> argv{const_cast<char*>(g_self.c_str())};
    for (const auto& a : args) argv.push_back(const_cast<char*>(a.c_str()));
    argv.push_back(nullptr);
    const pid_t pid = ::fork();
    if (pid == 0) {
        ::dup2(fds[1], 1);
        ::close(fds[0]);
        ::close(fds[1]);
        ::execv(g_self.c_str(), argv.data());
        ::_exit(127);
    }
    ::close(fds[1]);
    std::thread killer;
    if (kill_after_us >= 0) {
        killer = std::thread([=] {
            std::this_thread::sleep_for(std::chrono::microseconds(kill_after_us));
            ::kill(pid, SIGKILL);  // not reaped yet, so the pid is still ours
        });
    }
    std::string text;
    char buf[65536];
    for (;;) {
        const ssize_t n = ::read(fds[0], buf, sizeof(buf));
        if (n <= 0) break;
        text.append(buf, static_cast<std::size_t>(n));
    }
    ::close(fds[0]);
    if (killer.joinable()) killer.join();
    int status = 0;
    ::waitpid(pid, &status, 0);
    Run run;
    run.killed = WIFSIGNALED(status) && WTERMSIG(status) == SIGKILL;
    if (WIFEXITED(status)) run.exit_code = WEXITSTATUS(status);
    std::istringstream in(text);
    for (std::string line; std::getline(in, line);)
        if (!in.eof()) run.lines.push_back(line);  // drop a line the kill cut short
    return run;
}

std::string fresh_dir(const std::string& name) {
    const std::string dir = g_dir + "/" + name;
    fs::remove_all(dir);
    fs::create_directories(dir);
    return dir;
}

// ---- 1. random kills -----------------------------------------------------------------------------------------

const std::vector<std::string> kRunSteps = {"write",      "mid-write",   "written",        "flush",
                                            "flushed",    "apply",       "applied",        "ack-before",
                                            "ack-after",  "published",   "snap-write",     "snap-mid-write",
                                            "snap-flush", "snap-rename", "snap-renamed"};
const std::vector<std::string> kRecoverySteps = {"recover-truncate", "recover-flush", "recover-restore",
                                                 "recover-replay"};

struct Totals {
    std::map<std::string, int> kills;
    int recovery_kills = 0;
    int power_cuts = 0;
    int from_snapshot = 0;
    long acked = 0;
    long trades_published = 0;
    long trades_expected = 0;
};

// One journal through many lifetimes. Checks everything the parent can see after each.
void scenario(std::uint64_t seed, Totals& totals) {
    std::mt19937_64 rng(seed);
    const std::string path = fresh_dir("kill") + "/journal";
    const std::uint64_t total = 150 + rng() % 300;
    const std::uint64_t every = 5 + rng() % 40;
    std::uint64_t acked = 0;
    std::uint64_t flushed = 0;
    std::set<std::string> published;
    const std::vector<Order> sent = stream(seed, total);
    const std::string tag = "seed " + std::to_string(seed);

    bool torn = false;  // the last kill left a record half written
    for (int life = 0; life < 60; ++life) {
        std::string step = "-";
        long nth = 1;
        long after_us = -1;
        const bool last = life >= 9;
        const std::uint64_t kind = rng() % 20;
        if (!last) {
            if (torn && kind < 12) {
                step = "recover-truncate";  // the only life that can reach it
            } else if (kind < 2) {
                after_us = static_cast<long>(rng() % 150'000);  // an outside kill, anywhere
            } else if (kind < 6 && life > 0) {
                step = kRecoverySteps[rng() % kRecoverySteps.size()];
                if (step == "recover-replay" || step == "recover-restore") nth = 1 + static_cast<long>(rng() % 30);
            } else {
                step = kRunSteps[rng() % kRunSteps.size()];
                nth = 1 + static_cast<long>(rng() % (step.rfind("snap", 0) == 0 ? 4 : 20));
            }
        }
        const Run run = run_self({"--child", path, std::to_string(seed), std::to_string(total),
                                  std::to_string(every), step, std::to_string(nth),
                                  std::to_string(1 + rng() % 150)},
                                 after_us);
        if (!run.killed) CHECK(run.exit_code == 0, tag + " child exit " + std::to_string(run.exit_code));

        std::string recovered_book, final_book;
        bool recovered = false, done = false;
        std::uint64_t recovered_seq = 0;
        std::vector<std::string> trades;
        for (const std::string& line : run.lines) {
            const std::string rest = line.size() > 2 ? line.substr(2) : "";
            if (line[0] == 'R') {
                recovered = true;
                std::istringstream in(rest);
                std::uint64_t snap = 0;
                in >> recovered_seq >> snap;
                if (snap) ++totals.from_snapshot;
                CHECK(recovered_seq >= acked, tag + " lost an acknowledged command");
            } else if (line[0] == 'B') {
                recovered_book = rest;
                CHECK(recovered_book == reference(sent, recovered_seq).book,
                      tag + " recovered book differs at seq " + std::to_string(recovered_seq));
            } else if (line[0] == 'F') {
                flushed = std::stoull(rest);
            } else if (line[0] == 'A') {
                const std::uint64_t s = std::stoull(rest);
                CHECK(s > acked, tag + " acknowledged twice");
                CHECK(flushed >= kHeaderBytes + s * kRecordBytes, tag + " acknowledged before flushing");
                acked = s;
                ++totals.acked;
            } else if (line[0] == 'T') {
                CHECK(published.insert(rest).second, tag + " published twice: " + rest);
                ++totals.trades_published;
            } else if (line[0] == 'E') {
                final_book = rest;
                done = true;
            }
        }

        if (run.killed) {
            if (after_us >= 0) ++totals.kills["outside"];
            else ++totals.kills[step];
            if (!recovered && life > 0) ++totals.recovery_kills;
        }
        if (!fs::exists(path)) {  // killed before it created one
            CHECK(acked == 0, tag + " journal gone");
            continue;
        }
        const JournalData journal = Sequencer::read_journal(path);
        torn = journal.torn_bytes != 0;
        CHECK(journal.commands.size() >= acked, tag + " journal lost an acknowledged command");
        CHECK(journal.commands.size() <= total, tag + " journal too long");
        for (std::size_t i = 0; i < journal.commands.size() && i < total; ++i)
            CHECK(same_command(journal.commands[i], sent[i]), tag + " record " + std::to_string(i + 1) + " differs");

        // A power cut keeps only what was flushed. Now and then, take everything else away.
        if (run.killed && flushed >= kHeaderBytes && rng() % 3 == 0 && fs::file_size(path) > flushed) {
            fs::resize_file(path, flushed);
            ++totals.power_cuts;
        }
        if (done) {
            CHECK(final_book == reference(sent, total).book, tag + " final book differs");
            break;
        }
        CHECK(!last || run.killed, tag + " never finished");
        if (last && !run.killed) break;
    }
    const Expected all = reference(sent, total);
    for (const auto& t : published) CHECK(all.trades.count(t) == 1, tag + " published a trade that never was: " + t);
    totals.trades_expected += static_cast<long>(all.trades.size());
    if (failures) std::printf("     (%s, journal %s)\n", tag.c_str(), path.c_str());
}

void test_random_kills(std::uint64_t seed, int scenarios) {
    Totals t;
    const int before = failures;
    int kills = 0;
    // A fast machine finishes some lifetimes before their kill, so the full run goes on until it has its 500.
    const auto more = [&](int i) {
        int n = 0;
        for (const auto& [step, count] : t.kills) n += count;
        return i < scenarios || (scenarios >= 110 && n < 500 && i < 4 * scenarios);
    };
    for (int i = 0; more(i) && failures == before; ++i) scenario(seed + static_cast<std::uint64_t>(i), t);
    std::printf("kills by point:");
    for (const auto& [step, n] : t.kills) {
        std::printf(" %s=%d", step.c_str(), n);
        kills += n;
    }
    std::printf("\nkills %d (before recovery finished: %d), power cuts %d, recoveries from a snapshot %d\n", kills,
                t.recovery_kills, t.power_cuts, t.from_snapshot);
    std::printf("acknowledged %ld, trades %ld of which published %ld (the rest lost with the process)\n", t.acked,
                t.trades_expected, t.trades_published);
    if (scenarios >= 110 && failures == before) {
        CHECK(kills >= 500, "fewer than 500 kills: " + std::to_string(kills));
        for (const auto* list : {&kRunSteps, &kRecoverySteps})
            for (const auto& step : *list) CHECK(t.kills[step] > 0, "never killed at " + step);
    }
}

// ---- 2. kill during recovery, several times in a row ---------------------------------------------------------

// Writes `n` commands of a stream in this process.
void write_journal(const std::string& path, std::uint64_t seed, std::size_t n, std::uint64_t every = 0) {
    const auto owned = std::make_unique<MatchingEngine>(kWorkers);
    MatchingEngine& engine = *owned;
    Sequencer seq(engine, path, {every});
    Event event;
    for (std::size_t i = 1; i <= n; ++i) {
        CHECK(seq.append(command_at(seed, i)) == i, "append");
        if (i % 4 == 0 || i == n) CHECK(seq.commit(), "commit");
        while (engine.pop_event(event)) {
        }
    }
}

void append_bytes(const std::string& path, const std::string& bytes) {
    std::ofstream(path, std::ios::binary | std::ios::app) << bytes;
}

std::string read_file(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), {}};
}
void write_file(const std::string& path, const std::string& bytes) {
    std::ofstream(path, std::ios::binary | std::ios::trunc) << bytes;
}

// The book a fresh process would recover, or "refused: ..." .
std::string recovered_book(const std::string& path, std::size_t workers = kWorkers, Sequencer::Recovery* info = nullptr) {
    try {
        const auto owned = std::make_unique<MatchingEngine>(workers);
        MatchingEngine& engine = *owned;
        Sequencer seq(engine, path);
        Event event;
        CHECK(!engine.pop_event(event), "recovery published an event");
        Reject reject{};
        CHECK(!engine.pop_reject(reject), "recovery published a reject");
        if (info) *info = seq.recovery();
        return dump_engine(engine);
    } catch (const std::runtime_error& e) {
        return std::string("refused: ") + e.what();
    }
}

void test_kill_during_recovery() {
    const std::string path = fresh_dir("again") + "/journal";
    const std::uint64_t seed = 11;
    write_journal(path, seed, 600, 90);
    append_bytes(path, std::string("\0\0\0\x32\0\0", 6));  // a torn record, so there is something to cut
    const std::vector<std::pair<std::string, int>> points = {{"recover-truncate", 1}, {"recover-flush", 1},
                                                             {"recover-restore", 3},  {"recover-replay", 1},
                                                             {"recover-replay", 40},  {"recover-flush", 1}};
    for (const auto& [step, nth] : points) {
        const Run run = run_self({"--child", path, std::to_string(seed), "600", "0", step, std::to_string(nth), "1"});
        CHECK(run.killed, "not killed at " + step);
        CHECK(run.lines.empty() || run.lines[0][0] != 'R', "finished recovery before " + step);
    }
    Sequencer::Recovery info;
    CHECK(recovered_book(path, kWorkers, &info) == reference(stream(seed, 600), 600).book, "book after repeated kills");
    CHECK(info.snapshot_seq > 0 && info.replayed < 600, "snapshot was not used");
}

// ---- 3. every corruption and truncation ----------------------------------------------------------------------

void test_corrupt_journal() {
    const std::string dir = fresh_dir("corrupt");
    const std::string path = dir + "/journal";
    const std::uint64_t seed = 5;
    constexpr std::size_t kCount = 10;
    write_journal(path, seed, kCount);
    const std::string good = read_file(path);
    CHECK(good.size() == kHeaderBytes + kCount * kRecordBytes, "journal size " + std::to_string(good.size()));
    const std::vector<Order> sent = stream(seed, kCount);
    const std::string full = reference(sent, kCount).book;
    CHECK(recovered_book(path) == full, "clean recovery");

    int refused = 0, cases = 0;
    for (std::size_t at = 0; at < good.size(); ++at) {
        // Every value, against the parser; four of them through a whole recovery.
        for (int delta = 1; delta < 256; ++delta) {
            std::string bad = good;
            bad[at] = static_cast<char>(bad[at] ^ delta);
            write_file(path, bad);
            const bool through = at % g_stride == 0 && (delta == 0x01 || delta == 0x80 || delta == 0xff || bad[at] == 0);
            try {
                const JournalData data = Sequencer::read_journal(path);
                CHECK(false, "parser accepted byte " + std::to_string(at) + " xor " + std::to_string(delta) + ", " +
                                 std::to_string(data.commands.size()) + " records");
            } catch (const std::runtime_error&) {
            }
            if (through) {
                ++cases;
                const std::string got = recovered_book(path);
                CHECK(got == full || got.rfind("refused", 0) == 0, "wrong book, byte " + std::to_string(at));
                if (got.rfind("refused", 0) == 0) ++refused;
                CHECK(read_file(path) == bad, "a refused journal was changed, byte " + std::to_string(at));
            }
        }
    }
    std::printf("journal corruption: %d byte positions x 255 values refused by the parser; %d of %d full "
                "recoveries refused\n", static_cast<int>(good.size()), refused, cases);
    CHECK(refused == cases, "not every corruption refused");

    for (std::size_t len = 0; len <= good.size(); len += g_stride) {
        write_file(path, good.substr(0, len));
        const std::size_t whole = len < kHeaderBytes ? 0 : (len - kHeaderBytes) / kRecordBytes;
        const std::string got = recovered_book(path);
        CHECK(got == reference(sent, whole).book, "truncation to " + std::to_string(len) + ": " + got);
        CHECK(fs::file_size(path) == kHeaderBytes + whole * kRecordBytes, "tail not cut at " + std::to_string(len));
    }
    std::printf("journal truncation: %zu lengths, each recovered the whole records\n", good.size() / g_stride + 1);

    // Whole records with good checksums in the wrong places.
    const std::string header = good.substr(0, kHeaderBytes);
    const auto record = [&](std::size_t i) { return good.substr(kHeaderBytes + i * kRecordBytes, kRecordBytes); };
    write_file(path, header + record(0) + record(2) + record(3));
    CHECK(recovered_book(path).rfind("refused", 0) == 0, "a missing record accepted");
    write_file(path, good + record(kCount - 1));
    CHECK(recovered_book(path).rfind("refused", 0) == 0, "a repeated record accepted");
    write_file(path, header + record(1) + record(0));
    CHECK(recovered_book(path).rfind("refused", 0) == 0, "swapped records accepted");

    // A tail of zeros is torn; anything else after the last record is not.
    write_file(path, good + std::string(kRecordBytes, '\0'));
    CHECK(recovered_book(path) == full, "zero tail");
    write_file(path, good.substr(0, good.size() - 2 * kRecordBytes) + std::string(2 * kRecordBytes, '\0'));
    CHECK(recovered_book(path).rfind("refused", 0) == 0, "two zeroed records cut as a torn tail");
    write_file(path, good + std::string(10, '\0') + "x");
    CHECK(recovered_book(path).rfind("refused", 0) == 0, "junk tail accepted");
}

std::vector<std::string> snapshots_of(const std::string& path) {
    std::vector<std::pair<std::uint64_t, std::string>> found;
    const std::string prefix = fs::path(path).filename().string() + ".snap-";
    for (const auto& entry : fs::directory_iterator(fs::path(path).parent_path())) {
        const std::string name = entry.path().filename().string();
        if (name.rfind(prefix, 0) == 0 && name.find(".tmp") == std::string::npos)
            found.emplace_back(std::stoull(name.substr(prefix.size())), entry.path().string());
    }
    std::sort(found.begin(), found.end());
    std::vector<std::string> out;
    for (auto& f : found) out.push_back(f.second);
    return out;
}

void test_corrupt_snapshot() {
    const std::string dir = fresh_dir("snapshot");
    const std::string path = dir + "/journal";
    const std::uint64_t seed = 8;
    write_journal(path, seed, 40, 12);
    const auto snaps = snapshots_of(path);
    CHECK(snaps.size() == 2, "snapshots kept: " + std::to_string(snaps.size()));
    if (snaps.size() != 2) return;
    const std::string full = reference(stream(seed, 40), 40).book;
    const std::string older = read_file(snaps[0]), newer = read_file(snaps[1]);
    Sequencer::Recovery info;
    CHECK(recovered_book(path, kWorkers, &info) == full, "clean recovery from snapshot");
    const std::uint64_t newest_seq = info.snapshot_seq;
    CHECK(newest_seq >= 24, "newest snapshot not used");

    const auto damaged = [&](const std::string& bytes, const std::string& what) {
        write_file(snaps[1], bytes);
        const std::string got = recovered_book(path, kWorkers, &info);
        CHECK(got == full, what + ": " + got);
        CHECK(info.snapshot_seq > 0 && info.snapshot_seq < newest_seq, what + ": did not fall back to the older one");
    };
    for (std::size_t at = 0; at < newer.size(); at += g_stride) {
        for (int delta : {0x01, 0x80, 0xff}) {
            std::string bad = newer;
            bad[at] = static_cast<char>(bad[at] ^ delta);
            damaged(bad, "snapshot byte " + std::to_string(at));
        }
    }
    for (std::size_t len = 0; len < newer.size(); len += g_stride) damaged(newer.substr(0, len), "snapshot length " + std::to_string(len));
    std::printf("snapshot damage: %d bytes, 3 values and every length, always the older one\n",
                static_cast<int>(newer.size()));

    write_file(snaps[1], "junk");
    write_file(snaps[0], older.substr(0, older.size() - 1));
    CHECK(recovered_book(path, kWorkers, &info) == full && info.snapshot_seq == 0, "both bad: full replay");
    write_file(snaps[0], older);
    write_file(snaps[1], newer);

    // A good snapshot the journal does not reach: acknowledged records are gone.
    const std::string journal = read_file(path);
    write_file(path, journal.substr(0, kHeaderBytes + 3 * kRecordBytes));
    CHECK(recovered_book(path).rfind("refused", 0) == 0, "journal behind its snapshot accepted");
    fs::remove(path);
    CHECK(recovered_book(path).rfind("refused", 0) == 0, "snapshots without a journal accepted");

    // Another journal's snapshot must not be used.
    fs::remove(path);
    fs::remove(snaps[0]);
    fs::remove(snaps[1]);
    write_journal(path, seed + 1, 40);
    write_file(snaps[1], newer);
    CHECK(recovered_book(path, kWorkers, &info) == reference(stream(seed + 1, 40), 40).book && info.snapshot_seq == 0,
          "a foreign snapshot was used");
}

// ---- 4. write errors, flush errors, second process, order of operations --------------------------------------

// --disk-full <journal>: commits until the file size limit is hit.
int disk_full(const std::string& path) {
    ::signal(SIGXFSZ, SIG_IGN);
    const auto owned = std::make_unique<MatchingEngine>(kWorkers);
    MatchingEngine& engine = *owned;
    Sequencer seq(engine, path);
    const rlimit limit{kHeaderBytes + 25 * kRecordBytes + 30, RLIM_INFINITY};
    if (::setrlimit(RLIMIT_FSIZE, &limit) != 0) return 2;
    std::uint64_t next = 1;
    for (;;) {
        for (int i = 0; i < 4; ++i, ++next) seq.append(command_at(3, next));
        std::uint64_t done = 0;
        const bool ok = seq.commit([&](const Order&, std::uint64_t s) { say("A " + std::to_string(s)), ++done; });
        if (!ok) {
            if (done != 0 || !seq.failed()) return 3;
            if (seq.append(command_at(3, next)) != 0 || seq.commit() || seq.snapshot()) return 4;
            say("B " + settled_dump(engine));
            return 0;
        }
        Event event;
        while (engine.pop_event(event)) {
        }
        if (next > 200) return 5;
    }
}

void test_disk_full_and_flush_error() {
    const std::string path = fresh_dir("full") + "/journal";
    const Run run = run_self({"--disk-full", path});
    CHECK(run.exit_code == 0, "disk full child exit " + std::to_string(run.exit_code));
    const std::vector<Order> sent = stream(3, 40);
    CHECK(!run.lines.empty() && run.lines.back() == "B " + reference(sent, 24).book, "book after disk full");
    CHECK(run.lines.size() == 25, "acknowledged " + std::to_string(run.lines.size()));
    CHECK(recovered_book(path) == reference(sent, 24).book, "after restart, disk full");

    for (const std::string failing : {"flush", "write"}) {
        const std::string p = fresh_dir(failing) + "/journal";
        {
            const auto owned = std::make_unique<MatchingEngine>(kWorkers);
            MatchingEngine& engine = *owned;
            Sequencer seq(engine, p);
            for (std::uint64_t i = 1; i <= 5; ++i) seq.append(command_at(3, i));
            CHECK(seq.commit(), "first batch");
            const std::string before = settled_dump(engine);
            hooks::step = [&](const char* step) { return failing != step; };
            for (std::uint64_t i = 6; i <= 9; ++i) seq.append(command_at(3, i));
            int done = 0;
            CHECK(!seq.commit([&](const Order&, std::uint64_t) { ++done; }), failing + " error ignored");
            CHECK(done == 0, failing + ": acknowledged after an error");
            CHECK(seq.failed() && seq.last_seq() == 5 && seq.append(command_at(3, 10)) == 0, failing + ": not failed");
            hooks::step = nullptr;
            CHECK(settled_dump(engine) == before, failing + ": applied after an error");
        }
        CHECK(recovered_book(p) == reference(sent, 5).book, failing + ": after restart");
    }
}

int open_only(const std::string& path) {
    try {
        const auto owned = std::make_unique<MatchingEngine>(1);
        MatchingEngine& engine = *owned;
        Sequencer seq(engine, path);
        return 0;
    } catch (const std::runtime_error& e) {
        say(e.what());
        return 2;
    }
}

void test_second_process_and_refusals() {
    const std::string path = fresh_dir("two") + "/journal";
    {
        const auto owned = std::make_unique<MatchingEngine>(kWorkers);
        MatchingEngine& engine = *owned;
        Sequencer seq(engine, path);
        const Run other = run_self({"--open", path});
        CHECK(other.exit_code == 2, "a second process opened the journal");
        CHECK(recovered_book(path).rfind("refused", 0) == 0, "a second sequencer opened the journal");
    }
    CHECK(recovered_book(path).empty(), "not released");
    CHECK(recovered_book(path, kWorkers + 1).rfind("refused", 0) == 0, "another configuration accepted");

    // The journal ReplicationLog writes: [u32 length][payload].
    write_file(path, std::string("\0\0\0\x05hello", 9));
    CHECK(recovered_book(path).find("old") != std::string::npos, "old journal: " + recovered_book(path));
    CHECK(read_file(path).size() == 9, "old journal changed");
    write_file(path, "something else entirely, long enough to pass for a header ................");
    CHECK(recovered_book(path).rfind("refused", 0) == 0, "junk accepted");
}

void test_order_of_operations() {
    const std::string path = fresh_dir("order") + "/journal";
    std::string trace;
    hooks::step = [&](const char* step) {
        trace += std::string(step) + " ";
        return true;
    };
    {
        const auto owned = std::make_unique<MatchingEngine>(kWorkers);
        MatchingEngine& engine = *owned;
        Sequencer seq(engine, path);
        CHECK(trace.find("dirsync") != std::string::npos, "new journal's directory not flushed: " + trace);
        CHECK(trace.find("recover-flush") != std::string::npos, "recovered journal not flushed: " + trace);
        trace.clear();
        seq.append(command_at(1, 1));
        CHECK(trace.empty(), "append touched the disk: " + trace);
        seq.commit([&](const Order&, std::uint64_t) { trace += "ack "; });
        CHECK(trace == "write mid-write written flush flushed apply applied ack ", "order: " + trace);
        trace.clear();
        CHECK(seq.snapshot(), "snapshot");
        CHECK(trace == "snap-write snap-mid-write snap-flush snap-rename snap-renamed dirsync ", "order: " + trace);

        // Refused before it is written, as route() refuses it.
        const auto size = fs::file_size(path);
        Order bad = command_at(1, 1);
        RejectReason why{};
        bad.price = 0;
        CHECK(seq.append(bad, &why) == 0 && why == RejectReason::PriceOutOfRange, "price");
        bad = command_at(1, 1);
        bad.qty = 0;
        CHECK(seq.append(bad, &why) == 0 && why == RejectReason::ZeroQty, "qty");
        bad = command_at(1, 1);
        bad.order_id = MatchingEngine::kIssuedIdBase;
        CHECK(seq.append(bad, &why) == 0 && why == RejectReason::ReservedOrderId, "reserved id");
        CHECK(seq.commit() && fs::file_size(path) == size && seq.last_seq() == 1, "a refused command was written");
    }
    // A queue that is full for the moment is retried, not skipped.
    int refusals = 3;
    hooks::step = [&](const char* step) { return std::strcmp(step, "apply") != 0 || refusals-- <= 0; };
    {
        const auto owned = std::make_unique<MatchingEngine>(kWorkers);
        MatchingEngine& engine = *owned;
        Sequencer seq(engine, path);
        for (std::uint64_t i = 2; i <= 20; ++i) seq.append(command_at(1, i));
        refusals = 3;
        int idled = 0;
        CHECK(seq.commit({}, [&] { ++idled; }), "commit");
        CHECK(idled >= 3, "idle not called while the queue was full");
    }
    hooks::step = nullptr;
    CHECK(recovered_book(path) == reference(stream(1, 20), 20).book, "a command was skipped");
}

// ---- review findings ----------------------------------------------------------------------------------------

Order ask_at(std::uint64_t id, std::int64_t price, std::uint32_t qty = 1) { return Order(id, price, qty, Side::ASK, 0); }

// --stopped <journal>: commits more than a stopped engine's queue holds.
int stopped_engine(const std::string& path) {
    ::alarm(20);  // a hang is the failure
    const auto owned = std::make_unique<MatchingEngine>(kWorkers);
    MatchingEngine& engine = *owned;
    Sequencer seq(engine, path);
    engine.stop();
    Order cancel;
    cancel.command = CommandType::Cancel;
    cancel.order_id = 1;
    for (int i = 0; i < 70'000; ++i) seq.append(cancel);
    return !seq.commit() && seq.failed() ? 0 : 2;
}

void test_review_findings() {
    // snapshot() or commit() from inside done would record or apply a state the journal does not have.
    {
        const std::string path = fresh_dir("reentry") + "/journal";
        std::string live;
        {
            const auto owned = std::make_unique<MatchingEngine>(kWorkers);
            MatchingEngine& engine = *owned;
            Sequencer seq(engine, path);
            for (std::uint64_t i = 1; i <= 5; ++i) seq.append(ask_at(i, 100 + static_cast<std::int64_t>(i)));
            CHECK(seq.commit([&](const Order&, std::uint64_t s) {
                if (s != 1) return;
                CHECK(!seq.snapshot(), "snapshot inside a commit");
                seq.append(ask_at(6, 101));
                CHECK(!seq.commit(), "commit inside a commit");
            }), "commit");
            CHECK(seq.commit(), "the command appended from done");
            live = settled_dump(engine);
        }
        CHECK(recovered_book(path) == live, "live and recovered differ after re-entry");
    }
    // A stopped engine still queues commands, so its book is behind the journal: no snapshot of it.
    for (const std::uint64_t every : {std::uint64_t{0}, std::uint64_t{1}}) {
        const std::string path = fresh_dir("unstarted") + "/journal";
        {
            const auto owned = std::make_unique<MatchingEngine>(kWorkers);
            MatchingEngine& engine = *owned;
            Sequencer seq(engine, path, {every});
            seq.append(ask_at(1, 101));
            CHECK(seq.commit(), "commit");
            engine.stop();
            int done = 0;
            for (std::uint64_t i = 2; i <= 5; ++i) seq.append(ask_at(i, 100 + static_cast<std::int64_t>(i)));
            CHECK(seq.commit([&](const Order&, std::uint64_t) { ++done; }) && done == 4, "acknowledged");
            if (every == 0) CHECK(!seq.snapshot(), "snapshot of a stopped engine");
            CHECK(!seq.cancel_issued_orders(), "sweep of a stopped engine");
        }
        CHECK(recovered_book(path) == "S0||1,101,1,0,0;2,102,1,0,0;3,103,1,0,0;4,104,1,0,0;5,105,1,0,0;",
              "acknowledged commands lost, snapshot every " + std::to_string(every) + ": " + recovered_book(path));
    }
    // A throw from done leaves the rest of the batch unapplied: nothing more may run on that book.
    {
        const std::string path = fresh_dir("throws") + "/journal";
        const auto owned = std::make_unique<MatchingEngine>(kWorkers);
        MatchingEngine& engine = *owned;
        Sequencer seq(engine, path);
        for (std::uint64_t i = 1; i <= 3; ++i) seq.append(ask_at(i, 100));
        try {
            seq.commit([](const Order&, std::uint64_t) { throw std::logic_error("done"); });
            CHECK(false, "the exception was swallowed");
        } catch (const std::logic_error&) {
        }
        CHECK(seq.failed() && seq.append(ask_at(4, 100)) == 0 && !seq.snapshot(), "usable after a half-applied batch");
    }
    // A stopped engine must not hang the sequencer: the records are durable and recovery applies them.
    {
        const std::string path = fresh_dir("stopped") + "/journal";
        const Run run = run_self({"--stopped", path});
        CHECK(run.exit_code == 0, "stopped engine: exit " + std::to_string(run.exit_code));
        CHECK(Sequencer::read_journal(path).commands.size() == 70'000, "stopped engine: records");
    }
    // What the codec would not read back must not be written.
    {
        const std::string path = fresh_dir("invalid") + "/journal";
        {
            const auto owned = std::make_unique<MatchingEngine>(kWorkers);
            MatchingEngine& engine = *owned;
            Sequencer seq(engine, path);
            Order bad = ask_at(1, 100);
            bad.side = static_cast<Side>(7);
            CHECK(seq.append(bad) == 0, "an invalid side was accepted");
            CHECK(seq.commit(), "commit");
        }
        CHECK(recovered_book(path).empty(), "journal unreadable after an invalid command: " + recovered_book(path));
    }
    // A snapshot belongs to a whole history, not to its last record.
    {
        const std::string dir = fresh_dir("history");
        const auto make = [&](const std::string& path, std::int64_t first_price, bool snap) {
            const auto owned = std::make_unique<MatchingEngine>(kWorkers);
            MatchingEngine& engine = *owned;
            Sequencer seq(engine, path);
            seq.append(Order(1, first_price, 5, Side::BID, 0));
            seq.append(Order(2, 90, 1, Side::BID, 0));
            CHECK(seq.commit(), "commit");
            if (snap) CHECK(seq.snapshot(), "snapshot");
        };
        make(dir + "/a", 100, true);
        make(dir + "/b", 101, false);
        fs::copy_file(dir + "/a.snap-2", dir + "/b.snap-2");
        CHECK(recovered_book(dir + "/b") == "S0|1,101,5,0,0;2,90,1,0,0;|", "another history's snapshot was used");
    }
    // A snapshot the engine will not take whole (here: one order twice, checksum good) stops the start.
    {
        const std::string path = fresh_dir("twice") + "/journal";
        {
            const auto owned = std::make_unique<MatchingEngine>(kWorkers);
            MatchingEngine& engine = *owned;
            Sequencer seq(engine, path);
            seq.append(ask_at(1, 100));
            CHECK(seq.commit() && seq.snapshot(), "snapshot");
        }
        std::string file = read_file(path + ".snap-1");
        const std::string order = file.substr(84, 54);
        file = file.substr(0, 84) + order + order;
        file[83] = 2;  // the count
        const std::uint32_t crc = durable::crc32(reinterpret_cast<const std::uint8_t*>(file.data()), file.size());
        for (int shift = 24; shift >= 0; shift -= 8) file += static_cast<char>(crc >> shift);
        write_file(path + ".snap-1", file);
        CHECK(recovered_book(path).rfind("refused", 0) == 0, "a refused snapshot order was ignored");
    }
    // Finding 2 (ALPHACORE_FAULT_INJECT): a healthy non-crossing book with the same session_id or account_id
    // on both sides must restore from its snapshot, while crossing orders still trigger the safety check.
    for (const bool by_account : {false, true}) {
        const std::string path = fresh_dir(by_account ? "wash_snap" : "stp_snap") + "/journal";
        const std::uint32_t s1 = by_account ? 0 : 7, s2 = by_account ? 0 : 8;
        const std::uint32_t a1 = by_account ? 9 : 0, a2 = by_account ? 10 : 0;
        {
            const auto owned = std::make_unique<MatchingEngine>(kWorkers);
            MatchingEngine& engine = *owned;
            Sequencer seq(engine, path);
            seq.append(Order(1, 100, 1, Side::BID, 0, 1, s1, a1));
            seq.append(Order(2, 101, 1, Side::BID, 0, 2, s2, a2));  // sits at best bid so ask(3) is accepted
            seq.append(Order(3, 105, 1, Side::ASK, 0, 3, s1, a1));  // non-crossing ask from same session/account
            Order cancel;
            cancel.command = CommandType::Cancel;
            cancel.order_id = 2;
            cancel.symbol_id = 0;
            seq.append(cancel);
            CHECK(seq.commit() && seq.snapshot(), "stp/wash snapshot");
        }
        Sequencer::Recovery info;
        const std::string got = recovered_book(path, kWorkers, &info);
        CHECK(got == "S0|1,100,1,0,0;|3,105,1,0,0;",
              std::string(by_account ? "wash" : "stp") + " snapshot restore: " + got);
        CHECK(info.snapshot_seq > 0, "stp/wash snapshot not used");
#ifdef ALPHACORE_FAULT_INJECT
        // Crossing order from the same session/account must still be refused.
        const auto owned = std::make_unique<MatchingEngine>(1);
        MatchingEngine& engine = *owned;
        engine.start();
        engine.route(Order(10, 100, 1, Side::BID, 0, 1, s1, a1));
        engine.route(Order(11, 100, 1, Side::ASK, 0, 2, s1, a1));  // crosses 100
        engine.stop();
        CHECK(engine.reject_count(RejectReason::SafetyCheck) == 1,
              std::string(by_account ? "wash" : "stp") + " crossing order was not refused");
#endif
    }
    // Finding 3: a power cut on a new journal (zero-extended header) or a single record crossing a 4 KiB
    // page boundary (record #60 at offset 56 + 59 * 68 = 4068) stops the start rather than accepting damaged data.
    {
        const std::string path = fresh_dir("page_cut") + "/journal";
        write_file(path, std::string(kHeaderBytes, '\0'));
        CHECK(recovered_book(path).rfind("refused", 0) == 0, "zero-extended new journal header accepted");
        write_file(path, std::string(16, '\0'));
        CHECK(recovered_book(path).rfind("refused", 0) == 0, "short zero-extended new journal header accepted");

        fs::remove(path);
        write_journal(path, 13, 60);
        const std::string good = read_file(path);
        CHECK(good.size() == kHeaderBytes + 60 * kRecordBytes, "60-record journal size");
        // Record 60 spans [4068, 4136), crossing the 4096-byte page boundary.
        std::string head_zero = good;
        std::fill(head_zero.begin() + 4068, head_zero.begin() + 4096, '\0');
        write_file(path, head_zero);
        CHECK(recovered_book(path).rfind("refused", 0) == 0, "page-crossing record with zeroed first page accepted");
        std::string tail_zero = good;
        std::fill(tail_zero.begin() + 4096, tail_zero.end(), '\0');
        write_file(path, tail_zero);
        CHECK(recovered_book(path).rfind("refused", 0) == 0, "page-crossing record with zeroed second page accepted");
    }
    // Finding 4: a failed flush during recovery refuses that start, while a later start opening a new fd
    // sees the same file and proceeds (documented limit in CRASH_RECOVERY.md).
    {
        const std::string path = fresh_dir("rec_flush") + "/journal";
        write_journal(path, 17, 5);
        hooks::step = [](const char* step) { return std::strcmp(step, "recover-flush") != 0; };
        CHECK(recovered_book(path).rfind("refused", 0) == 0, "failed recover-flush was not refused");
        hooks::step = nullptr;
        CHECK(recovered_book(path) == reference(stream(17, 5), 5).book, "subsequent start did not proceed");
    }
}

// ---- 5. counters, ownership, gateway orders ------------------------------------------------------------------

Order issued(std::uint64_t id, std::uint32_t symbol, std::int64_t price, std::uint32_t qty, Side side,
             std::uint32_t source) {
    Order o(id, price, qty, side, symbol);
    o.source = source;
    return o;
}

void test_counters_and_gateway_orders() {
    for (const bool with_snapshot : {false, true}) {
        const std::string path = fresh_dir("counters") + "/journal";
        std::uint64_t id = 0;
        std::uint32_t source = 0;
        {
            const auto owned = std::make_unique<MatchingEngine>(kWorkers);
            MatchingEngine& engine = *owned;
            Sequencer seq(engine, path);
            source = engine.new_source();
            id = engine.new_order_id();
            const std::uint64_t other = engine.new_order_id();
            SequencerTestAccess::append_issued(seq, issued(id, 1, 100, 10, Side::BID, source));
            SequencerTestAccess::append_issued(seq, issued(other, 1, 100, 10, Side::ASK, source));  // both close
            const std::uint64_t third = engine.new_order_id();
            SequencerTestAccess::append_issued(seq, issued(third, 2, 90, 10, Side::BID, source));
            seq.append(Order(7, 80, 5, Side::BID, 3));  // a caller's own order, not a gateway's
            // The highest id and owner belong to closed orders, so no resting order carries them.
            const std::uint32_t later = engine.new_source();
            const std::uint64_t bid = engine.new_order_id(), ask = engine.new_order_id();
            SequencerTestAccess::append_issued(seq, issued(bid, 1, 100, 1, Side::BID, later));
            SequencerTestAccess::append_issued(seq, issued(ask, 1, 100, 1, Side::ASK, later));
            source = later;
            CHECK(seq.commit(), "commit");
            id = ask;
            CHECK(third < ask, "ids");
            if (with_snapshot) CHECK(seq.snapshot(), "snapshot");
        }
        {
            const auto owned = std::make_unique<MatchingEngine>(kWorkers);
            MatchingEngine& engine = *owned;
            Sequencer seq(engine, path);
            CHECK(engine.new_order_id() > id, "an issued id would be issued again");
            CHECK(engine.new_source() > source, "an owner tag would be issued again");
            CHECK(seq.cancel_issued_orders(), "sweep");
            const std::string book = settled_dump(engine);
            CHECK(book == "S3|7,80,5,0,0;|", "after the sweep: " + book);
            Event event;
            while (engine.pop_event(event)) {
            }
        }
        CHECK(recovered_book(path) == "S3|7,80,5,0,0;|", "the sweep was not journaled");
    }

    // open + filled above 32 bits cannot be restored from a snapshot: none is taken.
    const std::string path = fresh_dir("huge") + "/journal";
    {
        const auto owned = std::make_unique<MatchingEngine>(1);
        MatchingEngine& engine = *owned;
        Sequencer seq(engine, path);
        seq.append(Order(1, 100, 4'000'000'000u, Side::BID, 0));
        seq.append(Order(2, 100, 3'000'000'000u, Side::ASK, 0));
        Order more(1, 100, 4'000'000'000u, Side::BID, 0);
        more.command = CommandType::Replace;
        seq.append(more);
        CHECK(seq.commit(), "commit");
        CHECK(!seq.snapshot(), "snapshot of an order that cannot be restored");
        CHECK(!seq.failed(), "that is not a failure");
    }
}

#ifdef __linux__
// ---- 6. the gateway (Linux only, like the gateway) -----------------------------------------------------------

// --gateway <journal> <port> <books per worker> [hook_mode]: serves until killed.
// hook_mode: "-" normal, "kill-write" SIGKILL on first commit write, "fail-flush" fail first commit flush,
// "full-queue" fail apply 5 times before succeeding, "stop-engine" stop engine before first apply.
int gateway_child(const std::string& path, std::uint16_t port, std::size_t books, const std::string& hook_mode = "-") {
    const auto owned = std::make_unique<MatchingEngine>(kWorkers, 1, 100'000'001, 1, 0, books);
    MatchingEngine& engine = *owned;
    int apply_fails = 5;
    if (hook_mode == "kill-write") {
        hooks::step = [](const char* step) {
            if (std::strcmp(step, "write") == 0) ::raise(SIGKILL);
            return true;
        };
    } else if (hook_mode == "fail-flush") {
        hooks::step = [](const char* step) { return std::strcmp(step, "flush") != 0; };
    } else if (hook_mode == "full-queue") {
        hooks::step = [&](const char* step) {
            if (std::strcmp(step, "apply") == 0 && apply_fails > 0) {
                --apply_fails;
                return false;
            }
            return true;
        };
    } else if (hook_mode == "stop-engine") {
        hooks::step = [&](const char* step) {
            if (std::strcmp(step, "apply") == 0) {
                engine.stop();
                return false;
            }
            return true;
        };
    }
    Sequencer seq(engine, path);
    Gateway gateway(engine, port, 1, true, &seq);
    gateway.start();
    say("R " + settled_dump(engine));
    for (;;) ::pause();
}

struct Server {
    pid_t pid;
    std::string first_line;
};

Server start_gateway(const std::string& path, std::uint16_t port, std::size_t books = 16384,
                     const std::string& hook_mode = "-") {
    int fds[2];
    if (::pipe(fds) != 0) std::abort();
    const std::string p = std::to_string(port), b = std::to_string(books);
    const pid_t pid = ::fork();
    if (pid == 0) {
        ::dup2(fds[1], 1);
        ::execl(g_self.c_str(), g_self.c_str(), "--gateway", path.c_str(), p.c_str(), b.c_str(), hook_mode.c_str(),
                nullptr);
        ::_exit(127);
    }
    ::close(fds[1]);
    std::string line;
    char c = 0;
    while (::read(fds[0], &c, 1) == 1 && c != '\n') line += c;
    ::close(fds[0]);
    return {pid, line};
}

void kill_server(const Server& s) {
    ::kill(s.pid, SIGKILL);
    ::waitpid(s.pid, nullptr, 0);
}

int connect_to(std::uint16_t port) {
    for (int i = 0; i < 200; ++i) {
        const int fd = ::socket(AF_INET, SOCK_STREAM, 0);
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(port);
        ::inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
        if (::connect(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) == 0) {
            const timeval patience{5, 0};
            ::setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &patience, sizeof(patience));
            return fd;
        }
        ::close(fd);
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    return -1;
}

// Sends `msgs`, then reads until `what` has arrived `n` times.
bool ask(int fd, const std::string& msgs, const std::string& what, int n) {
    if (::send(fd, msgs.data(), msgs.size(), 0) != static_cast<ssize_t>(msgs.size())) return false;
    std::string replies;
    char buf[4096];
    for (;;) {
        int seen = 0;
        for (auto at = replies.find(what); at != std::string::npos; at = replies.find(what, at + 1)) ++seen;
        if (seen >= n) return true;
        const ssize_t r = ::recv(fd, buf, sizeof(buf), 0);
        if (r <= 0) return false;
        replies.append(buf, static_cast<std::size_t>(r));
    }
}

std::string fix(const std::string& type, const std::string& id, const std::string& rest) {
    return "35=" + type + "\x01" "11=" + id + "\x01" + rest + "54=1\x01" "55=ABC\x01" "10=000\x01";
}

void test_gateway() {
    const std::string path = fresh_dir("gateway") + "/journal";
    const auto port = static_cast<std::uint16_t>(20000 + ::getpid() % 20000);
    const auto records = [&] { return Sequencer::read_journal(path).commands.size(); };
    Server server = start_gateway(path, port);
    const int fd = connect_to(port);
    CHECK(fd >= 0, "cannot connect");
    std::string msgs;
    for (int i = 1; i <= 20; ++i)
        msgs += fix("D", "o" + std::to_string(i), "38=5\x01" "44=" + std::to_string(100 + i) + "\x01");
    CHECK(ask(fd, msgs, "39=0\x01", 20), "20 orders not acknowledged");
    CHECK(ask(fd, fix("G", "r1", "41=o1\x01" "38=7\x01" "44=99\x01"), "39=5\x01", 1), "replace not answered");
    CHECK(records() == 21, "replace not journaled");
    CHECK(ask(fd, fix("F", "c2", "41=o2\x01"), "39=4\x01", 1), "cancel not answered");
    CHECK(records() == 22, "cancel not journaled");

    // A connection that goes away while the gateway runs: its order is cancelled, through the journal.
    const int other = connect_to(port);
    CHECK(ask(other, fix("D", "x", "38=1\x01" "44=50\x01"), "39=0\x01", 1), "second connection");
    ::close(other);
    for (int i = 0; i < 300 && records() < 24; ++i) std::this_thread::sleep_for(std::chrono::milliseconds(10));
    CHECK(records() == 24, "disconnect cancel not journaled: " + std::to_string(records()));

    // Killed the moment the acknowledgement arrives: the order is in the journal.
    CHECK(ask(fd, fix("D", "last", "38=1\x01" "44=51\x01"), "39=0\x01", 1), "last order");
    kill_server(server);
    ::close(fd);
    CHECK(records() == 25, "acknowledged orders not in the journal: " + std::to_string(records()));

    server = start_gateway(path, port);
    CHECK(server.first_line == "R ", "orders of dead connections were not cancelled: " + server.first_line);
    kill_server(server);
    CHECK(records() == 25 + 20, "the cancels of recovered orders were not journaled: " + std::to_string(records()));
}

// Every order the engine refuses after its acknowledgement is reported, even more than its reject queue holds.
void test_gateway_rejects() {
    constexpr int kConnections = 80, kEach = 1000;  // 80,000 orders; the queue holds 65,536
    const std::string path = fresh_dir("rejects") + "/journal";
    const auto port = static_cast<std::uint16_t>(20000 + (::getpid() + 1) % 20000);
    const Server server = start_gateway(path, port, 1);  // one book per worker: two orders can rest
    std::vector<int> fds;
    for (int c = 0; c < kConnections; ++c) fds.push_back(connect_to(port));
    CHECK(ask(fds.back(), fix("D", "warm", "38=1\x01" "44=1\x01"), "39=0\x01", 1), "not serving");
    ::kill(server.pid, SIGSTOP);  // so that everything is waiting when it polls again
    for (int c = 0; c < kConnections; ++c) {
        std::string msgs;
        for (int i = 0; i < kEach; ++i)
            msgs += "35=D\x01" "11=" + std::to_string(i) + "\x01" "38=1\x01" "44=5\x01" "54=1\x01" "55=S" +
                    std::to_string(c * kEach + i) + "\x01" "10=000\x01";
        CHECK(::send(fds[static_cast<std::size_t>(c)], msgs.data(), msgs.size(), 0) ==
                  static_cast<ssize_t>(msgs.size()), "send");
    }
    ::kill(server.pid, SIGCONT);
    long accepted = 0, rejected = 0;
    for (const int fd : fds) {
        std::string replies;
        char buf[65536];
        long acks = 0, rejects = 0;
        std::size_t seen = 0;
        // Until all are here, or 5 s of silence (the one connection whose order took the last book).
        while (acks < kEach || rejects < kEach) {
            const ssize_t r = ::recv(fd, buf, sizeof(buf), 0);
            if (r <= 0) break;
            replies.append(buf, static_cast<std::size_t>(r));
            for (auto at = replies.find("39=", seen); at != std::string::npos && at + 3 < replies.size();
                 at = replies.find("39=", at + 1)) {
                if (replies[at + 3] == '0') ++acks;
                if (replies[at + 3] == '8') ++rejects;
                seen = at + 1;
            }
        }
        accepted += acks;
        rejected += rejects;
        ::close(fd);
    }
    kill_server(server);
    CHECK(accepted == kConnections * kEach, "accepted " + std::to_string(accepted));
    // "warm" took one of the two books.
    CHECK(rejected == kConnections * kEach - 1, "rejected " + std::to_string(rejected) + " of " +
                                                    std::to_string(kConnections * kEach - 1));
}

// Reads until EOF or timeout.
std::string read_until_close(int fd) {
    std::string out;
    char buf[4096];
    for (;;) {
        const ssize_t r = ::recv(fd, buf, sizeof(buf), 0);
        if (r <= 0) break;
        out.append(buf, static_cast<std::size_t>(r));
    }
    return out;
}

// Reads until `count` replies (each ending in "39=X\x01") have arrived.
std::vector<std::string> read_replies(int fd, std::size_t count) {
    std::string raw;
    std::vector<std::string> out;
    char buf[4096];
    while (out.size() < count) {
        const ssize_t r = ::recv(fd, buf, sizeof(buf), 0);
        if (r <= 0) break;
        raw.append(buf, static_cast<std::size_t>(r));
        for (;;) {
            const auto pos = raw.find("39=");
            if (pos == std::string::npos) break;
            const auto end = raw.find('\x01', pos);
            if (end == std::string::npos) break;
            out.push_back(raw.substr(0, end + 1));
            raw.erase(0, end + 1);
        }
    }
    return out;
}

// Finding 1: no reply may show the effect of an uncommitted command; refusals wait for commit(), stay in order,
// and are never released if commit() fails or the process is killed before commit().
void test_gateway_uncommitted_refusals() {
    const auto base_port = static_cast<std::uint16_t>(20000 + (::getpid() + 7) % 20000);
    const std::string bad_cancel =
        "35=F\x01" "11=c1\x01" "41=o1\x01" "54=2\x01" "55=ABC\x01" "10=000\x01";  // wrong side
    const std::string bad_replace =
        "35=G\x01" "11=r1\x01" "41=o1\x01" "38=5\x01" "44=100\x01" "54=2\x01" "55=ABC\x01" "10=000\x01";
    const std::string new_o1 = fix("D", "o1", "38=5\x01" "44=100\x01");

    // 1. Kill at commit write (and fail at commit flush): client must hear nothing while journal has 0 commands.
    struct Case {
        const char* name;
        std::string payload;
        const char* mode;
    };
    const std::vector<Case> kill_cases = {
        {"bad-cancel-kill", new_o1 + bad_cancel, "kill-write"},
        {"bad-replace-kill", new_o1 + bad_replace, "kill-write"},
        {"dup-id-kill", new_o1 + new_o1, "kill-write"},
        {"bad-cancel-flush-fail", new_o1 + bad_cancel, "fail-flush"},
        {"bad-replace-flush-fail", new_o1 + bad_replace, "fail-flush"},
        {"dup-id-flush-fail", new_o1 + new_o1, "fail-flush"},
    };
    std::uint16_t port = base_port;
    for (const auto& c : kill_cases) {
        const std::string path = fresh_dir(std::string("gw_") + c.name) + "/journal";
        const Server server = start_gateway(path, port++, 16384, c.mode);
        const int fd = connect_to(static_cast<std::uint16_t>(port - 1));
        CHECK(fd >= 0, std::string(c.name) + ": connect");
        CHECK(::send(fd, c.payload.data(), c.payload.size(), 0) == static_cast<ssize_t>(c.payload.size()),
              std::string(c.name) + ": send");
        const std::string replies = read_until_close(fd);
        ::close(fd);
        if (std::strcmp(c.mode, "kill-write") == 0) {
            ::waitpid(server.pid, nullptr, 0);
        } else {
            kill_server(server);
        }
        CHECK(replies.empty(), std::string(c.name) + ": client told before commit: " + replies);
        CHECK(Sequencer::read_journal(path).commands.empty(), std::string(c.name) + ": journal not empty");
        CHECK(recovered_book(path).empty(), std::string(c.name) + ": recovered book not empty");
    }

    // 2. Normal commit: every request gets one answer in order (cancel, replace, dup id, bad new, heartbeat, disconnect).
    const std::string path = fresh_dir("gw_order") + "/journal";
    const Server server = start_gateway(path, port++);
    const int fd = connect_to(static_cast<std::uint16_t>(port - 1));
    CHECK(fd >= 0, "order: connect");

    const std::string hb = "35=0\x01" "10=000\x01";
    const std::string batch =
        new_o1 + bad_cancel +
        fix("D", "o2", "38=5\x01" "44=101\x01") +
        "35=G\x01" "11=r2\x01" "41=o2\x01" "38=5\x01" "44=101\x01" "54=2\x01" "55=ABC\x01" "10=000\x01" +
        fix("D", "o3", "38=5\x01" "44=102\x01") + fix("D", "o3", "38=5\x01" "44=102\x01") +
        fix("D", "o4", "38=5\x01" "44=103\x01") + fix("D", "o5", "38=5\x01" "44=0\x01") +
        hb + fix("D", "o6", "38=5\x01" "44=104\x01") +
        "35=F\x01" "11=c6\x01" "41=o6\x01" "54=2\x01" "55=ABC\x01" "10=000\x01";
    CHECK(::send(fd, batch.data(), batch.size(), 0) == static_cast<ssize_t>(batch.size()), "order: send");
    const auto replies = read_replies(fd, 10);
    CHECK(replies.size() == 10, "order: expected 10 replies, got " + std::to_string(replies.size()));
    if (replies.size() == 10) {
        CHECK(replies[0].find("11=o1\x01") != std::string::npos && replies[0].find("39=0\x01") != std::string::npos, "r0");
        CHECK(replies[1].find("35=9\x01") != std::string::npos && replies[1].find("11=c1\x01") != std::string::npos &&
                  replies[1].find("39=0\x01") != std::string::npos, "r1");
        CHECK(replies[2].find("11=o2\x01") != std::string::npos && replies[2].find("39=0\x01") != std::string::npos, "r2");
        CHECK(replies[3].find("35=9\x01") != std::string::npos && replies[3].find("11=r2\x01") != std::string::npos &&
                  replies[3].find("39=0\x01") != std::string::npos, "r3");
        CHECK(replies[4].find("11=o3\x01") != std::string::npos && replies[4].find("39=0\x01") != std::string::npos, "r4");
        CHECK(replies[5].find("11=o3\x01") != std::string::npos && replies[5].find("39=8\x01") != std::string::npos, "r5");
        CHECK(replies[6].find("11=o4\x01") != std::string::npos && replies[6].find("39=0\x01") != std::string::npos, "r6");
        CHECK(replies[7].find("11=o5\x01") != std::string::npos && replies[7].find("39=8\x01") != std::string::npos, "r7");
        CHECK(replies[8].find("11=o6\x01") != std::string::npos && replies[8].find("39=0\x01") != std::string::npos, "r8");
        CHECK(replies[9].find("35=9\x01") != std::string::npos && replies[9].find("11=c6\x01") != std::string::npos &&
                  replies[9].find("39=0\x01") != std::string::npos, "r9");
    }

    // Disconnect while a refusal is held: no crash, order is journaled and orphan-cancelled.
    const int disc = connect_to(static_cast<std::uint16_t>(port - 1));
    CHECK(disc >= 0, "disc: connect");
    const std::string disc_msgs =
        fix("D", "d1", "38=1\x01" "44=105\x01") +
        "35=F\x01" "11=dc1\x01" "41=d1\x01" "54=2\x01" "55=ABC\x01" "10=000\x01";
    CHECK(::send(disc, disc_msgs.data(), disc_msgs.size(), 0) == static_cast<ssize_t>(disc_msgs.size()), "disc: send");
    ::close(disc);
    const auto records = [&] { return Sequencer::read_journal(path).commands.size(); };
    // 5 accepted orders on fd + d1 + d1's orphan cancel = 7
    for (int i = 0; i < 300 && records() < 7; ++i) std::this_thread::sleep_for(std::chrono::milliseconds(10));
    CHECK(records() == 7, "disc: expected 7 records, got " + std::to_string(records()));

    ::close(fd);
    kill_server(server);

    // 3. Many clients simultaneously sending New + BadCancel + BadReplace + DupNew.
    {
        const std::string mpath = fresh_dir("gw_many") + "/journal";
        const Server mserver = start_gateway(mpath, port++);
        constexpr int kClients = 8;
        std::vector<int> cfds;
        for (int c = 0; c < kClients; ++c) {
            const int cfd = connect_to(static_cast<std::uint16_t>(port - 1));
            CHECK(cfd >= 0, "many: connect");
            cfds.push_back(cfd);
        }
        for (int c = 0; c < kClients; ++c) {
            const std::string tag = "m" + std::to_string(c);
            const std::string payload =
                fix("D", tag, "38=5\x01" "44=100\x01") +
                "35=F\x01" "11=c" + tag + "\x01" "41=" + tag + "\x01" "54=2\x01" "55=ABC\x01" "10=000\x01" +
                "35=G\x01" "11=r" + tag + "\x01" "41=" + tag + "\x01" "38=5\x01" "44=100\x01" "54=2\x01" "55=ABC\x01" "10=000\x01" +
                fix("D", tag, "38=5\x01" "44=100\x01");
            CHECK(::send(cfds[static_cast<std::size_t>(c)], payload.data(), payload.size(), 0) ==
                      static_cast<ssize_t>(payload.size()), "many: send");
        }
        for (int c = 0; c < kClients; ++c) {
            const std::string tag = "m" + std::to_string(c);
            const auto reps = read_replies(cfds[static_cast<std::size_t>(c)], 4);
            CHECK(reps.size() == 4, "many: expected 4 replies");
            if (reps.size() == 4) {
                CHECK(reps[0].find("11=" + tag + "\x01") != std::string::npos && reps[0].find("39=0\x01") != std::string::npos, "many r0");
                CHECK(reps[1].find("35=9\x01") != std::string::npos && reps[1].find("39=0\x01") != std::string::npos, "many r1");
                CHECK(reps[2].find("35=9\x01") != std::string::npos && reps[2].find("39=0\x01") != std::string::npos, "many r2");
                CHECK(reps[3].find("11=" + tag + "\x01") != std::string::npos && reps[3].find("39=8\x01") != std::string::npos, "many r3");
            }
            ::close(cfds[static_cast<std::size_t>(c)]);
        }
        kill_server(mserver);
    }

    // 4. Full queue during apply: retries without dropping or reordering held refusals.
    {
        const std::string qpath = fresh_dir("gw_fullq") + "/journal";
        const Server qserver = start_gateway(qpath, port++, 16384, "full-queue");
        const int qfd = connect_to(static_cast<std::uint16_t>(port - 1));
        CHECK(qfd >= 0, "fullq: connect");
        const std::string payload = new_o1 + bad_cancel;
        CHECK(::send(qfd, payload.data(), payload.size(), 0) == static_cast<ssize_t>(payload.size()), "fullq: send");
        const auto reps = read_replies(qfd, 2);
        CHECK(reps.size() == 2, "fullq: expected 2 replies, got " + std::to_string(reps.size()));
        if (reps.size() == 2) {
            CHECK(reps[0].find("11=o1\x01") != std::string::npos && reps[0].find("39=0\x01") != std::string::npos, "fullq r0");
            CHECK(reps[1].find("35=9\x01") != std::string::npos && reps[1].find("39=0\x01") != std::string::npos, "fullq r1");
        }
        ::close(qfd);
        kill_server(qserver);
    }

    // 5. Stopped engine during apply: commit fails, held refusal is not released, gateway closes connection cleanly.
    {
        const std::string spath = fresh_dir("gw_stop") + "/journal";
        const Server sserver = start_gateway(spath, port++, 16384, "stop-engine");
        const int sfd = connect_to(static_cast<std::uint16_t>(port - 1));
        CHECK(sfd >= 0, "stop-engine: connect");
        const std::string payload = new_o1 + bad_cancel;
        CHECK(::send(sfd, payload.data(), payload.size(), 0) == static_cast<ssize_t>(payload.size()), "stop-engine: send");
        const std::string reps = read_until_close(sfd);
        ::close(sfd);
        kill_server(sserver);
        CHECK(reps.empty(), "stop-engine: client received reply after failed commit: " + reps);
        CHECK(Sequencer::read_journal(spath).commands.size() == 1, "stop-engine: flushed command missing");
    }
}
#endif

// ---- 7. a million commands (information only) ----------------------------------------------------------------

void million() {
    const std::string path = fresh_dir("million") + "/journal";
    constexpr std::size_t kCount = 1'000'000;
    const auto build = [&](std::uint64_t every) {
        fs::remove_all(fs::path(path).parent_path());
        fs::create_directories(fs::path(path).parent_path());
        const auto owned = std::make_unique<MatchingEngine>(kWorkers);
        MatchingEngine& engine = *owned;
        Sequencer seq(engine, path, {every});
        Event event;
        for (std::size_t i = 1; i <= kCount; ++i) {
            seq.append(command_at(42, i));
            if (i % 1000 == 0) {
                seq.commit();
                while (engine.pop_event(event)) {
                }
            }
        }
    };
    for (const std::uint64_t every : {std::uint64_t{0}, std::uint64_t{300'000}}) {
        build(every);
        // A fresh process, so that its peak memory is recovery's alone.
        const Run run = run_self({"--recover", path});
        for (const auto& line : run.lines)
            std::printf("%s (snapshot every %llu)\n", line.c_str(), static_cast<unsigned long long>(every));
    }
}

int recover_timed(const std::string& path) {
    const auto start = std::chrono::steady_clock::now();
    const auto owned = std::make_unique<MatchingEngine>(kWorkers);
    MatchingEngine& engine = *owned;
    Sequencer seq(engine, path);
    const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
    rusage usage{};
    ::getrusage(RUSAGE_SELF, &usage);
#ifdef __APPLE__
    const double mib = static_cast<double>(usage.ru_maxrss) / (1024 * 1024);
#else
    const double mib = static_cast<double>(usage.ru_maxrss) / 1024;
#endif
    char line[256];
    std::snprintf(line, sizeof(line),
                  "recovery: %llu commands, %llu replayed, %.0f ms, peak %.0f MiB, journal %llu MB",
                  static_cast<unsigned long long>(seq.last_seq()),
                  static_cast<unsigned long long>(seq.recovery().replayed), ms, mib,
                  static_cast<unsigned long long>(fs::file_size(path) / 1'000'000));
    say(line);
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    g_self = fs::absolute(argv[0]).string();
    const std::string mode = argc > 1 ? argv[1] : "";
    if (mode == "--child") return child(argv + 2);
    if (mode == "--disk-full") return disk_full(argv[2]);
    if (mode == "--open") return open_only(argv[2]);
    if (mode == "--stopped") return stopped_engine(argv[2]);
    if (mode == "--recover") return recover_timed(argv[2]);
#ifdef __linux__
    if (mode == "--gateway")
        return gateway_child(argv[2], static_cast<std::uint16_t>(std::stoi(argv[3])), std::stoull(argv[4]),
                             argc > 5 ? argv[5] : "-");
#endif

    std::uint64_t seed = 1;
    int scenarios = 110;
    for (int i = 1; i + 1 < argc; i += 2) {
        if (std::string(argv[i]) == "--seed") seed = std::stoull(argv[i + 1]);
        if (std::string(argv[i]) == "--scenarios") scenarios = std::stoi(argv[i + 1]);
        if (std::string(argv[i]) == "--stride") g_stride = std::stoul(argv[i + 1]);
    }
    std::string pattern = (fs::temp_directory_path() / "crash_recovery.XXXXXX").string();
    if (::mkdtemp(pattern.data()) == nullptr) return 2;
    g_dir = pattern;

#ifdef __linux__
    if (mode == "--gateway-only") {
        test_gateway();
        test_gateway_uncommitted_refusals();
        test_gateway_rejects();
    } else
#endif
    if (mode == "--million") {
        million();
    } else {
        const auto run = [](const char* name, const std::function<void()>& test) {
            const int before = failures;
            try {
                test();
            } catch (const std::exception& e) {
                std::printf("FAIL %s threw: %s\n", name, e.what());
                ++failures;
            }
            std::printf("%s %s\n", failures == before ? "PASS" : "FAIL", name);
            std::fflush(stdout);
        };
        run("order of operations", test_order_of_operations);
        run("counters and gateway orders", test_counters_and_gateway_orders);
        run("disk full and flush error", test_disk_full_and_flush_error);
        run("second process and refusals", test_second_process_and_refusals);
        run("corrupt journal", test_corrupt_journal);
        run("corrupt snapshot", test_corrupt_snapshot);
        run("review findings", test_review_findings);
        run("kill during recovery", test_kill_during_recovery);
        run("random kills", [&] { test_random_kills(seed, scenarios); });
#ifdef __linux__
        run("gateway", test_gateway);
        run("gateway uncommitted refusals", test_gateway_uncommitted_refusals);
        // 80,000 orders are too slow under a sanitizer, and what is tested is a count: Release only.
        if (g_stride == 1) run("gateway rejects", test_gateway_rejects);
#endif
    }
    if (failures == 0) fs::remove_all(g_dir);
    else std::printf("%d failures; files in %s\n", failures, g_dir.c_str());
    return failures == 0 ? 0 : 1;
}
