// ITCH 5.0 parser, book and checks, on hand-made messages. Exit code 0 = all pass.
#include <cstdlib>
#include <initializer_list>
#include <memory>
#include <utility>
#include <vector>

#include "itch50_messages.hpp"

using namespace msg;

static int failures = 0;
#define CHECK(condition)                                                \
    do {                                                                \
        if (!(condition)) {                                             \
            std::printf("FAIL line %d: %s\n", __LINE__, #condition);    \
            ++failures;                                                 \
        }                                                               \
    } while (0)

constexpr std::uint64_t kMorning = itch50::kOpen + 1'000'000'000;

// A checker fed with the given messages, each framed, plus the end marker.
static std::unique_ptr<itch50::Checker> feed(const std::vector<std::string>& messages) {
    std::string bytes;
    for (const auto& m : messages) bytes += framed(m);
    auto checker = std::make_unique<itch50::Checker>();
    std::string error;
    CHECK(run(bytes + kEnd, *checker, error));
    checker->finish();
    return checker;
}

// Symbol 1, trading, opening cross done: continuous trading from here.
static std::vector<std::string> open_market(std::initializer_list<std::string> rest) {
    std::vector<std::string> out{directory(1, "AAA"), action(1, 1, 'T'), cross(1, itch50::kOpen, 'O')};
    out.insert(out.end(), rest);
    return out;
}

static std::uint64_t misses(const itch50::Results& r) {
    std::uint64_t total = 0;
    for (const auto& type : r.miss)
        for (auto n : type) total += n;
    return total;
}

static void test_lengths_and_framing() {
    // Every type in the spec with its length (engine/ITCH50.md).
    const std::pair<char, std::size_t> table[] = {
        {'S', 12}, {'R', 39}, {'H', 25}, {'Y', 20}, {'L', 26}, {'V', 35}, {'W', 12}, {'K', 28},
        {'J', 35}, {'h', 21}, {'A', 36}, {'F', 40}, {'E', 31}, {'C', 36}, {'X', 23}, {'D', 19},
        {'U', 35}, {'P', 44}, {'Q', 40}, {'B', 19}, {'I', 50}, {'N', 20}, {'O', 48}};
    int known = 0;
    for (int type = 0; type < 256; ++type) known += itch50::message_length(type) != 0;
    CHECK(known == 23);

    std::string error;
    for (const auto& [type, length] : table) {
        CHECK(itch50::message_length(static_cast<std::uint8_t>(type)) == length);
        std::string good = std::string(1, type) + std::string(length - 1, '\0');
        if (type == 'A' || type == 'F') good[19] = 'B';  // the one field the parser validates
        itch50::Checker ok;
        CHECK(run(framed(good) + kEnd, ok, error));
        CHECK(ok.results().count[static_cast<std::uint8_t>(type)] == 1);
        for (const std::string& bad : {good.substr(0, length - 1), good + '\0'}) {
            itch50::Checker checker;
            error.clear();
            CHECK(!run(framed(bad) + kEnd, checker, error));
            CHECK(error.find("length") != std::string::npos);
        }
    }

    const std::string good = framed(del(1, 1, 1));
    for (const auto& [bytes, word] : std::initializer_list<std::pair<std::string, const char*>>{
             {framed(std::string("Z") + std::string(11, '\0')) + kEnd, "unknown"},
             {good, "end marker"},              // no zero-length message
             {good + '\0', "truncated"},        // half a length prefix
             {good.substr(0, 10), "truncated"},  // half a message
             {good + kEnd + good, "after"}}) {
        itch50::Checker checker;
        error.clear();
        CHECK(!run(bytes, checker, error));
        CHECK(error.find(word) != std::string::npos);
    }
}

static void test_priority_queue() {
    // Partial execution and partial cancel keep the place; the next order is a miss while the first is there.
    auto kept = feed(open_market({add(1, kMorning, 10, 'B', 100, 500), add(1, kMorning, 11, 'B', 100, 500, 'F'),
                                  executed(1, kMorning, 10, 40), cancel(1, kMorning, 10, 10),
                                  executed(1, kMorning, 10, 10), executed(1, kMorning, 11, 10)}));
    CHECK(kept->results().exec[0] == 3);
    CHECK(misses(kept->results()) == 1);
    CHECK(kept->results().miss[0][itch50::kNotFirstE] == 1);

    // Replace goes to the back, even at the same price with fewer shares.
    auto replaced = feed(open_market({add(1, kMorning, 10, 'S', 100, 500), add(1, kMorning, 11, 'S', 100, 500),
                                      replace(1, kMorning, 10, 12, 50, 500), executed(1, kMorning, 11, 100),
                                      executed(1, kMorning, 12, 50)}));
    CHECK(replaced->results().exec[0] == 2);
    CHECK(misses(replaced->results()) == 0);
    CHECK(replaced->results().live_orders == 0);
}

static void test_miss_causes() {
    // Better ask resting at 400 while 500 executes: book not crossed.
    auto better = feed(open_market(
        {add(1, kMorning, 1, 'S', 100, 400), add(1, kMorning, 2, 'S', 100, 500), executed(1, kMorning, 2, 1)}));
    CHECK(better->results().miss[0][itch50::kBetterPrice] == 1);

    auto crossed = feed(open_market({add(1, kMorning, 1, 'B', 100, 600), add(1, kMorning, 2, 'S', 100, 400),
                                     add(1, kMorning, 3, 'S', 100, 500), executed(1, kMorning, 3, 1)}));
    CHECK(crossed->results().miss[0][itch50::kBetterPriceCrossed] == 1);

    const std::vector<std::string> queue{add(1, kMorning, 1, 'B', 100, 500), add(1, kMorning, 2, 'B', 100, 500)};
    auto with = [&](std::vector<std::string> head, const std::string& execution) {
        head.insert(head.end(), queue.begin(), queue.end());
        head.push_back(execution);
        return feed(head);
    };
    const std::vector<std::string> open = open_market({});
    CHECK(with(open, executed_price(1, kMorning, 2, 1, 'N'))->results().miss[1][itch50::kCrossPrint] == 1);
    CHECK(with(open, executed_price(1, kMorning, 2, 1, 'Y'))->results().miss[1][itch50::kNotFirstC] == 1);

    std::vector<std::string> halted = open;
    halted.push_back(action(1, kMorning, 'H'));
    CHECK(with(halted, executed(1, kMorning, 2, 1))->results().miss[0][itch50::kNotTrading] == 1);
    const std::vector<std::string> unopened{directory(1, "AAA"), action(1, 1, 'T')};
    CHECK(with(unopened, executed(1, kMorning, 2, 1))->results().miss[0][itch50::kNoOpeningCross] == 1);

    // Outside 09:30-16:00 nothing is checked.
    auto late = feed(open_market({add(1, itch50::kClose, 1, 'B', 100, 500), add(1, itch50::kClose, 2, 'B', 100, 500),
                                  executed(1, itch50::kClose, 2, 1)}));
    CHECK(late->results().exec[0] == 0);
    CHECK(misses(late->results()) == 0);
}

static void test_integrity_and_conservation() {
    auto bad = feed(open_market({add(1, kMorning, 1, 'B', 100, 500),
                                 add(1, kMorning, 1, 'B', 100, 500),            // reference already live
                                 executed(1, kMorning, 9, 1),                   // no such order
                                 cancel(1, kMorning, 9, 1),                     //
                                 del(1, kMorning, 9),                           //
                                 replace(1, kMorning, 9, 10, 1, 1),             //
                                 del(2, kMorning, 1),                           // wrong stock locate
                                 add(1, kMorning, 2, 'B', 100, 400),            //
                                 replace(1, kMorning, 2, 1, 100, 400),          // new reference already live
                                 executed(1, kMorning, 1, 101),                 // more than it has
                                 executed(1, kMorning, 1, 1)}));                // gone
    const auto& r = bad->results();
    CHECK(r.unknown_order == 5);
    CHECK(r.duplicate_ref == 2);
    CHECK(r.locate_mismatch == 1);
    CHECK(r.over_size == 1);
    CHECK(r.live_orders == 1);
    CHECK(r.unbalanced_symbols == 0);

    auto mixed = feed(open_market({add(1, kMorning, 1, 'B', 100, 500), executed(1, kMorning, 1, 10),
                                   cancel(1, kMorning, 1, 10), replace(1, kMorning, 1, 2, 50, 500),
                                   add(1, kMorning, 3, 'S', 30, 600), del(1, kMorning, 3),
                                   add(1, kMorning, 4, 'S', 7, 600)}));
    const auto& m = mixed->results();
    CHECK(m.shares_added == 187);
    CHECK(m.shares_executed == 10);
    CHECK(m.shares_cancelled == 10);
    CHECK(m.shares_replaced == 80);
    CHECK(m.shares_deleted == 30);
    CHECK(m.shares_left == 57);
    CHECK(m.unbalanced_symbols == 0);
    CHECK(m.peak_orders == 2);
}

static void test_crossed_and_locked() {
    auto book = feed(open_market({add(1, kMorning, 1, 'B', 100, 500), add(1, kMorning, 2, 'S', 100, 500),  // locked
                                  add(1, kMorning, 3, 'B', 100, 501),                                      // crossed
                                  add(1, kMorning, 4, 'B', 100, 100),                                      // still
                                  del(1, kMorning, 3),                                                     // locked
                                  del(1, kMorning, 2),                                                     // neither
                                  action(1, kMorning, 'H'), add(1, kMorning, 5, 'S', 100, 400)}));         // halted
    const auto& r = book->results();
    CHECK(r.locked_messages[itch50::kContinuous] == 2);
    CHECK(r.locked_episodes[itch50::kContinuous] == 2);
    CHECK(r.crossed_messages[itch50::kContinuous] == 2);
    CHECK(r.crossed_episodes[itch50::kContinuous] == 1);
    CHECK(r.crossed_episodes[itch50::kHalted] == 1);
}

static void test_snapshot() {
    itch50::Checker checker;
    std::FILE* out = std::tmpfile();
    checker.snapshot({kMorning, kMorning + 10}, {"AAA", "NONE"}, out);
    std::string bytes;
    for (const auto& m : {directory(1, "AAA"), add(1, 5, 1, 'B', 100, 500), add(1, 5, 2, 'B', 100, 600),
                          add(1, kMorning, 3, 'B', 50, 500), add(1, kMorning, 4, 'S', 10, 900),
                          add(1, kMorning, 5, 'S', 10, 800), del(1, kMorning + 1, 2)})
        bytes += framed(m);
    std::string error;
    CHECK(run(bytes + kEnd, checker, error));
    checker.finish();
    std::rewind(out);
    char text[1024];
    text[std::fread(text, 1, sizeof text - 1, out)] = '\0';
    std::fclose(out);
    // At T: every message with timestamp <= T. Bids best first, asks best first, queue order inside a price.
    const std::string expected =
        "09:30:01 AAA B 600 2 100\n09:30:01 AAA B 500 1 100\n09:30:01 AAA B 500 3 50\n"
        "09:30:01 AAA S 800 5 10\n09:30:01 AAA S 900 4 10\n"
        "09:30:01 AAA B 500 1 100\n09:30:01 AAA B 500 3 50\n"
        "09:30:01 AAA S 800 5 10\n09:30:01 AAA S 900 4 10\n";
    CHECK(expected == text);
}

int main() {
    test_lengths_and_framing();
    test_priority_queue();
    test_miss_causes();
    test_integrity_and_conservation();
    test_crossed_and_locked();
    test_snapshot();
    std::printf(failures ? "%d FAILED\n" : "all itch50 tests passed\n", failures);
    return failures ? EXIT_FAILURE : EXIT_SUCCESS;
}
