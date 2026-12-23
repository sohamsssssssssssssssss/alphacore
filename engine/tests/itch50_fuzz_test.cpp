// Truncated and corrupt input must end in a clean result or a named error; CI also runs this under ASan+UBSan.
// Deterministic (fixed seed). Usage: itch50_fuzz_test [iterations]
#include <cstdlib>
#include <random>
#include <string>
#include <vector>

#include "itch50_messages.hpp"

using namespace msg;

int main(int argc, char** argv) {
    const int iterations = argc > 1 ? std::atoi(argv[1]) : 3000;
    const std::uint64_t t = itch50::kOpen + 1;
    const std::vector<std::string> messages{
        directory(1, "AAA"),          action(1, 1, 'T'),        cross(1, t, 'O'),
        add(1, t, 1, 'B', 100, 500),  add(1, t, 2, 'S', 100, 600, 'F'),
        executed(1, t, 1, 10),        executed_price(1, t, 2, 10, 'Y'),
        cancel(1, t, 1, 10),          replace(1, t, 2, 3, 40, 400),
        del(1, t, 1),                 add(1, t, 4, 'B', 5, 700)};
    std::string good;
    for (const auto& m : messages) good += framed(m);
    good += kEnd;

    int rejected = 0, accepted = 0, bad_errors = 0;
    auto one = [&](const std::string& bytes) {
        itch50::Checker checker;
        std::string error;
        if (run(bytes, checker, error)) {
            ++accepted;
        } else {
            ++rejected;
            bad_errors += error.empty();
        }
        checker.finish();
    };

    for (std::size_t cut = 0; cut < good.size(); ++cut) one(good.substr(0, cut));
    const int truncations_accepted = accepted;  // a truncated file must never pass

    std::mt19937_64 rng(20261223);
    for (int i = 0; i < iterations; ++i) {
        std::string bytes = good;
        for (int edits = 1 + rng() % 8; edits > 0; --edits) {
            const std::size_t at = rng() % bytes.size();
            switch (rng() % 3) {
                case 0: bytes[at] = static_cast<char>(rng()); break;
                case 1: bytes.erase(at, 1 + rng() % 5); break;
                default: bytes.insert(at, 1 + rng() % 5, static_cast<char>(rng())); break;
            }
            if (bytes.empty()) break;
        }
        one(bytes);
        std::string noise(rng() % 200, '\0');
        for (char& c : noise) c = static_cast<char>(rng());
        one(noise);
    }
    std::printf("truncations accepted %d, rejected %d, accepted %d, errors without text %d\n", truncations_accepted,
                rejected, accepted, bad_errors);
    return truncations_accepted == 0 && bad_errors == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
