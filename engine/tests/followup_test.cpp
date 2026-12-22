// Follow-up regressions for the engine and journal. Each case runs in a forked child under alarm(), so a
// hang or crash fails that case only. Usage: followup_test [case-name-prefix]
#include <sys/resource.h>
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

struct Case {
    const char* name;
    bool (*run)();
};

const std::vector<Case> kCases = {
    {"reject_pool_full", reject_pool_full},
    {"reject_zero_qty", reject_zero_qty},
    {"default_range_covers_equities", default_range_covers_equities},
    {"memory_does_not_grow_with_price_history", memory_does_not_grow_with_price_history},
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
