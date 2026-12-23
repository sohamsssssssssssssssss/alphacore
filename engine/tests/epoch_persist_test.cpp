// The persisted epoch (engine/EPOCH_PERSISTENCE.md). Each case runs in a forked child under an alarm()
// watchdog. Linux and macOS. Needs ALPHACORE_TEST_HOOKS.
// Usage: epoch_persist_test [case-name-substring]

#include <fcntl.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#include <atomic>
#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <map>
#include <mutex>
#include <random>
#include <string>
#include <thread>
#include <vector>

#include "../src/heartbeat.hpp"
#include "../src/replication.hpp"

namespace {

const char* g_self = nullptr;  // argv[0], for exec'd children

#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            std::printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);    \
            std::fflush(stdout);                                             \
            return false;                                                    \
        }                                                                    \
    } while (0)

struct TempDir {
    std::string dir;
    TempDir() {
        char tmpl[] = "/tmp/alphacore_epoch_XXXXXX";
        if (!::mkdtemp(tmpl)) std::exit(2);
        dir = tmpl;
    }
    ~TempDir() {
        ::chmod(dir.c_str(), 0700);
        for (const char* f : {"/epoch", "/epoch.lock", "/epoch.tmp", "/log", "/journal"}) {
            ::unlink((dir + f).c_str());
        }
        ::rmdir(dir.c_str());
    }
    std::string file(const char* name = "epoch") const { return dir + "/" + name; }
};

bool wait_for(const std::function<bool()>& cond, int ms = 5000) {
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(ms);
    while (std::chrono::steady_clock::now() < deadline) {
        if (cond()) return true;
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
    return cond();
}

std::vector<std::uint8_t> slurp(const std::string& path) {
    std::vector<std::uint8_t> out;
    if (FILE* f = std::fopen(path.c_str(), "rb")) {
        int c;
        while ((c = std::fgetc(f)) != EOF) out.push_back(static_cast<std::uint8_t>(c));
        std::fclose(f);
    }
    return out;
}

void spit(const std::string& path, const std::vector<std::uint8_t>& bytes) {
    FILE* f = std::fopen(path.c_str(), "wb");
    if (!f) std::exit(2);
    if (!bytes.empty()) std::fwrite(bytes.data(), 1, bytes.size(), f);
    std::fclose(f);
}

std::uint32_t crc32(const std::uint8_t* p, std::size_t n) {
    std::uint32_t c = 0xffffffffu;
    while (n--) {
        c ^= *p++;
        for (int i = 0; i < 8; ++i) c = (c >> 1) ^ (0xedb88320u & (0u - (c & 1u)));
    }
    return ~c;
}

bool refuses(std::uint32_t node, const std::string& path, bool new_node = false) {
    try {
        LeaderLease l(node, EpochFile{path, new_node});
    } catch (const std::exception& e) {
        std::printf("  refused: %s\n", e.what());
        return true;
    }
    return false;
}

// Makes a node's file hold `epoch`.
void create(std::uint32_t node, const std::string& path, std::uint64_t epoch = 0) {
    LeaderLease l(node, EpochFile{path, true});
    if (epoch) l.accept(epoch);
}

void fail_at(const std::string& point, int err = ENOSPC) {
    epoch_test_hooks::at = [point, err](const char* p, std::uint64_t) { return point == p ? err : 0; };
}

// ── restarts ─────────────────────────────────────────────────────────

bool restart_gets_higher_epoch() {
    TempDir t;
    {
        LeaderLease a(0, EpochFile{t.file(), true});
        CHECK(a.promote() == 2);
    }
    LeaderLease a(0, EpochFile{t.file()});
    CHECK(!a.is_primary());
    CHECK(a.promote() > 2);
    return true;
}

bool heard_epoch_survives_restart() {
    TempDir t;
    create(1, t.file(), 4);
    LeaderLease b(1, EpochFile{t.file()});
    CHECK(b.max_seen() == 4);
    CHECK(!b.accept(2));
    return true;
}

bool restarted_node_rejects_old_epoch() {
    TempDir t;
    {
        LeaderLease b(1, EpochFile{t.file(), true});
        CHECK(b.accept(2));
        CHECK(b.promote() == 3);
    }
    LeaderLease b(1, EpochFile{t.file()});
    LeaderLease a(0, kUnsafeForRestarts);  // the deposed primary: never heard of epoch 3
    CHECK(a.promote() == 2);
    std::atomic<int> applied{0};
    BackupReceiver rx(b);
    rx.set_apply_handler([&](const std::vector<std::uint8_t>&) { applied.fetch_add(1); });
    rx.listen(19861);
    CHECK(wait_for([&] { return rx.is_listening(); }));
    ReplicationLog log(t.file("journal"), a);
    CHECK(wait_for([&] { return log.connect_to_backup("127.0.0.1", 19861); }));
    const std::uint8_t payload[16] = {};
    CHECK(log.append(payload, sizeof(payload)));
    CHECK(wait_for([&] { return applied.load() + rx.rejected_stale() > 0; }));
    CHECK(applied.load() == 0);
    CHECK(rx.rejected_stale() == 1);
    return true;
}

// ── save before act ──────────────────────────────────────────────────

bool saved_before_acting() {
    TempDir t;
    LeaderLease b(1, EpochFile{t.file(), true});
    std::string events;
    bool early = false;
    epoch_test_hooks::at = [&](const char* p, std::uint64_t) {
        events += std::string(p) + " ";
        early |= b.is_primary() || b.current_epoch().has_value();
        return 0;
    };
    const std::string save = "write flush_file rename flush_dir saved ";
    CHECK(b.accept_and_apply(4, [&] { events += "apply "; }));
    CHECK(events == save + "apply ");
    events.clear();
    CHECK(b.promote() == 5);
    CHECK(events == save);
    CHECK(!early);
    return true;
}

bool same_epoch_heartbeat_no_disk() {
    TempDir t;
    LeaderLease b(1, EpochFile{t.file(), true});
    CHECK(b.accept(4));
    int calls = 0;
    epoch_test_hooks::at = [&](const char*, std::uint64_t) { return ++calls, 0; };
    for (int i = 0; i < 1000; ++i) CHECK(b.accept(4));
    CHECK(calls == 0);
    CHECK(b.accept(6));
    CHECK(calls > 0);  // the hook does see a higher epoch
    return true;
}

bool load_flushes_before_trusting() {
    TempDir t;
    create(0, t.file(), 3);
    std::string events;
    epoch_test_hooks::at = [&](const char* p, std::uint64_t) { return events += std::string(p) + " ", 0; };
    LeaderLease a(0, EpochFile{t.file()});
    CHECK(events == "flush_file flush_dir ");
    return true;
}

bool load_refuses_if_flush_fails() {
    TempDir t;
    create(0, t.file(), 3);
    fail_at("flush_file", EIO);
    CHECK(refuses(0, t.file()));
    fail_at("flush_dir", EIO);
    CHECK(refuses(0, t.file()));
    return true;
}

bool readers_do_not_wait_for_a_save() {
    TempDir t;
    LeaderLease a(0, EpochFile{t.file(), true});
    CHECK(a.promote() == 2);
    std::atomic<bool> in_save{false}, release{false};
    epoch_test_hooks::at = [&](const char* p, std::uint64_t) {
        if (std::string(p) == "flush_file") {
            in_save = true;
            wait_for([&] { return release.load(); });
        }
        return 0;
    };
    std::thread hb([&] { a.accept(3); });
    CHECK(wait_for([&] { return in_save.load(); }));
    const auto start = std::chrono::steady_clock::now();
    const bool stepped_down_already = !a.is_primary() && !a.current_epoch();
    (void)a.max_seen();
    const auto took = std::chrono::steady_clock::now() - start;
    release = true;
    hb.join();
    CHECK(took < std::chrono::seconds(1));
    CHECK(stepped_down_already);
    return true;
}

// ── bad files ────────────────────────────────────────────────────────

bool refused_and_untouched(const std::string& path, const std::vector<std::uint8_t>& bytes) {
    spit(path, bytes);
    return refuses(1, path) && refuses(1, path, true) && slurp(path) == bytes;
}

bool corrupt_file_refused() {
    TempDir t;
    create(1, t.file(), 4);
    const auto good = slurp(t.file());
    CHECK(good.size() == 24);
    for (std::size_t i = 0; i < good.size(); ++i) {
        auto bad = good;
        bad[i] ^= 1;
        CHECK(refused_and_untouched(t.file(), bad));
    }
    for (std::size_t i : {3u, 7u}) {  // wrong magic, wrong version, both with a correct checksum
        auto bad = good;
        bad[i] ^= 2;
        const std::uint32_t c = crc32(bad.data(), 20);
        for (int k = 0; k < 4; ++k) bad[20 + k] = static_cast<std::uint8_t>(c >> (8 * (3 - k)));
        CHECK(refused_and_untouched(t.file(), bad));
    }
    spit(t.file(), good);
    CHECK(!refuses(1, t.file()));
    return true;
}

bool truncated_or_long_file_refused() {
    TempDir t;
    create(1, t.file(), 4);
    const auto good = slurp(t.file());
    CHECK(good.size() == 24);
    for (std::size_t n = 0; n < good.size(); ++n) {  // includes the empty file
        CHECK(refused_and_untouched(t.file(), {good.begin(), good.begin() + static_cast<long>(n)}));
    }
    auto longer = good;
    longer.push_back(0);
    CHECK(refused_and_untouched(t.file(), longer));
    return true;
}

bool wrong_node_refused() {
    TempDir t;
    create(0, t.file(), 2);
    CHECK(refuses(1, t.file()));
    CHECK(!refuses(0, t.file()));
    return true;
}

bool missing_file_needs_new_node() {
    TempDir t;
    CHECK(refuses(0, t.file()));
    spit(t.file("epoch.tmp"), {1, 2, 3});  // left by a killed save; never read
    CHECK(refuses(0, t.file()));
    CHECK(!refuses(0, t.file(), true));
    CHECK(!refuses(0, t.file()));      // the new node left a file behind
    CHECK(refuses(0, t.file(), true));  // and it is never reset
    return true;
}

bool unreadable_file_refused() {
    if (::geteuid() == 0) return std::puts("  SKIP: running as root"), true;
    TempDir t;
    create(0, t.file(), 2);
    ::chmod(t.file().c_str(), 0);
    CHECK(refuses(0, t.file()));
    return true;
}

// A relative path would follow chdir() to a different file, lock and all.
bool relative_path_refused() {
    TempDir t;
    CHECK(::chdir(t.dir.c_str()) == 0);
    CHECK(refuses(0, "epoch", true));
    return true;
}

// The first save would rename a regular file over the link and split the node's history in two.
bool symlinked_file_refused() {
    TempDir t;
    create(0, t.file(), 2);
    CHECK(::symlink(t.file().c_str(), t.file("log").c_str()) == 0);
    CHECK(refuses(0, t.file("log")));
    CHECK(refuses(0, t.file("log"), true));
    CHECK(::symlink("nowhere", t.file("journal").c_str()) == 0);
    CHECK(refuses(0, t.file("journal"), true));  // dangling: not a missing file
    return true;
}

// Only one save may be in progress: a second change waits until the first is saved and acted on.
bool nothing_overtakes_a_save() {
    for (const bool promoting : {true, false}) {
        std::printf("  first save from %s\n", promoting ? "promote()" : "accept()");
        TempDir t;
        std::atomic<int> writes{0};
        std::atomic<bool> release{false};
        {
            LeaderLease b(1, EpochFile{t.file(), true});
            epoch_test_hooks::at = [&](const char* p, std::uint64_t) {
                if (std::string(p) == "write") ++writes;
                if (std::string(p) == "flush_file") wait_for([&] { return release.load(); });
                return 0;
            };
            std::thread first([&] { promoting ? (void)b.promote() : (void)b.accept(4); });
            const bool started = wait_for([&] { return writes.load() == 1; });
            std::thread second([&] { b.accept(8); });
            std::thread third([&] { (void)b.promote(); });
            std::this_thread::sleep_for(std::chrono::milliseconds(200));
            const int during = writes.load();
            release = true;
            first.join();
            second.join();
            third.join();
            epoch_test_hooks::at = nullptr;
            CHECK(started);
            CHECK(during == 1);
        }
        LeaderLease again(1, EpochFile{t.file()});
        CHECK(again.max_seen() >= 8);
    }
    return true;
}

// ── write failures ───────────────────────────────────────────────────

bool failed_save_at_every_step() {
    for (const char* point : {"write", "flush_file", "rename", "flush_dir"}) {
        std::printf("  failing %s\n", point);
        TempDir t;
        LeaderLease a(0, EpochFile{t.file(), true});
        CHECK(a.promote() == 2);

        fail_at(point);
        CHECK(a.promote() == 0);  // no promotion, nothing changed
        CHECK(a.is_primary() && a.epoch() == 2 && a.max_seen() == 2);

        bool applied = false;
        CHECK(!a.accept_and_apply(5, [&] { applied = true; }));
        CHECK(!applied);
        CHECK(!a.is_primary());  // still stepped down
        CHECK(a.max_seen() == 5);
        CHECK(!a.accept(4));     // lower epochs stay rejected
        CHECK(!a.accept(5));     // the same epoch is not accepted until it is saved
        CHECK(a.promote() == 0);
        CHECK(a.save_failures() >= 3);

        epoch_test_hooks::at = nullptr;
        CHECK(a.accept(5));  // retried
        CHECK(a.promote() == 6);
    }
    return true;
}

bool failed_new_node_refused() {
    TempDir t;
    fail_at("flush_file");
    CHECK(refuses(0, t.file(), true));
    return true;
}

// A real failed write (EFBIG), including a short one.
bool disk_full() {
    TempDir t;
    LeaderLease a(0, EpochFile{t.file(), true});
    CHECK(a.promote() == 2);
    const auto before = slurp(t.file());
    std::signal(SIGXFSZ, SIG_IGN);
    rlimit lim{};
    ::getrlimit(RLIMIT_FSIZE, &lim);
    const rlim_t soft = lim.rlim_cur;
    for (const rlim_t cap : {0, 10}) {
        lim.rlim_cur = cap;
        ::setrlimit(RLIMIT_FSIZE, &lim);
        const std::uint64_t got = a.promote();
        const bool accepted = a.accept(2 + 1);  // higher: cannot be saved either
        lim.rlim_cur = soft;
        ::setrlimit(RLIMIT_FSIZE, &lim);
        CHECK(got == 0);
        CHECK(!accepted);
        CHECK(slurp(t.file()) == before);
    }
    CHECK(a.promote() > 3);
    return true;
}

bool read_only_folder() {
    if (::geteuid() == 0) return std::puts("  SKIP: running as root"), true;
    TempDir t;
    {
        LeaderLease a(0, EpochFile{t.file(), true});
        CHECK(a.promote() == 2);
        ::chmod(t.dir.c_str(), 0500);
        CHECK(a.promote() == 0);
        CHECK(!a.accept(3));
        CHECK(!a.is_primary());
        ::chmod(t.dir.c_str(), 0700);
        CHECK(a.accept(3));
    }
    TempDir fresh;
    ::chmod(fresh.dir.c_str(), 0500);
    CHECK(refuses(0, fresh.file(), true));
    return true;
}

// A backup whose disk is failing still hears its primary: it must not try to take over.
bool failing_disk_does_not_promote_over_live_primary() {
    TempDir t;
    LeaderLease a(0, kUnsafeForRestarts), b(1, EpochFile{t.file(), true});
    a.promote();
    std::atomic<int> tried_to_promote{0}, tried_to_save{0};
    epoch_test_hooks::at = [&](const char* p, std::uint64_t e) {
        if (std::string(p) != "write") return 0;
        ++(e % 2 ? tried_to_promote : tried_to_save);
        return ENOSPC;
    };
    HeartbeatMonitor hb_b(b), hb_a(a);
    CHECK(hb_b.start_backup(19862));
    CHECK(hb_a.start_primary("127.0.0.1", 19862));
    std::this_thread::sleep_for(std::chrono::milliseconds(2000));
    hb_a.stop();
    hb_b.stop();
    CHECK(tried_to_save > 3);
    CHECK(tried_to_promote == 0);
    return true;
}

// ── one file, one owner ──────────────────────────────────────────────

int exec_self(const std::vector<std::string>& args) {
    const pid_t pid = ::fork();
    if (pid == 0) {
        std::vector<char*> argv{const_cast<char*>(g_self)};
        for (const auto& a : args) argv.push_back(const_cast<char*>(a.c_str()));
        argv.push_back(nullptr);
        ::execv(g_self, argv.data());
        std::_Exit(127);
    }
    int status = 0;
    ::waitpid(pid, &status, 0);
    return status;
}

bool second_user_refused() {
    TempDir t;
    {
        LeaderLease a(0, EpochFile{t.file(), true});
        CHECK(refuses(0, t.file()));  // same process
        const int status = exec_self({"--open", t.file()});  // another process
        CHECK(WIFEXITED(status) && WEXITSTATUS(status) == 3);
        CHECK(a.promote() == 2);  // the rename did not release the lock
        const int again = exec_self({"--open", t.file()});
        CHECK(WIFEXITED(again) && WEXITSTATUS(again) == 3);
    }
    const int status = exec_self({"--open", t.file()});
    CHECK(WIFEXITED(status) && WEXITSTATUS(status) == 0);
    return true;
}

// ── SIGKILL ──────────────────────────────────────────────────────────
// A child restarts node 1 from the file, offers a stale entry, then promotes and applies until it
// SIGKILLs itself at a random step. It records every epoch it acts on in a shared mapping, which
// survives the kill. Across all restarts: no promotion takes an epoch already acted on, and no
// entry is applied below one.

const char* const kPoints[] = {"write", "flush_file", "rename", "flush_dir", "saved", "acted"};

struct Act {
    std::uint32_t kind;  // 'P' promoted, 'A' applied, 'S' stale offer, 'F' file behind the log
    std::uint64_t epoch;
};
struct ActLog {
    std::atomic<std::uint32_t> n;
    Act acts[1 << 16];
    void add(std::uint32_t kind, std::uint64_t epoch) {
        const std::uint32_t i = n.load();
        if (i >= (1 << 16)) std::_Exit(6);
        acts[i] = {kind, epoch};
        n.store(i + 1);
    }
    std::uint64_t highest() const {
        std::uint64_t h = 0;
        for (std::uint32_t i = 0; i < n.load(); ++i) {
            if (acts[i].kind != 'S' && acts[i].epoch > h) h = acts[i].epoch;
        }
        return h;
    }
};

ActLog* map_log(const std::string& path) {
    const int fd = ::open(path.c_str(), O_RDWR | O_CREAT, 0600);
    if (fd < 0 || ::ftruncate(fd, sizeof(ActLog)) != 0) std::exit(2);
    void* p = ::mmap(nullptr, sizeof(ActLog), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) std::exit(2);
    ::close(fd);
    return static_cast<ActLog*>(p);
}

int kill_child(const std::string& file, const std::string& log_path, unsigned seed) {
    ::alarm(30);
    ActLog* log = map_log(log_path);
    std::mt19937 rng(seed);
    const std::string target = kPoints[seed % 6];
    int countdown = 1 + static_cast<int>(rng() % 5);
    const auto point = [&](const char* p) {
        if (target == p && --countdown == 0) ::raise(SIGKILL);
    };
    epoch_test_hooks::at = [&](const char* p, std::uint64_t) { return point(p), 0; };

    LeaderLease b(1, EpochFile{file});
    const std::uint64_t highest = log->highest();
    if (b.max_seen() < highest) log->add('F', b.max_seen());
    if (highest > 0) {  // an entry from a primary that has been replaced
        log->add('S', highest - 1);
        b.accept_and_apply(highest - 1, [&] { log->add('A', highest - 1); });
    }
    for (;;) {
        if (rng() % 2) {
            const std::uint64_t e = b.promote();
            if (e) log->add('P', e);
        } else {
            const std::uint64_t e = (b.max_seen() / 2 + rng() % 2) * 2;  // the peer's epochs are even
            b.accept_and_apply(e, [&] { log->add('A', e); });
        }
        point("acted");
    }
}

bool killed_at_random_points() {
    TempDir t;
    create(1, t.file());
    ActLog* log = map_log(t.file("log"));
    std::map<std::string, int> kills;
    std::mt19937 rng(20261223);
    constexpr int kKills = 360;
    for (int i = 0; i < kKills; ++i) {
        const unsigned seed = static_cast<unsigned>(rng() % 1000000) * 6 + static_cast<unsigned>(i % 6);
        const int status = exec_self({"--child", t.file(), t.file("log"), std::to_string(seed)});
        CHECK(WIFSIGNALED(status) && WTERMSIG(status) == SIGKILL);
        ++kills[kPoints[seed % 6]];
    }
    std::uint64_t highest = 0;
    int promoted = 0, applied = 0, stale = 0;
    for (std::uint32_t i = 0; i < log->n.load(); ++i) {
        const Act a = log->acts[i];
        CHECK(a.kind != 'F');
        if (a.kind == 'S') {
            ++stale;
            continue;
        }
        if (a.kind == 'P') {
            ++promoted;
            CHECK(a.epoch > highest);  // never used twice
        } else {
            ++applied;
            CHECK(a.epoch >= highest);  // never stale
        }
        highest = a.epoch;
    }
    std::printf("  %d kills:", kKills);
    for (const auto& [name, n] : kills) std::printf(" %s=%d", name.c_str(), n);
    std::printf("; %d promotions, %d entries applied, %d stale entries offered\n", promoted, applied, stale);
    CHECK(promoted > 100 && applied > 100 && stale > 100);
    return true;
}

// ── threads ──────────────────────────────────────────────────────────

// Heartbeat threads, entry applies, promotions and readers on one persisted lease. Run under TSan.
bool no_deadlock_with_heartbeat_thread() {
    TempDir t;
    LeaderLease a(0, kUnsafeForRestarts), b(1, EpochFile{t.file(), true});
    a.promote();
    epoch_test_hooks::at = [&](const char* p, std::uint64_t) {
        (void)b.max_seen();
        (void)b.is_primary();
        if (std::string(p) == "write") std::this_thread::sleep_for(std::chrono::milliseconds(1));
        return 0;
    };
    HeartbeatMonitor hb_b(b), hb_a(a);
    hb_b.set_promote_callback([&] { (void)b.current_epoch(); });
    CHECK(hb_b.start_backup(19863));
    CHECK(hb_a.start_primary("127.0.0.1", 19863));
    std::atomic<bool> stop{false};
    std::vector<std::thread> threads;
    threads.emplace_back([&] {
        while (!stop) {
            b.accept_and_apply(b.max_seen(), [&] {
                (void)b.is_current();
                std::this_thread::sleep_for(std::chrono::milliseconds(1));
            });
            std::this_thread::sleep_for(std::chrono::milliseconds(1));  // glibc mutexes are not fair
        }
    });
    threads.emplace_back([&] {
        while (!stop) {
            (void)b.promote();
            std::this_thread::sleep_for(std::chrono::milliseconds(3));
        }
    });
    threads.emplace_back([&] {
        while (!stop) b.accept((b.max_seen() / 2 + 1) * 2);
    });
    threads.emplace_back([&] {
        while (!stop) (void)b.current_epoch();
    });
    std::this_thread::sleep_for(std::chrono::milliseconds(1500));
    stop = true;
    for (auto& th : threads) th.join();
    hb_a.stop();
    hb_b.stop();
    CHECK(b.max_seen() > 10);
    return true;
}

struct Case {
    const char* name;
    bool (*fn)();
};

bool run_case(const Case& c) {
    std::printf("%s\n", c.name);
    std::fflush(stdout);
    const pid_t pid = ::fork();
    if (pid == 0) {
        ::alarm(240);
        const bool ok = c.fn();
        std::fflush(stdout);
        std::_Exit(ok ? 0 : 1);
    }
    int status = 0;
    ::waitpid(pid, &status, 0);
    const bool ok = WIFEXITED(status) && WEXITSTATUS(status) == 0;
    if (WIFSIGNALED(status)) std::printf("  FAIL: killed by signal %d\n", WTERMSIG(status));
    std::printf("  [%s] %s\n", ok ? "PASS" : "FAIL", c.name);
    std::fflush(stdout);
    return ok;
}

}  // namespace

int main(int argc, char** argv) {
    g_self = argv[0];
    if (argc == 5 && std::string(argv[1]) == "--child") {
        return kill_child(argv[2], argv[3], static_cast<unsigned>(std::stoul(argv[4])));
    }
    if (argc == 3 && std::string(argv[1]) == "--open") {
        return refuses(0, argv[2]) ? 3 : 0;
    }
#define T(f) {#f, f}
    const Case cases[] = {
        T(restart_gets_higher_epoch),     T(heard_epoch_survives_restart),
        T(restarted_node_rejects_old_epoch), T(saved_before_acting),
        T(same_epoch_heartbeat_no_disk),  T(load_flushes_before_trusting),
        T(load_refuses_if_flush_fails),   T(readers_do_not_wait_for_a_save),
        T(corrupt_file_refused),          T(truncated_or_long_file_refused),
        T(wrong_node_refused),            T(missing_file_needs_new_node),
        T(unreadable_file_refused),       T(failed_save_at_every_step),
        T(failed_new_node_refused),       T(disk_full),
        T(read_only_folder),              T(failing_disk_does_not_promote_over_live_primary),
        T(second_user_refused),           T(relative_path_refused),
        T(symlinked_file_refused),        T(nothing_overtakes_a_save),
                  T(killed_at_random_points),
        T(no_deadlock_with_heartbeat_thread),
    };
#undef T
    int failed = 0, ran = 0;
    for (const Case& c : cases) {
        if (argc > 1 && std::string(c.name).find(argv[1]) == std::string::npos) continue;
        ++ran;
        if (!run_case(c)) ++failed;
    }
    std::printf("%d of %d failed\n", failed, ran);
    return failed || !ran ? 1 : 0;
}
