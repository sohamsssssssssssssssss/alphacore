#pragma once

#include <cstdint>
#include <functional>
#include <string>
#include <vector>

#include "engine.hpp"

// Journal, flush, apply, acknowledge; and recovery from that journal. Design: engine/CRASH_RECOVERY.md.

#ifdef ALPHACORE_TEST_HOOKS
// Test-only seam: called at each named point of the write, apply, snapshot and recovery paths. Returning false
// makes that step fail. "mid-write" is reached after `split` bytes of a write.
namespace sequencer_test_hooks {
inline std::function<bool(const char*)> step;
inline std::size_t split = 0;
}
struct SequencerTestAccess;
#endif

// What the journal and snapshots are bound to: whether an order is refused depends on it.
struct SequencerConfig {
    std::uint32_t workers{0};
    std::int64_t min_price{0};
    std::int64_t max_price{0};
    std::int64_t tick_size{0};
    std::int64_t price_band{0};
    std::uint64_t max_books{0};
    bool operator==(const SequencerConfig&) const = default;
};

struct JournalData {
    SequencerConfig config;
    std::vector<Order> commands;          // commands[i] has sequence number i + 1
    std::vector<std::uint32_t> checksums;  // checksums[i] covers records 1..i+1, chained
    std::uint64_t whole_bytes{0};         // header and whole records
    std::uint64_t torn_bytes{0};          // to be cut off after them
};

class Sequencer {
public:
    struct Options {
        std::uint64_t snapshot_every{0};  // commands between snapshots; 0: only when asked
    };
    struct Recovery {
        std::uint64_t snapshot_seq{0};  // 0: no snapshot used
        std::uint64_t replayed{0};
        std::uint64_t torn_bytes{0};
    };
    using Done = std::function<void(const Order&, std::uint64_t seq)>;
    using Idle = std::function<void()>;  // pop the engine's events; the workers may be waiting for room

    // Checks every record of the journal without changing it. Throws std::runtime_error, naming the offset.
    static JournalData read_journal(const std::string& path);

    // `engine` must be fresh and not started; it is recovered from `path` (created if missing) and started.
    // Throws std::runtime_error if the journal is locked, damaged or of another configuration.
    Sequencer(MatchingEngine& engine, const std::string& path, Options options);
    Sequencer(MatchingEngine& engine, const std::string& path) : Sequencer(engine, path, Options{}) {}
    ~Sequencer();
    Sequencer(const Sequencer&) = delete;
    Sequencer& operator=(const Sequencer&) = delete;

    // Holds `command` for the next commit() and returns its sequence number. 0: refused, as route() would
    // (reason in *why), or the sequencer has failed.
    std::uint64_t append(const Order& command, RejectReason* why = nullptr);
    // Writes, flushes, then applies each held command in order and calls done for it. False: the sequencer has
    // failed for good (nothing applied if the write or flush failed; if the engine was stopped under it, the
    // batch is on disk and recovery applies it). From inside done, commit() and snapshot() return false.
    bool commit(const Done& done = {}, const Idle& idle = {});
    // Cancels every resting order with an issued id (a gateway's), through the journal.
    bool cancel_issued_orders(const Idle& idle = {});
    // False: none taken (failed, engine stopped, a write error, or an order too large to restore).
    bool snapshot();

    bool failed() const;
    std::uint64_t last_seq() const;  // the last committed
    const Recovery& recovery() const { return recovery_; }

private:
    friend class Gateway;
#ifdef ALPHACORE_TEST_HOOKS
    friend struct ::SequencerTestAccess;
#endif
    // append() without the reserved-id check, for ids the engine issued.
    std::uint64_t append_issued(const Order& command, RejectReason* why = nullptr);

    std::uint64_t hold(const Order& command, RejectReason* why);
    bool apply(const Order& command, const Idle& idle);  // false: the engine is not running
    void quiesce();  // every applied command has been worked through
    void discard_events();
    void recover();
    SequencerConfig config() const;

    struct Held {
        Order command;
        std::vector<std::uint8_t> record;
    };

    MatchingEngine& engine_;
    const std::string path_;
    const Options options_;
    int fd_{-1};
    std::vector<Held> held_;
    std::uint64_t seq_{0};    // of the last committed command
    std::uint64_t bytes_{0};  // flushed length of the journal
    std::uint32_t checksum_{0};  // of records 1..seq_
    std::uint64_t snapshot_seq_{0};
    bool failed_{false};
    bool committing_{false};
    Recovery recovery_;
};
