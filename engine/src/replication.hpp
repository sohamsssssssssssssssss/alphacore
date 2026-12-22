#pragma once

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "heartbeat.hpp"

struct Order;

// Replication wire frame v1 (big-endian), one per log entry:
//   [u32 payload_len][u16 version = 1][u64 sender epoch][payload]
// v0 (before fencing) was [u32 payload_len][payload]. A receiver drops the
// connection on any other version or on payload_len > kMaxEntryBytes. The
// on-disk journal format is unchanged: [u32 payload_len][payload].
constexpr std::uint16_t kReplicationFrameVersion = 1;
// Engine commands (append_command) use version 2: same layout, but a version 1 node drops the connection
// instead of applying a command stream it would misread.
constexpr std::uint16_t kCommandFrameVersion = 2;
constexpr std::uint32_t kMaxEntryBytes = 1u << 20;

#ifdef ALPHACORE_TEST_HOOKS
// Test-only seam: runs after append() has read the lease, so a test can change
// the lease at exactly that point. Compiled only into replication_bugs_test.
namespace replication_test_hooks {
inline std::function<void()> after_lease_read;
}
#endif

struct JournalContents {
    std::vector<std::vector<std::uint8_t>> records;  // the whole records, in order
    bool complete;  // false: the file could not be read, or bytes that are not a whole record follow them
};

class ReplicationLog {
public:
    static JournalContents read_journal(const std::string& path);

    ReplicationLog(const std::string& journal_path, LeaderLease& lease);
    ~ReplicationLog();

    ReplicationLog(const ReplicationLog&) = delete;
    ReplicationLog& operator=(const ReplicationLog&) = delete;

    bool connect_to_backup(const std::string& host, std::uint16_t port);
    // Refused (returns false, nothing journaled or sent) unless lease.is_current().
    // Also returns false, sending nothing, if the journal cannot be written. A
    // partial write is cut off again; if that fails too, or the file holds bytes
    // that are not a record, every later append is refused. A file ending part way
    // through a record is cut back to the last whole one before the first append;
    // what is cut is saved to <journal>.tail-<offset> first. Appends are
    // serialised, and journaled in the order they are sent. No fsync: a record is
    // not durable against power loss.
    bool append(const std::uint8_t* entry, std::size_t len);
    // append() for an engine command (command_codec.hpp), sent as a version 2 frame so that a node which
    // only knows version 1 refuses it. Apply commands to the engine in the same order as they are appended.
    bool append_command(const Order& command);
    void close_connection();

private:
    bool append_frame(const std::uint8_t* entry, std::size_t len, std::uint16_t version);
    bool journal_locked(const std::uint8_t* entry, std::size_t len);
    bool connect_locked();
    bool send_frame_locked(const std::vector<std::uint8_t>& frame);
    void flush_buffered_locked();
    void retry_loop();

    std::string journal_path_;
    LeaderLease& lease_;
    std::string backup_host_;
    std::uint16_t backup_port_;

    int sock_fd_;
    std::atomic<bool> running_;
    std::thread retry_thread_;

    std::mutex mu_;  // socket, buffered_ and journal
    std::deque<std::vector<std::uint8_t>> buffered_;
    bool journal_checked_{false};  // the existing file has been scanned
    bool journal_broken_{false};
};

class BackupReceiver {
public:
    explicit BackupReceiver(LeaderLease& lease);
    ~BackupReceiver();

    BackupReceiver(const BackupReceiver&) = delete;
    BackupReceiver& operator=(const BackupReceiver&) = delete;

    void listen(std::uint16_t port);
    void stop();
    bool is_listening() const;
    std::size_t rejected_stale() const;  // entries dropped under rule (d)

    void set_apply_handler(std::function<void(const std::vector<std::uint8_t>&)> handler);
    virtual void apply_entry(const std::vector<std::uint8_t>& entry);

private:
    void run(std::uint16_t port);
    bool recv_exact(int fd, std::uint8_t* out, std::size_t len);

    LeaderLease& lease_;
    std::atomic<bool> running_;
    std::atomic<bool> listening_ready_;
    std::atomic<std::size_t> rejected_stale_;
    std::thread thread_;
    std::function<void(const std::vector<std::uint8_t>&)> apply_handler_;
    std::mutex apply_mu_;
    int listen_fd_;  // used only by the receiver thread until stop() has joined it
    int conn_fd_;
};
