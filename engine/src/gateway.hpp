#pragma once

#include <atomic>
#include <cstdint>
#include <string>
#include <thread>

#include "engine.hpp"

class Gateway {
public:
    // units_per_currency: engine price units in one unit of currency (10000 for ITCH prices in dollars), a
    // power of ten up to 10^9. There is no safe default, so start() throws std::invalid_argument without it.
    // cancel_on_disconnect: a closing connection's resting orders are cancelled (CANCEL_MODIFY_SPEC.md).
    explicit Gateway(MatchingEngine& engine, std::uint16_t port = 9000, std::int64_t units_per_currency = 0,
                     bool cancel_on_disconnect = true);
    ~Gateway();

    Gateway(const Gateway&) = delete;
    Gateway& operator=(const Gateway&) = delete;

    void start();
    void stop();

private:
    void run();

    MatchingEngine& engine_;
    std::uint16_t port_;
    std::int64_t units_per_currency_;
    bool cancel_on_disconnect_;
    std::atomic<bool> running_;
    std::thread thread_;
};
