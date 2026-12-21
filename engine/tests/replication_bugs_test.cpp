// Regression tests for the replication bugs. Each case runs in a forked child
// under an alarm() watchdog, so one crash or hang does not hide the others.
// Usage: replication_bugs_test [case-name-substring]

#include <arpa/inet.h>
#include <netinet/in.h>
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
    LeaderLease lease(0);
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
    LeaderLease a(0), b(1);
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
    };
    bool ok = true;
    for (const Case& c : cases) {
        if (argc > 1 && std::strstr(c.name, argv[1]) == nullptr) continue;
        ok &= run_case(c);
    }
    std::puts(ok ? "ALL REPLICATION BUG TESTS PASSED" : "SOME REPLICATION BUG TESTS FAILED");
    return ok ? 0 : 1;
}
