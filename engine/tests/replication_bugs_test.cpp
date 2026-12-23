// Regression tests for the replication bugs. Each case runs in a forked child
// under an alarm() watchdog, so one crash or hang does not hide the others.
// Usage: replication_bugs_test [case-name-substring]

#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#include <atomic>
#include <chrono>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "../src/heartbeat.hpp"
#include "../src/replication.hpp"

namespace {

bool check(const char* name, bool ok) {
    std::printf("  [%s] %s\n", ok ? "PASS" : "FAIL", name);
    std::fflush(stdout);
    return ok;
}

std::string journal(const char* tag) {
    return "/tmp/alphacore_replbug_" + std::string(tag) + "_" + std::to_string(::getpid()) + ".bin";
}

// TCP server on an ephemeral loopback port.
struct RawServer {
    int fd = -1;
    std::uint16_t port = 0;
    RawServer() {
        fd = ::socket(AF_INET, SOCK_STREAM, 0);
        sockaddr_in a{};
        a.sin_family = AF_INET;
        a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        socklen_t len = sizeof(a);
        if (::bind(fd, reinterpret_cast<sockaddr*>(&a), len) != 0 || ::listen(fd, 8) != 0 ||
            ::getsockname(fd, reinterpret_cast<sockaddr*>(&a), &len) != 0) {
            std::perror("RawServer");
            std::exit(2);
        }
        port = ntohs(a.sin_port);
    }
};

bool wait_for(const std::function<bool()>& cond, int ms = 3000) {
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(ms);
    while (std::chrono::steady_clock::now() < deadline) {
        if (cond()) return true;
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    return cond();
}

void default_sigpipe() {
    std::signal(SIGPIPE, SIG_DFL);  // CI shells may hand down "ignored"
    sigset_t set;
    sigemptyset(&set);
    sigaddset(&set, SIGPIPE);
    sigprocmask(SIG_UNBLOCK, &set, nullptr);
}

// ── Bug 1: SIGPIPE ───────────────────────────────────────────────────

// Control: proves the scenario raises SIGPIPE when send() is unprotected.
bool sigpipe_control() {
    default_sigpipe();
    RawServer srv;
    const int c = ::socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    a.sin_port = htons(srv.port);
    if (::connect(c, reinterpret_cast<sockaddr*>(&a), sizeof(a)) != 0) return false;
    ::close(::accept(srv.fd, nullptr, nullptr));
    for (int i = 0; i < 20; ++i) {
        (void)::send(c, "x", 1, 0);
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }
    return check("unprotected send() did not raise SIGPIPE: scenario is not valid", false);
}

bool sigpipe_append() {
    default_sigpipe();
    RawServer srv;
    LeaderLease lease(0, kUnsafeForRestarts);
    lease.promote();
    const std::string path = journal("sigpipe");
    bool ok;
    {
        ReplicationLog log(path, lease);
        ok = check("connects", log.connect_to_backup("127.0.0.1", srv.port));
        ::close(::accept(srv.fd, nullptr, nullptr));  // backup goes away
        const std::uint8_t payload[16] = {};
        for (int i = 0; i < 20; ++i) {
            ok &= log.append(payload, sizeof(payload));
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
        }
        ok = check("20 appends to a closed peer return true and the process survives", ok);
    }
    std::remove(path.c_str());
    return ok;
}

// ── Bug 2: append must take epoch and currentness in one step ────────

bool append_promoted_mid_read() {
    LeaderLease a(0, kUnsafeForRestarts), b(1, kUnsafeForRestarts);
    a.promote();   // epoch 2
    a.accept(3);   // fenced: peer owns epoch 3
    b.accept(3);
    std::atomic<int> applied{0};
    BackupReceiver rx(b);
    rx.set_apply_handler([&](const std::vector<std::uint8_t>&) { applied.fetch_add(1); });
    rx.listen(19831);
    bool ok = check("receiver listening", wait_for([&] { return rx.is_listening(); }));
    const std::string path = journal("append_race");
    {
        ReplicationLog log(path, a);
        ok &= check("connects", wait_for([&] { return log.connect_to_backup("127.0.0.1", 19831); }));
        int fired = 0;
        replication_test_hooks::after_lease_read = [&] {
            if (++fired == 1) a.promote();  // epoch 4, inside append's gap
        };
        const std::uint8_t payload[16] = {};
        const bool appended = log.append(payload, sizeof(payload));
        ok &= check("hook fired", fired == 1);
        if (appended) {
            wait_for([&] { return applied.load() + rx.rejected_stale() == 1; });
        }
        std::printf("  append returned %d, applied %d, rejected_stale %zu\n", appended,
                    applied.load(), rx.rejected_stale());
        ok &= check("append is refused, or its frame carries a current epoch",
                    !appended || (applied.load() == 1 && rx.rejected_stale() == 0));
        const int before = applied.load();
        ok &= check("a later append at epoch 4 succeeds and is applied",
                    log.append(payload, sizeof(payload)) &&
                        wait_for([&] { return applied.load() == before + 1; }));
    }
    rx.stop();
    std::remove(path.c_str());
    return ok;
}

// ── Bug 3: freshness check and apply must be atomic ──────────────────

// apply_entry is called exactly between the freshness check and the apply, so
// this override tries to advance the lease there, from another thread.
class AdvanceDuringApply : public BackupReceiver {
public:
    AdvanceDuringApply(LeaderLease& lease, std::function<void()> advance)
        : BackupReceiver(lease), lease_ref(lease), advance_(std::move(advance)) {}

    void apply_entry(const std::vector<std::uint8_t>& entry) override {
        helper = std::thread([this] {
            advance_();
            advanced = true;
        });
        wait_for([&] { return advanced.load(); }, 300);
        max_seen_at_apply = lease_ref.max_seen();
        BackupReceiver::apply_entry(entry);
        done = true;
    }

    LeaderLease& lease_ref;
    std::thread helper;
    std::atomic<bool> advanced{false};
    std::atomic<bool> done{false};
    std::atomic<std::uint64_t> max_seen_at_apply{0};

private:
    std::function<void()> advance_;
};

bool apply_vs_advance(std::uint16_t port, const std::function<void(LeaderLease&)>& advance) {
    LeaderLease a(0, kUnsafeForRestarts), b(1, kUnsafeForRestarts);
    a.promote();  // epoch 2
    AdvanceDuringApply rx(b, [&] { advance(b); });
    rx.listen(port);
    bool ok = check("receiver listening", wait_for([&] { return rx.is_listening(); }));
    const std::string path = journal("apply_race");
    {
        ReplicationLog log(path, a);
        ok &= check("connects", wait_for([&] { return log.connect_to_backup("127.0.0.1", port); }));
        const std::uint8_t payload[16] = {};
        ok &= check("epoch-2 entry appended", log.append(payload, sizeof(payload)));
        ok &= check("entry applied", wait_for([&] { return rx.done.load(); }));
        std::printf("  applying epoch-2 entry with max_seen %llu\n",
                    static_cast<unsigned long long>(rx.max_seen_at_apply.load()));
        ok &= check("no newer epoch accepted between check and apply", rx.max_seen_at_apply == 2);
        ok &= check("the newer epoch is taken once the apply is done",
                    wait_for([&] { return rx.advanced.load(); }) && b.max_seen() > 2);
    }
    rx.stop();
    if (rx.helper.joinable()) rx.helper.join();
    std::remove(path.c_str());
    return ok;
}

bool apply_vs_accept() {
    return apply_vs_advance(19832, [](LeaderLease& b) { b.accept(4); });
}

bool apply_vs_promote() {
    return apply_vs_advance(19833, [](LeaderLease& b) { b.promote(); });
}

// Deadlock guard: a real heartbeat thread promotes while entries stream in and
// both the apply handler and the promote callback take one user mutex.
bool apply_vs_heartbeat_promotion() {
    LeaderLease a(0, kUnsafeForRestarts), b(1, kUnsafeForRestarts);
    a.promote();
    std::mutex app_mu;
    std::atomic<int> applied{0};
    std::atomic<bool> promoted{false};
    BackupReceiver rx(b);
    rx.set_apply_handler([&](const std::vector<std::uint8_t>&) {
        std::lock_guard<std::mutex> lock(app_mu);
        (void)b.epoch();
        (void)b.is_current();
        applied.fetch_add(1);
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    });
    rx.listen(19834);
    bool ok = check("receiver listening", wait_for([&] { return rx.is_listening(); }));
    HeartbeatMonitor hb(b);  // no primary heartbeats, so it promotes after 3 misses
    hb.set_promote_callback([&] {
        std::lock_guard<std::mutex> lock(app_mu);
        (void)b.epoch();
        promoted = true;
    });
    const std::string path = journal("apply_hb");
    {
        ReplicationLog log(path, a);
        ok &= check("connects", wait_for([&] { return log.connect_to_backup("127.0.0.1", 19834); }));
        ok &= check("heartbeat backup started", hb.start_backup(19835));
        const std::uint8_t payload[16] = {};
        ok &= check("entries stream until promotion", wait_for([&] {
            for (int i = 0; i < 20; ++i) (void)log.append(payload, sizeof(payload));
            return promoted.load();
        }, 8000));
        ok &= check("some entries applied, later ones rejected as stale",
                    wait_for([&] { return applied.load() > 0 && rx.rejected_stale() > 0; }, 8000));
    }
    hb.stop();
    rx.stop();
    std::remove(path.c_str());
    return ok;
}

// ── Bug 4: a journal that cannot be written must fail the append ─────

// Appends once; the append must fail and nothing may reach the backup.
bool append_with_bad_journal(std::uint16_t port, const std::string& path, std::size_t len,
                             bool forbid_writes) {
    LeaderLease a(0, kUnsafeForRestarts), b(1, kUnsafeForRestarts);
    a.promote();
    std::atomic<int> applied{0};
    BackupReceiver rx(b);
    rx.set_apply_handler([&](const std::vector<std::uint8_t>&) { applied.fetch_add(1); });
    rx.listen(port);
    bool ok = check("receiver listening", wait_for([&] { return rx.is_listening(); }));
    {
        ReplicationLog log(path, a);
        ok &= check("connects", wait_for([&] { return log.connect_to_backup("127.0.0.1", port); }));
        if (forbid_writes) {
            // Every file write now fails with EFBIG; open() still succeeds.
            std::signal(SIGXFSZ, SIG_IGN);
            rlimit lim{};
            ::getrlimit(RLIMIT_FSIZE, &lim);
            const rlimit zero{0, lim.rlim_max};
            ::setrlimit(RLIMIT_FSIZE, &zero);
        }
        const std::vector<std::uint8_t> payload(len, 7);
        const bool appended = log.append(payload.data(), payload.size());
        if (forbid_writes) {
            rlimit lim{};
            ::getrlimit(RLIMIT_FSIZE, &lim);
            lim.rlim_cur = lim.rlim_max;
            ::setrlimit(RLIMIT_FSIZE, &lim);
        }
        ok &= check("append returns false", !appended);
        ok &= check("nothing was replicated",
                    !wait_for([&] { return applied.load() > 0; }, 500));
    }
    rx.stop();
    return ok;
}

bool journal_open_fails() {
    return append_with_bad_journal(19841, "/nonexistent_alphacore_dir/journal.bin", 16, false);
}

// Small entry: stays in the stream buffer, so only flush() sees the error.
bool journal_flush_fails() {
    const std::string path = journal("flush");
    const bool ok = append_with_bad_journal(19842, path, 16, true);
    std::remove(path.c_str());
    return ok;
}

// Entry larger than the stream buffer: write() itself sees the error.
bool journal_write_fails() {
    const std::string path = journal("write");
    const bool ok = append_with_bad_journal(19843, path, 1u << 19, true);
    std::remove(path.c_str());
    return ok;
}

// ── Bug 5: promotion must not wrap the epoch ─────────────────────────

// promote() returns 0 when no larger owned epoch exists, and changes nothing.
bool refused_at(std::uint32_t node, std::uint64_t max_seen) {
    LeaderLease l(node, kUnsafeForRestarts);
    l.accept(max_seen);
    const std::uint64_t got = l.promote();
    std::printf("  node %u, max_seen MAX-%llu: promote() = %llu, max_seen after = %llu\n", node,
                static_cast<unsigned long long>(UINT64_MAX - max_seen),
                static_cast<unsigned long long>(got), static_cast<unsigned long long>(l.max_seen()));
    return got == 0 && !l.is_primary() && l.max_seen() == max_seen && l.epoch() == 0;
}

bool promote_at_max_epoch() {
    bool ok = check("node 0 refuses at MAX", refused_at(0, UINT64_MAX));
    ok &= check("node 1 refuses at MAX", refused_at(1, UINT64_MAX));
    ok &= check("node 0 refuses at MAX-1 (parity bump would wrap)", refused_at(0, UINT64_MAX - 1));
    LeaderLease last(1, kUnsafeForRestarts);
    last.accept(UINT64_MAX - 1);
    ok &= check("node 1 may still take MAX from MAX-1",
                last.promote() == UINT64_MAX && last.is_current());
    return ok;
}

bool monitor_at_max_epoch() {
    LeaderLease b(1, kUnsafeForRestarts);
    b.accept(UINT64_MAX);
    std::atomic<bool> called{false};
    HeartbeatMonitor hb(b);
    hb.set_promote_callback([&] { called = true; });
    bool ok = check("heartbeat backup started", hb.start_backup(19851));
    std::this_thread::sleep_for(std::chrono::milliseconds(800));  // well past 3 misses
    ok &= check("monitor does not report a promotion", !hb.promoted() && !b.is_primary());
    ok &= check("promote callback not called", !called.load());
    hb.stop();
    return ok;
}

struct Case {
    const char* name;
    bool (*fn)();
    int expect_signal;  // 0: child must exit 0
};

bool run_case(const Case& c) {
    std::printf("%s\n", c.name);
    std::fflush(stdout);
    const pid_t pid = ::fork();
    if (pid < 0) return check("fork", false);
    if (pid == 0) {
        ::alarm(20);  // watchdog
        std::exit(c.fn() ? 0 : 1);
    }
    int st = 0;
    ::waitpid(pid, &st, 0);
    bool ok;
    if (c.expect_signal != 0) {
        ok = WIFSIGNALED(st) && WTERMSIG(st) == c.expect_signal;
    } else {
        ok = WIFEXITED(st) && WEXITSTATUS(st) == 0;
    }
    if (WIFSIGNALED(st)) {
        std::printf("  [%s] %s: child killed by signal %d (%s)\n", ok ? "PASS" : "FAIL", c.name,
                    WTERMSIG(st), strsignal(WTERMSIG(st)));
    } else {
        std::printf("  [%s] %s: child exit %d\n", ok ? "PASS" : "FAIL", c.name, WEXITSTATUS(st));
    }
    std::fflush(stdout);
    return ok;
}

}  // namespace

int main(int argc, char** argv) {
    const Case cases[] = {
        {"sigpipe_control", sigpipe_control, SIGPIPE},
        {"sigpipe_append", sigpipe_append, 0},
        {"append_promoted_mid_read", append_promoted_mid_read, 0},
        {"apply_vs_accept", apply_vs_accept, 0},
        {"apply_vs_promote", apply_vs_promote, 0},
        {"apply_vs_heartbeat_promotion", apply_vs_heartbeat_promotion, 0},
        {"journal_open_fails", journal_open_fails, 0},
        {"journal_flush_fails", journal_flush_fails, 0},
        {"journal_write_fails", journal_write_fails, 0},
        {"promote_at_max_epoch", promote_at_max_epoch, 0},
        {"monitor_at_max_epoch", monitor_at_max_epoch, 0},
    };
    bool ok = true;
    for (const Case& c : cases) {
        if (argc > 1 && std::strstr(c.name, argv[1]) == nullptr) continue;
        ok &= run_case(c);
    }
    std::puts(ok ? "ALL REPLICATION BUG TESTS PASSED" : "SOME REPLICATION BUG TESTS FAILED");
    return ok ? 0 : 1;
}
