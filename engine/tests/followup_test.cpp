// Follow-up regressions for the engine and journal. Each case runs in a forked child under alarm(), so a
// hang or crash fails that case only. Usage: followup_test [case-name-prefix]
#include <sys/wait.h>
#include <unistd.h>

#include <cstdio>
#include <memory>
#include <string>
#include <vector>

#include "../src/engine.hpp"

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

struct Case {
    const char* name;
    bool (*run)();
};

const std::vector<Case> kCases = {
    {"reject_pool_full", reject_pool_full},
    {"reject_zero_qty", reject_zero_qty},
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
