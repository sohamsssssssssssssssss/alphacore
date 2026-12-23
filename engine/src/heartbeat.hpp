#pragma once

#include <atomic>
#include <cstdint>
#include <functional>
#include <mutex>
#include <optional>
#include <string>
#include <thread>

#ifdef ALPHACORE_TEST_HOOKS
// Called at each step of a save: "write", "flush_file", "rename", "flush_dir", then "saved"
// before the epoch is acted on. A non-zero return makes that step fail with that errno.
namespace epoch_test_hooks {
inline std::function<int(const char* point, std::uint64_t epoch)> at;
}
#endif

// Where a node keeps its highest epoch (engine/EPOCH_PERSISTENCE.md).
struct EpochFile {
    std::string path;
    bool new_node = false;  // required to create a missing file, refused if one exists
};

// Selects the in-memory lease, which forgets every epoch on restart. Tests only.
struct UnsafeForRestarts {};
inline constexpr UnsafeForRestarts kUnsafeForRestarts{};

// Epoch fencing per specs/tla_engine_models/PrimaryBackup.tla (2 nodes, ids 0 and 1).
// Epoch e is owned by node e % 2, so two distinct nodes can never hold the same
// epoch. promote() takes the smallest owned epoch > max_seen. With an EpochFile,
// max_seen is saved before the node acts on it (engine/EPOCH_PERSISTENCE.md).
class LeaderLease {
public:
    // Both throw if node_id > 1; the first also if the file cannot be locked and trusted.
    LeaderLease(std::uint32_t node_id, EpochFile file);
    LeaderLease(std::uint32_t node_id, UnsafeForRestarts);
    ~LeaderLease();  // releases the epoch file's lock
    std::uint64_t save_failures() const;  // epoch saves that failed

    std::uint32_t node_id() const;
    std::uint64_t epoch() const;
    std::uint64_t max_seen() const;
    bool is_primary() const;
    bool is_current() const;  // primary and no newer epoch seen
    // epoch() if is_current(), else nullopt, read under one lock.
    std::optional<std::uint64_t> current_epoch() const;

    // Returns the new epoch, or 0 (and changes nothing) if it would wrap or cannot be saved.
    std::uint64_t promote();
    // Rule (e): a primary steps down on any epoch >= its own from another node.
    bool should_step_down(std::uint64_t other_epoch) const;
    // Rules (a), (d), (e) for a message from the other node: returns false and
    // changes nothing if other_epoch < max_seen; otherwise records it and steps
    // down if should_step_down(other_epoch). Also returns false, having recorded and
    // stepped down, if other_epoch cannot be saved.
    bool accept(std::uint64_t other_epoch);
    // accept(), then apply() if it succeeded, with no epoch change in between:
    // promote() and state-changing accept() calls on other threads wait until
    // apply() returns. apply() may read the lease, but must not wait on a thread
    // that calls promote()/accept() (including HeartbeatMonitor::stop()), and
    // callers of promote()/accept() must not hold a lock that apply() takes.
    bool accept_and_apply(std::uint64_t other_epoch, const std::function<void()>& apply);

private:
    bool should_step_down_locked(std::uint64_t other_epoch) const;
    void open_file(bool new_node);       // lock, then load or create; throws
    bool save(std::uint64_t epoch);      // durable on true; needs gate_, not mu_
    bool write_file(std::uint64_t epoch);

    // Lock order: gate_ then mu_. gate_ is held by anything that changes epoch
    // state and across apply(); reads take only mu_. Recursive so that a call
    // back into the lease from apply() cannot self-deadlock.
    std::recursive_mutex gate_;
    mutable std::mutex mu_;
    const std::uint32_t node_id_;
    std::uint64_t epoch_;
    std::uint64_t max_seen_;
    bool primary_;
    std::uint64_t saved_ = 0;  // known durable; below max_seen_ only during or after a failed save
    std::string path_;         // empty: in memory, unsafe for restarts
    int lock_fd_ = -1;
    std::atomic<std::uint64_t> save_failures_{0};
};

// Heartbeat wire format v1: 16 bytes, big-endian
//   [u32 version = 1][u32 sender node_id][u64 sender epoch]
// Packets of any other size/version, or from this node's own id, are ignored.
// (v0, before fencing, was 8 bytes: [u32 epoch][u32 timestamp].)
class HeartbeatMonitor {
public:
    explicit HeartbeatMonitor(LeaderLease& lease);
    ~HeartbeatMonitor();

    HeartbeatMonitor(const HeartbeatMonitor&) = delete;
    HeartbeatMonitor& operator=(const HeartbeatMonitor&) = delete;

    bool start_primary(const std::string& backup_host, std::uint16_t backup_port);
    bool start_backup(std::uint16_t listen_port);
    void stop();

    bool send_heartbeat();
    void set_promote_callback(std::function<void()> cb);
    bool promoted() const;      // currently acting as primary after a promotion
    bool stepped_down() const;  // fenced by a newer epoch at least once

private:
    void primary_loop();
    void backup_loop();
    void default_promote();

    LeaderLease& lease_;
    std::atomic<bool> running_primary_;
    std::atomic<bool> running_backup_;
    std::atomic<bool> promoted_;
    std::atomic<bool> stepped_down_;

    std::thread primary_thread_;
    std::thread backup_thread_;

    std::string backup_host_;
    std::uint16_t backup_port_;
    std::uint16_t listen_port_;

    int primary_fd_;
    int backup_fd_;
    int promoted_gateway_fd_;

    std::function<void()> promote_cb_;
};
