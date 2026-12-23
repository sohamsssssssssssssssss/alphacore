#include "heartbeat.hpp"

#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <cstring>
#include <stdexcept>

namespace {

constexpr std::uint32_t kHeartbeatVersion = 1;
constexpr std::size_t kHeartbeatBytes = 16;

void put_be(std::uint8_t* out, std::uint64_t v, int bytes) {
    for (int i = bytes - 1; i >= 0; --i) {
        out[i] = static_cast<std::uint8_t>(v & 0xffu);
        v >>= 8;
    }
}

std::uint64_t get_be(const std::uint8_t* in, int bytes) {
    std::uint64_t v = 0;
    for (int i = 0; i < bytes; ++i) {
        v = (v << 8) | in[i];
    }
    return v;
}

void encode_heartbeat(std::uint8_t* pkt, std::uint32_t node_id, std::uint64_t epoch) {
    put_be(pkt, kHeartbeatVersion, 4);
    put_be(pkt + 4, node_id, 4);
    put_be(pkt + 8, epoch, 8);
}

// Returns true for a valid v1 heartbeat from the other node.
bool decode_heartbeat(const std::uint8_t* pkt, ssize_t n, std::uint32_t self, std::uint64_t& epoch) {
    if (n != static_cast<ssize_t>(kHeartbeatBytes) || get_be(pkt, 4) != kHeartbeatVersion ||
        get_be(pkt + 4, 4) == self) {
        return false;
    }
    epoch = get_be(pkt + 8, 8);
    return true;
}

void set_recv_timeout(int fd, int ms) {
    timeval tv{};
    tv.tv_sec = 0;
    tv.tv_usec = ms * 1000;
    ::setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
}

// Epoch file: magic, version, node id, epoch, CRC-32 of the rest; big-endian.
constexpr std::uint32_t kEpochMagic = 0x41434550;  // "ACEP"
constexpr std::uint32_t kEpochVersion = 1;
constexpr std::size_t kEpochBytes = 24;

std::uint32_t crc32(const std::uint8_t* p, std::size_t n) {
    std::uint32_t c = 0xffffffffu;
    while (n--) {
        c ^= *p++;
        for (int i = 0; i < 8; ++i) c = (c >> 1) ^ (0xedb88320u & (0u - (c & 1u)));
    }
    return ~c;
}

// Test point before each step of a save or load; false means "fail this step".
bool step([[maybe_unused]] const char* point, [[maybe_unused]] std::uint64_t epoch) {
#ifdef ALPHACORE_TEST_HOOKS
    if (epoch_test_hooks::at) {
        if (const int err = epoch_test_hooks::at(point, epoch)) {
            errno = err;
            return false;
        }
    }
#endif
    return true;
}

// No fallback: on macOS fsync alone leaves the data in the drive's cache.
// The test point sits inside, so a call removed by mistake is missed by the tests.
bool full_flush(int fd, const char* point, std::uint64_t epoch) {
    if (!step(point, epoch)) return false;
#ifdef __APPLE__
    return ::fcntl(fd, F_FULLFSYNC) == 0;
#else
    return ::fsync(fd) == 0;
#endif
}

bool flush_path(const std::string& path, const char* point, std::uint64_t epoch) {
    const int fd = ::open(path.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    const bool ok = full_flush(fd, point, epoch);
    return (::close(fd) == 0) && ok;
}

std::string parent_dir(const std::string& path) {
    const auto slash = path.rfind('/');
    if (slash == std::string::npos) return ".";
    return slash == 0 ? "/" : path.substr(0, slash);
}

[[noreturn]] void refuse(const std::string& path, const std::string& why) {
    throw std::runtime_error("epoch file " + path + ": " + why);
}

}  // namespace

LeaderLease::LeaderLease(std::uint32_t node_id, EpochFile file) : LeaderLease(node_id, kUnsafeForRestarts) {
    // Delegation done, so the destructor releases the lock if this throws.
    path_ = std::move(file.path);
    // A relative path would follow chdir() away from the file that was locked.
    if (path_.empty() || path_.front() != '/') refuse(path_, "the path must be absolute");
    open_file(file.new_node);
}

LeaderLease::~LeaderLease() {
    if (lock_fd_ >= 0) ::close(lock_fd_);
}

std::uint64_t LeaderLease::save_failures() const {
    return save_failures_.load();
}

void LeaderLease::open_file(bool new_node) {
    // A separate lock file: rename replaces the epoch file's inode.
    lock_fd_ = ::open((path_ + ".lock").c_str(), O_RDWR | O_CREAT | O_CLOEXEC, 0644);
    if (lock_fd_ < 0) refuse(path_, std::string("cannot open the lock file: ") + std::strerror(errno));
    if (::flock(lock_fd_, LOCK_EX | LOCK_NB) != 0) {
        refuse(path_, std::string("in use by another lease: ") + std::strerror(errno));
    }

    // O_NOFOLLOW: a save would rename over a symlink and leave its target behind.
    const int fd = ::open(path_.c_str(), O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) {
        if (errno != ENOENT) refuse(path_, std::string("cannot read: ") + std::strerror(errno));
        if (!new_node) refuse(path_, "missing; only a new node may start without one (EpochFile::new_node)");
        if (!save(0)) refuse(path_, std::string("cannot create: ") + std::strerror(errno));
        return;
    }
    std::uint8_t buf[kEpochBytes + 1];  // one spare byte to notice a longer file
    std::size_t got = 0;
    ssize_t n = 0;
    while (got < sizeof(buf) && (n = ::read(fd, buf + got, sizeof(buf) - got)) > 0) {
        got += static_cast<std::size_t>(n);
    }
    ::close(fd);
    if (n < 0) refuse(path_, "read failed");
    if (new_node) refuse(path_, "already exists; a new node must not have one, start without new_node");
    if (got != kEpochBytes) refuse(path_, "wrong size, truncated or corrupt");
    if (get_be(buf + 20, 4) != crc32(buf, 20)) refuse(path_, "checksum mismatch, corrupt");
    if (get_be(buf, 4) != kEpochMagic || get_be(buf + 4, 4) != kEpochVersion) {
        refuse(path_, "not a version 1 epoch file");
    }
    if (get_be(buf + 8, 4) != node_id_) refuse(path_, "belongs to the other node");
    const std::uint64_t epoch = get_be(buf + 12, 8);
    // A save killed between rename and the directory flush leaves an epoch that is not yet durable.
    if (!(flush_path(path_, "flush_file", epoch) && flush_path(parent_dir(path_), "flush_dir", epoch))) {
        refuse(path_, std::string("cannot flush: ") + std::strerror(errno));
    }
    max_seen_ = epoch;
    saved_ = epoch;
}

bool LeaderLease::write_file(std::uint64_t epoch) {
    std::uint8_t buf[kEpochBytes];
    put_be(buf, kEpochMagic, 4);
    put_be(buf + 4, kEpochVersion, 4);
    put_be(buf + 8, node_id_, 4);
    put_be(buf + 12, epoch, 8);
    put_be(buf + 20, crc32(buf, 20), 4);

    const std::string tmp = path_ + ".tmp";
    if (!step("write", epoch)) return false;
    const int fd = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (fd < 0) return false;
    std::size_t off = 0;
    while (off < sizeof(buf)) {
        const ssize_t n = ::write(fd, buf + off, sizeof(buf) - off);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        off += static_cast<std::size_t>(n);
    }
    bool ok = off == sizeof(buf) && full_flush(fd, "flush_file", epoch);
    ok = (::close(fd) == 0) && ok;
    return ok && step("rename", epoch) && ::rename(tmp.c_str(), path_.c_str()) == 0 &&
           flush_path(parent_dir(path_), "flush_dir", epoch);
}

bool LeaderLease::save(std::uint64_t epoch) {
    if (path_.empty()) return true;
    if (!write_file(epoch)) {
        save_failures_.fetch_add(1);
        return false;
    }
    (void)step("saved", epoch);
    return true;
}

LeaderLease::LeaderLease(std::uint32_t node_id, UnsafeForRestarts)
    : node_id_(node_id), epoch_(0), max_seen_(0), primary_(false) {
    if (node_id > 1) {
        throw std::invalid_argument("LeaderLease supports two nodes: node_id must be 0 or 1");
    }
}

std::uint32_t LeaderLease::node_id() const {
    return node_id_;
}

std::uint64_t LeaderLease::epoch() const {
    std::lock_guard<std::mutex> lock(mu_);
    return epoch_;
}

std::uint64_t LeaderLease::max_seen() const {
    std::lock_guard<std::mutex> lock(mu_);
    return max_seen_;
}

bool LeaderLease::is_primary() const {
    std::lock_guard<std::mutex> lock(mu_);
    return primary_;
}

bool LeaderLease::is_current() const {
    std::lock_guard<std::mutex> lock(mu_);
    return primary_ && epoch_ == max_seen_;
}

std::optional<std::uint64_t> LeaderLease::current_epoch() const {
    std::lock_guard<std::mutex> lock(mu_);
    if (primary_ && epoch_ == max_seen_) {
        return epoch_;
    }
    return std::nullopt;
}

std::uint64_t LeaderLease::promote() {
    std::lock_guard<std::recursive_mutex> gate(gate_);
    std::uint64_t next = 0;
    {
        std::lock_guard<std::mutex> lock(mu_);
        next = max_seen_ + 1;
        if (next % 2 != node_id_) {
            ++next;
        }
        if (next <= max_seen_) {
            return 0;  // wrapped: no larger owned epoch exists
        }
    }
    if (!save(next)) {  // gate_ keeps max_seen_ still meanwhile; mu_ is free for readers
        return 0;
    }
    std::lock_guard<std::mutex> lock(mu_);
    epoch_ = next;
    max_seen_ = next;
    saved_ = next;
    primary_ = true;
    return next;
}

bool LeaderLease::should_step_down_locked(std::uint64_t other_epoch) const {
    return primary_ && other_epoch >= epoch_;
}

bool LeaderLease::should_step_down(std::uint64_t other_epoch) const {
    std::lock_guard<std::mutex> lock(mu_);
    return should_step_down_locked(other_epoch);
}

bool LeaderLease::accept(std::uint64_t other_epoch) {
    {
        // A call that changes nothing does not wait for an in-flight apply, so
        // same-epoch heartbeats are never stalled by a slow handler.
        std::lock_guard<std::mutex> lock(mu_);
        if (other_epoch < max_seen_) {
            return false;
        }
        if (other_epoch == max_seen_ && saved_ == max_seen_ && !should_step_down_locked(other_epoch)) {
            return true;
        }
    }
    std::lock_guard<std::recursive_mutex> gate(gate_);
    {
        std::lock_guard<std::mutex> lock(mu_);
        if (other_epoch < max_seen_) {
            return false;
        }
        // Restrictive effects first: they hold even if the save fails.
        max_seen_ = other_epoch;
        if (should_step_down_locked(other_epoch)) {
            primary_ = false;
        }
        if (saved_ == other_epoch) {
            return true;
        }
    }
    if (!save(other_epoch)) {
        return false;
    }
    std::lock_guard<std::mutex> lock(mu_);
    saved_ = other_epoch;
    return true;
}

bool LeaderLease::accept_and_apply(std::uint64_t other_epoch, const std::function<void()>& apply) {
    std::lock_guard<std::recursive_mutex> gate(gate_);
    if (!accept(other_epoch)) {
        return false;
    }
    apply();
    return true;
}

HeartbeatMonitor::HeartbeatMonitor(LeaderLease& lease)
    : lease_(lease),
      running_primary_(false),
      running_backup_(false),
      promoted_(false),
      stepped_down_(false),
      primary_thread_(),
      backup_thread_(),
      backup_host_("127.0.0.1"),
      backup_port_(0),
      listen_port_(0),
      primary_fd_(-1),
      backup_fd_(-1),
      promoted_gateway_fd_(-1),
      promote_cb_() {}

HeartbeatMonitor::~HeartbeatMonitor() {
    stop();
}

bool HeartbeatMonitor::start_primary(const std::string& backup_host, std::uint16_t backup_port) {
    if (running_primary_.load(std::memory_order_acquire)) {
        return true;
    }

    primary_fd_ = ::socket(AF_INET, SOCK_DGRAM, 0);
    if (primary_fd_ < 0) {
        return false;
    }
    // The receive timeout paces the loop and lets it read epoch notifications.
    set_recv_timeout(primary_fd_, 100);

    backup_host_ = backup_host;
    backup_port_ = backup_port;
    running_primary_.store(true, std::memory_order_release);
    primary_thread_ = std::thread(&HeartbeatMonitor::primary_loop, this);
    return true;
}

bool HeartbeatMonitor::start_backup(std::uint16_t listen_port) {
    if (running_backup_.load(std::memory_order_acquire)) {
        return true;
    }

    backup_fd_ = ::socket(AF_INET, SOCK_DGRAM, 0);
    if (backup_fd_ < 0) {
        return false;
    }

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons(listen_port);

    if (::bind(backup_fd_, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
        ::close(backup_fd_);
        backup_fd_ = -1;
        return false;
    }

    set_recv_timeout(backup_fd_, 100);

    listen_port_ = listen_port;
    promoted_.store(false, std::memory_order_release);
    running_backup_.store(true, std::memory_order_release);
    backup_thread_ = std::thread(&HeartbeatMonitor::backup_loop, this);
    return true;
}

void HeartbeatMonitor::stop() {
    running_primary_.store(false, std::memory_order_release);
    running_backup_.store(false, std::memory_order_release);

    // Join before closing: the loops use the fds and exit within one receive timeout.
    if (primary_thread_.joinable()) {
        primary_thread_.join();
    }
    if (backup_thread_.joinable()) {
        backup_thread_.join();
    }

    if (primary_fd_ >= 0) {
        ::close(primary_fd_);
        primary_fd_ = -1;
    }
    if (backup_fd_ >= 0) {
        ::close(backup_fd_);
        backup_fd_ = -1;
    }
    if (promoted_gateway_fd_ >= 0) {
        ::close(promoted_gateway_fd_);
        promoted_gateway_fd_ = -1;
    }
}

bool HeartbeatMonitor::send_heartbeat() {
    if (primary_fd_ < 0 || backup_port_ == 0) {
        return false;
    }

    sockaddr_in dst{};
    dst.sin_family = AF_INET;
    dst.sin_port = htons(backup_port_);
    if (::inet_pton(AF_INET, backup_host_.c_str(), &dst.sin_addr) != 1) {
        return false;
    }

    std::uint8_t pkt[kHeartbeatBytes];
    encode_heartbeat(pkt, lease_.node_id(), lease_.epoch());
    const ssize_t n = ::sendto(primary_fd_, pkt, sizeof(pkt), 0,
                               reinterpret_cast<sockaddr*>(&dst), sizeof(dst));
    return n == static_cast<ssize_t>(sizeof(pkt));
}

void HeartbeatMonitor::set_promote_callback(std::function<void()> cb) {
    promote_cb_ = std::move(cb);
}

bool HeartbeatMonitor::promoted() const {
    return promoted_.load(std::memory_order_acquire);
}

bool HeartbeatMonitor::stepped_down() const {
    return stepped_down_.load(std::memory_order_acquire);
}

void HeartbeatMonitor::primary_loop() {
    while (running_primary_.load(std::memory_order_acquire)) {
        if (!lease_.is_primary()) {
            // Fenced: stop advertising the old epoch.
            stepped_down_.store(true, std::memory_order_release);
            return;
        }
        (void)send_heartbeat();

        std::uint8_t pkt[kHeartbeatBytes];
        const ssize_t n = ::recvfrom(primary_fd_, pkt, sizeof(pkt), 0, nullptr, nullptr);
        std::uint64_t other_epoch = 0;
        if (decode_heartbeat(pkt, n, lease_.node_id(), other_epoch)) {
            (void)lease_.accept(other_epoch);  // steps down per rule (e)
        }
    }
}

void HeartbeatMonitor::default_promote() {
    if (promoted_gateway_fd_ >= 0) {
        return;
    }

    promoted_gateway_fd_ = ::socket(AF_INET, SOCK_STREAM, 0);
    if (promoted_gateway_fd_ < 0) {
        return;
    }

    int one = 1;
    ::setsockopt(promoted_gateway_fd_, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons(9000);

    if (::bind(promoted_gateway_fd_, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0 ||
        ::listen(promoted_gateway_fd_, 16) != 0) {
        ::close(promoted_gateway_fd_);
        promoted_gateway_fd_ = -1;
    }
}

void HeartbeatMonitor::backup_loop() {
    int misses = 0;
    sockaddr_in peer{};
    bool have_peer = false;

    while (running_backup_.load(std::memory_order_acquire)) {
        std::uint8_t pkt[kHeartbeatBytes];
        sockaddr_in src{};
        socklen_t slen = sizeof(src);

        const ssize_t n = ::recvfrom(backup_fd_, pkt, sizeof(pkt), 0,
                                     reinterpret_cast<sockaddr*>(&src), &slen);

        std::uint64_t other_epoch = 0;
        if (decode_heartbeat(pkt, n, lease_.node_id(), other_epoch)) {
            peer = src;  // latest address, so a restarted old primary is still reachable
            have_peer = true;
            const bool fresh = lease_.accept(other_epoch);
            if (promoted_.load(std::memory_order_acquire) && !lease_.is_primary()) {
                promoted_.store(false, std::memory_order_release);
                stepped_down_.store(true, std::memory_order_release);
            }
            // A live peer counts even when its epoch could not be saved.
            if (fresh || other_epoch >= lease_.max_seen()) {
                misses = 0;
            }
        } else {
            ++misses;
            if (misses >= 3 && !lease_.is_primary() && lease_.promote() != 0) {
                promoted_.store(true, std::memory_order_release);
                if (promote_cb_) {
                    promote_cb_();
                } else {
                    default_promote();
                }
            }
        }

        // As primary, our heartbeat to the last known peer is its epoch notification.
        if (have_peer && lease_.is_primary()) {
            std::uint8_t out[kHeartbeatBytes];
            encode_heartbeat(out, lease_.node_id(), lease_.epoch());
            (void)::sendto(backup_fd_, out, sizeof(out), 0,
                           reinterpret_cast<sockaddr*>(&peer), sizeof(peer));
        }
    }
}
