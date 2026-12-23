// Runs the checks of engine/ITCH50.md over one day:
//   set -o pipefail; gzip -dc DAY.gz | itch50_check SNAPSHOTS.txt DETAIL.log
// Both outputs contain feed data: keep them outside the repository.
#include <cstdio>
#include <memory>
#include <string>

#include "itch50.hpp"

int main(int argc, char** argv) {
    if (argc != 3) {
        std::fprintf(stderr, "usage: gzip -dc DAY.gz | %s SNAPSHOTS.txt DETAIL.log\n", argv[0]);
        return 2;
    }
    std::FILE* snapshots = std::fopen(argv[1], "w");
    std::FILE* log = std::fopen(argv[2], "w");
    if (!snapshots || !log) {
        std::perror("open output");
        return 2;
    }
    static char buffer[1 << 20];
    std::setvbuf(stdin, buffer, _IOFBF, sizeof buffer);

    auto checker = std::make_unique<itch50::Checker>();
    checker->log_to(log);
    // The times and symbols fixed in the plan.
    std::vector<std::uint64_t> times;
    for (std::uint64_t s : {34201, 34500, 36000, 39600, 43200, 46800, 50400, 54000, 57000, 57599})
        times.push_back(s * 1'000'000'000);
    checker->snapshot(times,
                      {"AAPL", "MSFT", "AMZN", "FB",  "GOOGL", "INTC", "CSCO", "NVDA", "AMD",  "QQQ",
                       "SPY",  "IWM",  "BAC",  "GE",  "F",     "T",    "PFE",  "XOM",  "UBER", "SNAP"},
                      snapshots);
    std::string error;
    const bool ok = itch50::read_stream(stdin, *checker, error);
    checker->finish();
    const itch50::Results& r = checker->results();
    if (std::fclose(snapshots) || std::fclose(log)) {
        std::perror("write output");
        return 2;
    }

    auto u = [](std::uint64_t v) { return static_cast<unsigned long long>(v); };
    std::uint64_t total = 0;
    for (std::uint64_t n : r.count) total += n;
    std::printf("messages %llu\n", u(total));
    for (int t = 0; t < 256; ++t)
        if (r.count[t]) std::printf("type %c %llu\n", t, u(r.count[t]));
    for (const auto& [code, ts] : checker->events()) std::printf("event %c ns=%llu\n", code, u(ts));
    std::printf("unknown_type %llu\nwrong_length %llu\n", u(r.unknown_type), u(r.wrong_length));
    std::printf("unknown_order %llu\nduplicate_ref %llu\nover_size %llu\nlocate_mismatch %llu\ntime_backwards %llu\n",
                u(r.unknown_order), u(r.duplicate_ref), u(r.over_size), u(r.locate_mismatch), u(r.time_backwards));
    std::printf("symbols %llu\nunbalanced_symbols %llu\n", u(r.symbols), u(r.unbalanced_symbols));
    std::printf("shares added %llu executed %llu cancelled %llu deleted %llu replaced %llu left %llu\n",
                u(r.shares_added), u(r.shares_executed), u(r.shares_cancelled), u(r.shares_deleted),
                u(r.shares_replaced), u(r.shares_left));
    std::printf("live_orders_at_end %llu\npeak_live_orders %llu\n", u(r.live_orders), u(r.peak_orders));

    static const char* kCause[] = {"cross print (C, non-printable)", "trading state not T",
                                   "before the opening cross",       "better price, book crossed",
                                   "better price, book not crossed", "best price, not first, C",
                                   "best price, not first, E"};
    for (int kind = 0; kind < 2; ++kind) {
        std::uint64_t missed = 0;
        for (std::uint64_t n : r.miss[kind]) missed += n;
        std::printf("priority %c executes %llu first_at_best %llu missed %llu\n", kind ? 'C' : 'E',
                    u(r.exec[kind]), u(r.exec[kind] - missed), u(missed));
        for (int c = 0; c < itch50::kCauses; ++c)
            std::printf("  miss %c [%d] %s: %llu\n", kind ? 'C' : 'E', c, kCause[c], u(r.miss[kind][c]));
    }
    static const char* kBucket[] = {"not T", "before the opening cross", "continuous"};
    for (int b = 0; b < itch50::kBuckets; ++b)
        std::printf("%s: crossed messages %llu episodes %llu, locked messages %llu episodes %llu\n", kBucket[b],
                    u(r.crossed_messages[b]), u(r.crossed_episodes[b]), u(r.locked_messages[b]),
                    u(r.locked_episodes[b]));
    if (!ok) {
        std::fprintf(stderr, "STOPPED: %s\n", error.c_str());
        return 1;
    }
    std::printf("end_marker yes\n");
    return 0;
}
