// Truncated and corrupt ITCH input for the parser and the file replayer.
// Run under ASan + UBSan (-DALPHACORE_SANITIZE=ON). Each case runs in a forked child.
// The engine is never started: route() only enqueues, so corrupt prices or ids
// cannot reach the matching code. Keep every input below the 65536-slot order queue.
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <functional>
#include <iterator>
#include <memory>
#include <random>
#include <string>
#include <utility>
#include <vector>

#include "engine.hpp"
#include "itch_parser.hpp"

namespace {

using Bytes = std::vector<std::uint8_t>;
using itch::ItchParser;

int failures = 0;

void check(bool ok, const char* what) {
    if (!ok) {
        std::fprintf(stderr, "check failed: %s\n", what);
        std::_Exit(1);
    }
}

void run_case(const std::string& name, const std::function<void()>& body) {
    std::fflush(nullptr);
    const pid_t pid = fork();
    if (pid == 0) {
        body();
        std::_Exit(0);
    }
    int status = 0;
    const bool ok = pid > 0 && waitpid(pid, &status, 0) == pid && WIFEXITED(status) && WEXITSTATUS(status) == 0;
    std::printf("%s %s\n", ok ? "PASS" : "FAIL", name.c_str());
    if (!ok) {
        ++failures;
    }
}

struct Sink final : itch::MessageHandler {
    std::size_t count = 0;
    void on_add(const itch::AddMessage&) override { ++count; }
    void on_modify(const itch::ModifyMessage&) override { ++count; }
    void on_delete(const itch::DeleteMessage&) override { ++count; }
    void on_trade(const itch::TradeMessage&) override { ++count; }
};

constexpr char kTypes[] = {'A', 'M', 'D', 'T'};
constexpr std::size_t kSizes[] = {ItchParser::kAddSize, ItchParser::kModifySize,
                                  ItchParser::kDeleteSize, ItchParser::kTradeSize};

// Zero body apart from the low byte of the first u64, so ids, prices and quantities stay small.
Bytes message(int kind) {
    Bytes m(kSizes[kind], 0);
    m[0] = static_cast<std::uint8_t>(kTypes[kind]);
    m[8] = 1;
    return m;
}

void append(Bytes& to, const Bytes& from) { to.insert(to.end(), from.begin(), from.end()); }

// Parses an exact-size heap copy, so ASan sees any read past the end.
std::size_t parse_exact(const Bytes& in, Sink& sink) {
    const std::unique_ptr<std::uint8_t[]> copy(new std::uint8_t[in.size()]);
    std::copy(in.begin(), in.end(), copy.get());
    return ItchParser{}.parse(copy.get(), in.size(), sink);
}

std::size_t replay(const Bytes& in, std::size_t chunk) {
    const std::string path = "itch_corpus_" + std::to_string(getpid()) + ".bin";
    std::ofstream(path, std::ios::binary).write(reinterpret_cast<const char*>(in.data()),
                                                static_cast<std::streamsize>(in.size()));
    const auto engine = std::make_unique<MatchingEngine>(1);
    const std::size_t n = itch::ItchReplayer(*engine).replay_file_count(path, chunk);
    std::remove(path.c_str());
    return n;
}

}  // namespace

int main(int argc, char** argv) {
    const std::string corpus = argc > 1 ? argv[1] : ITCH_CORPUS_DIR;

    for (int kind = 0; kind < 4; ++kind) {
        run_case(std::string("truncated ") + kTypes[kind] + " at every length", [kind] {
            const Bytes full = message(kind);
            for (std::size_t len = 0; len < full.size(); ++len) {
                Sink sink;
                const Bytes cut(full.begin(), full.begin() + static_cast<std::ptrdiff_t>(len));
                check(parse_exact(cut, sink) == 0 && sink.count == 0, "parser consumed a truncated message");
                check(replay(cut, 37) == 0, "replayer accepted a truncated message");
            }
        });
    }

    run_case("random corruption, parser and replayer", [] {
        std::mt19937 rng(1);
        for (int i = 0; i < 2000; ++i) {
            Bytes in;
            for (unsigned n = rng() % 12; n > 0; --n) {
                append(in, message(static_cast<int>(rng() % 4)));
            }
            for (unsigned n = rng() % 4; n > 0 && !in.empty(); --n) {
                in[rng() % in.size()] = static_cast<std::uint8_t>(rng());
            }
            in.resize(in.empty() ? 0 : rng() % (in.size() + 1));
            Sink sink;
            check(parse_exact(in, sink) <= in.size(), "parser consumed past the end");
            replay(in, 37 + rng() % 100);
        }
    });

    for (const std::size_t at : {0u, 1u, 3u}) {
        run_case("unknown type after " + std::to_string(at) + " messages, chunk 37", [at] {
            Bytes in;
            for (std::size_t i = 0; i < at; ++i) {
                append(in, message(2));
            }
            in.resize(in.size() + 500, 0xFF);
            check(replay(in, 37) == 0, "replayer accepted an unknown type");
        });
    }

    run_case("unknown type, default 1 MiB chunk", [] {
        check(replay(Bytes((1u << 20) + 4096, 0xFF), 1u << 20) == 0, "replayer accepted an unknown type");
    });

    // Fuzzer inputs from branch engine/itch-fuzz, with the chunk size that crashed.
    const std::pair<const char*, std::size_t> saved[] = {
        {"crash-1-4.bin", 48}, {"crash-2-1.bin", 59}, {"crash-3-2.bin", 159}};
    for (const auto& [file, chunk] : saved) {
        run_case(std::string(file) + ", chunk " + std::to_string(chunk), [&, file = file, chunk = chunk] {
            std::ifstream f(corpus + "/" + file, std::ios::binary);
            check(static_cast<bool>(f), "corpus file missing");
            const Bytes in{std::istreambuf_iterator<char>(f), std::istreambuf_iterator<char>()};
            Sink sink;
            check(parse_exact(in, sink) <= in.size(), "parser consumed past the end");
            replay(in, chunk);
        });
    }

    // Messages split across every chunk boundary must all still be counted.
    run_case("valid mixed stream across chunk boundaries", [] {
        Bytes in;
        for (int i = 0; i < 400; ++i) {
            append(in, message(i % 4));
        }
        for (const std::size_t chunk : {37u, 38u, 48u, 59u, 159u}) {
            check(replay(in, chunk) == 400, "valid messages lost");
        }
    });

    std::printf("%d case(s) failed\n", failures);
    return failures == 0 ? 0 : 1;
}
