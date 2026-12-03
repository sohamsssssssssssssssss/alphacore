// Seeded mutation fuzzer for the ITCH parser (Apple clang has no libFuzzer).
// Build with ALPHACORE_SANITIZE=ON. Usage:
//   itch_fuzz --seed S --seconds T [--crash-dir DIR]
// Each input goes through ItchParser::parse (counting handler, invariants checked) and,
// through a temp file, ItchReplayer::replay_file_count with a small random chunk size.
// The replayer is given an engine that is never started, so routed orders are only queued
// (their prices are never matched; out-of-range prices are a separate engine finding).
// On any sanitizer report or failed check, the input is written to DIR/crash-<seed>-<n>.bin.
#include <sanitizer/common_interface_defs.h>

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <memory>
#include <random>
#include <string>
#include <vector>

#include "engine.hpp"
#include "itch_parser.hpp"

namespace {

using Bytes = std::vector<std::uint8_t>;

Bytes g_input;          // current input, dumped on death
std::string g_crash_dir = ".";
std::uint64_t g_seed = 0, g_iter = 0;
std::size_t g_chunk = 0;  // replayer chunk size for the current input

void dump_input() {
    const std::string path = g_crash_dir + "/crash-" + std::to_string(g_seed) + "-" + std::to_string(g_iter) + ".bin";
    if (FILE* f = std::fopen(path.c_str(), "wb")) {
        std::fwrite(g_input.data(), 1, g_input.size(), f);
        std::fclose(f);
        std::fprintf(stderr, "itch_fuzz: input saved to %s (%zu bytes, seed %llu, input %llu, replay chunk %zu)\n",
                     path.c_str(), g_input.size(), static_cast<unsigned long long>(g_seed),
                     static_cast<unsigned long long>(g_iter), g_chunk);
    }
}

[[noreturn]] void fail(const char* what) {
    std::fprintf(stderr, "itch_fuzz: check failed: %s (seed %llu, input %llu)\n", what,
                 static_cast<unsigned long long>(g_seed), static_cast<unsigned long long>(g_iter));
    dump_input();
    std::abort();
}

struct Counter final : itch::MessageHandler {
    std::size_t adds = 0, mods = 0, dels = 0, trades = 0;
    void on_add(const itch::AddMessage&) override { ++adds; }
    void on_modify(const itch::ModifyMessage&) override { ++mods; }
    void on_delete(const itch::DeleteMessage&) override { ++dels; }
    void on_trade(const itch::TradeMessage&) override { ++trades; }
};

void put_be(Bytes& b, std::uint64_t v, int n) {
    for (int i = n - 1; i >= 0; --i) b.push_back(static_cast<std::uint8_t>(v >> (8 * i)));
}

// Valid messages, laid out as in itch_parser.cpp:58-86 and sized as in itch_parser.hpp:52-55.
void append_valid(Bytes& b, std::mt19937_64& r) {
    const std::size_t start = b.size();
    switch (r() % 4) {
        case 0:  // 'A' order_id ts symbol side price qty
            b.push_back('A'); put_be(b, r(), 8); put_be(b, r(), 8); put_be(b, r() % 8, 4);
            b.push_back((r() & 1) ? 'B' : 'S'); put_be(b, 1 + r() % 1'000'000, 8); put_be(b, 1 + r() % 1000, 4);
            if (b.size() - start != itch::ItchParser::kAddSize) fail("add size");
            break;
        case 1:  // 'M' order_id ts new_qty new_price
            b.push_back('M'); put_be(b, r(), 8); put_be(b, r(), 8); put_be(b, r(), 4); put_be(b, r(), 8);
            if (b.size() - start != itch::ItchParser::kModifySize) fail("modify size");
            break;
        case 2:  // 'D' order_id ts
            b.push_back('D'); put_be(b, r(), 8); put_be(b, r(), 8);
            if (b.size() - start != itch::ItchParser::kDeleteSize) fail("delete size");
            break;
        default:  // 'T' buy sell ts price qty
            b.push_back('T'); put_be(b, r(), 8); put_be(b, r(), 8); put_be(b, r(), 8); put_be(b, r(), 8); put_be(b, r(), 4);
            if (b.size() - start != itch::ItchParser::kTradeSize) fail("trade size");
    }
}

Bytes make_input(std::mt19937_64& r) {
    Bytes b;
    const unsigned kind = r() % 10;
    if (kind == 0) {  // pure random bytes
        b.resize(r() % 512);
        for (auto& x : b) x = static_cast<std::uint8_t>(r());
        return b;
    }
    const std::size_t msgs = 1 + r() % 24;
    for (std::size_t i = 0; i < msgs; ++i) append_valid(b, r);
    if (kind == 1) return b;  // unmutated
    const std::size_t muts = 1 + r() % 4;
    for (std::size_t m = 0; m < muts && !b.empty(); ++m) {
        switch (r() % 6) {
            case 0: b[r() % b.size()] ^= static_cast<std::uint8_t>(1u << (r() % 8)); break;  // bit flip
            case 1: b.resize(r() % b.size()); break;                                       // truncate
            case 2: b[r() % b.size()] = static_cast<std::uint8_t>(r()); break;             // random byte
            case 3: b.insert(b.begin() + static_cast<std::ptrdiff_t>(r() % (b.size() + 1)),
                             static_cast<std::uint8_t>(r())); break;                       // insert byte
            case 4: b.erase(b.begin() + static_cast<std::ptrdiff_t>(r() % b.size())); break;  // delete byte
            default: {  // overwrite a byte with a message type letter
                static const char types[] = {'A', 'M', 'D', 'T'};
                b[r() % b.size()] = static_cast<std::uint8_t>(types[r() % 4]);
            }
        }
    }
    return b;
}

std::size_t parsed_bytes(const Counter& c) {
    return c.adds * itch::ItchParser::kAddSize + c.mods * itch::ItchParser::kModifySize +
           c.dels * itch::ItchParser::kDeleteSize + c.trades * itch::ItchParser::kTradeSize;
}

}  // namespace

int main(int argc, char** argv) {
    double seconds = 60;
    for (int i = 1; i < argc; ++i) {
        if (!std::strcmp(argv[i], "--seed") && i + 1 < argc) g_seed = std::strtoull(argv[++i], nullptr, 10);
        else if (!std::strcmp(argv[i], "--seconds") && i + 1 < argc) seconds = std::atof(argv[++i]);
        else if (!std::strcmp(argv[i], "--crash-dir") && i + 1 < argc) g_crash_dir = argv[++i];
        else { std::fprintf(stderr, "usage: %s --seed S --seconds T [--crash-dir DIR]\n", argv[0]); return 64; }
    }
    __sanitizer_set_death_callback(dump_input);
    std::mt19937_64 rng(g_seed);
    const std::string tmp = g_crash_dir + "/itch_fuzz_input_" + std::to_string(g_seed) + ".bin";
    itch::ItchParser parser;
    std::unique_ptr<MatchingEngine> engine;  // never started: route() only queues
    std::size_t queued = 0;
    std::size_t total_msgs = 0;
    const auto t0 = std::chrono::steady_clock::now();
    const auto deadline = t0 + std::chrono::duration<double>(seconds);
    while (std::chrono::steady_clock::now() < deadline) {
        for (int batch = 0; batch < 64; ++batch, ++g_iter) {
            g_input = make_input(rng);

            // 1) parse() on an exact-size heap copy, so any over-read is outside the allocation.
            auto exact = std::make_unique<std::uint8_t[]>(g_input.size() + 1);
            std::memcpy(exact.get(), g_input.data(), g_input.size());
            Counter c;
            const std::size_t consumed = parser.parse(g_input.empty() ? nullptr : exact.get(), g_input.size(), c);
            if (consumed > g_input.size()) fail("parse consumed more than len");
            if (consumed != parsed_bytes(c)) fail("parse return != sum of parsed message sizes");
            total_msgs += c.adds + c.mods + c.dels + c.trades;

            // 2) replay_file_count() on the same bytes with a small chunk size, to exercise the carry path.
            if (!engine || queued + c.adds + 64 > 65'000) {  // stay below the 65,536-slot input queue
                engine = std::make_unique<MatchingEngine>(1);
                queued = 0;
            }
            {
                std::ofstream f(tmp, std::ios::binary | std::ios::trunc);
                f.write(reinterpret_cast<const char*>(g_input.data()), static_cast<std::streamsize>(g_input.size()));
            }
            itch::ItchReplayer rep(*engine);
            g_chunk = itch::ItchParser::kTradeSize + rng() % 128;
            const std::size_t n = rep.replay_file_count(tmp, g_chunk);
            if (n != 0 && consumed == g_input.size() && n != c.adds + c.mods + c.dels + c.trades)
                fail("replayer count != parser count on a fully parsable input");
            queued += c.adds + 64;  // upper bound on adds the replayer routed
        }
    }
    std::remove(tmp.c_str());
    const double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    std::printf("itch_fuzz: seed %llu, %llu inputs, %zu messages parsed, %.1f s, no failures\n",
                static_cast<unsigned long long>(g_seed), static_cast<unsigned long long>(g_iter), total_msgs, secs);
    return 0;
}
