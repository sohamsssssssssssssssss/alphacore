#include "replication.hpp"

#include "command_codec.hpp"

#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

#include <fcntl.h>
#include <poll.h>
#include <sys/stat.h>
#include <sys/time.h>

#include <cerrno>
#include <chrono>
#include <cstring>
#include <fstream>
#include <functional>
#include <iterator>

namespace {

#ifdef MSG_NOSIGNAL
constexpr int kSendFlags = MSG_NOSIGNAL;  // Linux: EPIPE instead of SIGPIPE
#else
constexpr int kSendFlags = 0;  // macOS uses SO_NOSIGPIPE on the socket
#endif

bool send_all(int fd, const std::uint8_t* data, std::size_t len) {
    std::size_t off = 0;
    while (off < len) {
        const ssize_t n = ::send(fd, data + off, len - off, kSendFlags);
        if (n <= 0) {
            return false;
        }
        off += static_cast<std::size_t>(n);
    }
    return true;
}

constexpr std::size_t kFrameHeaderBytes = 4 + 2 + 8;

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

enum class JournalTail {
    Whole,    // ends on a record boundary (or does not exist)
    Torn,     // ends part way through a record
    Corrupt,  // holds a length that no record can have
    Unreadable,
};

struct JournalScan {
    JournalTail tail;
    std::uint64_t whole_bytes;  // length of the leading run of whole records
};

// Walks [u32 length][payload] records, loading payloads only if `record` wants them.
JournalScan scan_journal(const std::string& path,
                         const std::function<void(std::vector<std::uint8_t>&&)>& record = nullptr) {
    struct stat st{};
    if (::stat(path.c_str(), &st) != 0) {
        return {errno == ENOENT ? JournalTail::Whole : JournalTail::Unreadable, 0};
    }
    const auto size = static_cast<std::uint64_t>(st.st_size);
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        return {JournalTail::Unreadable, 0};
    }
    std::uint64_t off = 0;
    while (off < size) {
        std::uint8_t header[4];
        if (size - off < sizeof(header)) {
            return {JournalTail::Torn, off};
        }
        if (!in.seekg(static_cast<std::streamoff>(off)) || !in.read(reinterpret_cast<char*>(header), sizeof(header))) {
            return {JournalTail::Unreadable, off};
        }
        const std::uint64_t len = get_be(header, 4);
        if (len == 0 || len > kMaxEntryBytes) {
            return {JournalTail::Corrupt, off};
        }
        if (len > size - off - sizeof(header)) {
            return {JournalTail::Torn, off};
        }
        if (record) {
            std::vector<std::uint8_t> payload(len);
            if (!in.read(reinterpret_cast<char*>(payload.data()), static_cast<std::streamsize>(len))) {
                return {JournalTail::Unreadable, off};
            }
            record(std::move(payload));
        }
        off += sizeof(header) + len;
    }
    return {JournalTail::Whole, off};
}

bool write_all(int fd, const std::uint8_t* data, std::size_t len) {
    for (std::size_t off = 0; off < len;) {
        const ssize_t n = ::write(fd, data + off, len - off);
        if (n > 0) {
            off += static_cast<std::size_t>(n);
        } else if (n == 0 || errno != EINTR) {
            return false;
        }
    }
    return true;
}

// Cuts the journal at `keep`, after saving what follows to <path>.tail-<keep>: those bytes may be a torn
// record, or damage with good records behind it, and the length-only format cannot tell which.
bool set_tail_aside(const std::string& path, std::uint64_t keep) {
    std::ifstream in(path, std::ios::binary);
    if (!in || !in.seekg(static_cast<std::streamoff>(keep))) {
        return false;
    }
    const std::vector<std::uint8_t> tail((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    const std::string aside = path + ".tail-" + std::to_string(keep);
    const int fd = ::open(aside.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0666);
    if (fd < 0) {
        return false;  // never overwrite an earlier one
    }
    const bool saved = write_all(fd, tail.data(), tail.size());
    ::close(fd);
    if (!saved) {
        ::unlink(aside.c_str());
        return false;
    }
    return ::truncate(path.c_str(), static_cast<off_t>(keep)) == 0;
}

}  // namespace

JournalContents ReplicationLog::read_journal(const std::string& path) {
    JournalContents out{{}, false};
    const JournalScan scan = scan_journal(
        path, [&](std::vector<std::uint8_t>&& payload) { out.records.push_back(std::move(payload)); });
    out.complete = scan.tail == JournalTail::Whole;
    return out;
}

bool ReplicationLog::journal_locked(const std::uint8_t* entry, std::size_t len) {
    if (journal_broken_) {
        return false;
    }
    if (!journal_checked_) {
        const JournalScan scan = scan_journal(journal_path_);
        if (scan.tail == JournalTail::Corrupt) {
            journal_broken_ = true;
            return false;
        }
        if (scan.tail == JournalTail::Unreadable ||
            (scan.tail == JournalTail::Torn && !set_tail_aside(journal_path_, scan.whole_bytes))) {
            return false;  // try again on the next append
        }
        journal_checked_ = true;
    }

    std::vector<std::uint8_t> record(4 + len);
    put_be(record.data(), len, 4);
    std::memcpy(record.data() + 4, entry, len);

    const int fd = ::open(journal_path_.c_str(), O_WRONLY | O_APPEND | O_CREAT | O_CLOEXEC, 0666);
    if (fd < 0) {
        return false;
    }
    struct stat st{};
    bool ok = ::fstat(fd, &st) == 0;
    if (ok && !write_all(fd, record.data(), record.size())) {
        ok = false;
        // Cut the partial record off; if that fails, nothing more may be written after it.
        journal_broken_ = ::ftruncate(fd, st.st_size) != 0;
    }
    ::close(fd);
    return ok;
}

ReplicationLog::ReplicationLog(const std::string& journal_path, LeaderLease& lease)
    : journal_path_(journal_path),
      lease_(lease),
      backup_host_("127.0.0.1"),
      backup_port_(0),
      sock_fd_(-1),
      running_(true),
      retry_thread_(),
      mu_(),
      buffered_() {
    retry_thread_ = std::thread(&ReplicationLog::retry_loop, this);
}

ReplicationLog::~ReplicationLog() {
    running_.store(false, std::memory_order_release);
    if (retry_thread_.joinable()) {
        retry_thread_.join();
    }
    close_connection();
}

bool ReplicationLog::connect_to_backup(const std::string& host, std::uint16_t port) {
    std::lock_guard<std::mutex> lock(mu_);
    backup_host_ = host;
    backup_port_ = port;
    if (sock_fd_ >= 0) {
        ::close(sock_fd_);
        sock_fd_ = -1;
    }
    return connect_locked();
}

void ReplicationLog::close_connection() {
    std::lock_guard<std::mutex> lock(mu_);
    if (sock_fd_ >= 0) {
        ::close(sock_fd_);
        sock_fd_ = -1;
    }
}

bool ReplicationLog::connect_locked() {
    if (backup_port_ == 0) {
        return false;
    }

    int fd = ::socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) {
        return false;
    }
#ifdef SO_NOSIGPIPE
    const int no_sigpipe = 1;
    if (::setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &no_sigpipe, sizeof(no_sigpipe)) != 0) {
        ::close(fd);
        return false;
    }
#endif

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(backup_port_);
    if (::inet_pton(AF_INET, backup_host_.c_str(), &addr.sin_addr) != 1) {
        ::close(fd);
        return false;
    }

    if (::connect(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
        ::close(fd);
        return false;
    }

    sock_fd_ = fd;
    flush_buffered_locked();
    return true;
}

bool ReplicationLog::send_frame_locked(const std::vector<std::uint8_t>& frame) {
    if (sock_fd_ < 0) {
        return false;
    }
    if (!send_all(sock_fd_, frame.data(), frame.size())) {
        ::close(sock_fd_);
        sock_fd_ = -1;
        return false;
    }
    return true;
}

void ReplicationLog::flush_buffered_locked() {
    while (!buffered_.empty() && sock_fd_ >= 0) {
        if (!send_frame_locked(buffered_.front())) {
            return;
        }
        buffered_.pop_front();
    }
}

bool ReplicationLog::append(const std::uint8_t* entry, std::size_t len) {
    return append_frame(entry, len, kReplicationFrameVersion);
}

bool ReplicationLog::append_command(const Order& command) {
    const std::vector<std::uint8_t> entry = command_codec::encode(command);
    return append_frame(entry.data(), entry.size(), kCommandFrameVersion);
}

bool ReplicationLog::append_frame(const std::uint8_t* entry, std::size_t len, std::uint16_t version) {
    if (entry == nullptr || len == 0 || len > kMaxEntryBytes) {
        return false;
    }
    // The lease is read under mu_: an append that waited behind a blocked send must see a lapse.
    std::lock_guard<std::mutex> lock(mu_);
    // Buffered frames keep the epoch they were appended under, so a receiver
    // that has since seen a newer epoch rejects them after a heal.
    const std::optional<std::uint64_t> epoch = lease_.current_epoch();
#ifdef ALPHACORE_TEST_HOOKS
    if (replication_test_hooks::after_lease_read) replication_test_hooks::after_lease_read();
#endif
    if (!epoch) {
        return false;
    }
    std::vector<std::uint8_t> frame(kFrameHeaderBytes + len);
    put_be(frame.data(), len, 4);
    put_be(frame.data() + 4, version, 2);
    put_be(frame.data() + 6, *epoch, 8);
    std::memcpy(frame.data() + kFrameHeaderBytes, entry, len);

    if (!journal_locked(entry, len)) {
        return false;  // do not replicate what is not journaled
    }
    if (!send_frame_locked(frame)) {
        buffered_.push_back(std::move(frame));
    }
    return true;
}

void ReplicationLog::retry_loop() {
    while (running_.load(std::memory_order_acquire)) {
        {
            std::lock_guard<std::mutex> lock(mu_);
            if (sock_fd_ < 0) {
                (void)connect_locked();
            } else {
                flush_buffered_locked();
            }
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(500));
    }
}

BackupReceiver::BackupReceiver(LeaderLease& lease)
    : lease_(lease),
      running_(false),
      listening_ready_(false),
      rejected_stale_(0),
      thread_(),
      apply_handler_(),
      apply_mu_(),
      listen_fd_(-1),
      conn_fd_(-1) {}

BackupReceiver::~BackupReceiver() {
    stop();
}

void BackupReceiver::set_apply_handler(std::function<void(const std::vector<std::uint8_t>&)> handler) {
    std::lock_guard<std::mutex> lock(apply_mu_);
    apply_handler_ = std::move(handler);
}

void BackupReceiver::listen(std::uint16_t port) {
    bool expected = false;
    if (!running_.compare_exchange_strong(expected, true, std::memory_order_acq_rel)) {
        return;
    }
    thread_ = std::thread(&BackupReceiver::run, this, port);
}

void BackupReceiver::stop() {
    running_.store(false, std::memory_order_release);
    listening_ready_.store(false, std::memory_order_release);

    // Only the receiver thread uses the fds; it wakes every 100 ms to see
    // running_ == false, so join first and close afterwards (no cross-thread close).
    if (thread_.joinable()) {
        thread_.join();
    }
    for (int* fd : {&conn_fd_, &listen_fd_}) {
        if (*fd >= 0) {
            ::close(*fd);
            *fd = -1;
        }
    }
}

bool BackupReceiver::is_listening() const {
    return listening_ready_.load(std::memory_order_acquire);
}

std::size_t BackupReceiver::rejected_stale() const {
    return rejected_stale_.load(std::memory_order_acquire);
}

bool BackupReceiver::recv_exact(int fd, std::uint8_t* out, std::size_t len) {
    std::size_t off = 0;
    while (off < len && running_.load(std::memory_order_acquire)) {
        const ssize_t n = ::recv(fd, out + off, len - off, 0);
        if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) {
            continue;  // receive timeout: re-check running_
        }
        if (n <= 0) {
            return false;
        }
        off += static_cast<std::size_t>(n);
    }
    return off == len;
}

void BackupReceiver::apply_entry(const std::vector<std::uint8_t>& entry) {
    std::function<void(const std::vector<std::uint8_t>&)> cb;
    {
        std::lock_guard<std::mutex> lock(apply_mu_);
        cb = apply_handler_;
    }
    if (cb) {
        cb(entry);
    }
}

void BackupReceiver::run(std::uint16_t port) {
    listen_fd_ = ::socket(AF_INET, SOCK_STREAM, 0);
    if (listen_fd_ < 0) {
        running_.store(false, std::memory_order_release);
        return;
    }

    int one = 1;
    ::setsockopt(listen_fd_, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons(port);

    if (::bind(listen_fd_, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0 ||
        ::listen(listen_fd_, 1) != 0) {
        ::close(listen_fd_);
        listen_fd_ = -1;
        running_.store(false, std::memory_order_release);
        return;
    }
    listening_ready_.store(true, std::memory_order_release);

    while (running_.load(std::memory_order_acquire)) {
        pollfd pfd{listen_fd_, POLLIN, 0};
        if (::poll(&pfd, 1, 100) <= 0) {
            continue;  // timeout: re-check running_
        }
        sockaddr_in caddr{};
        socklen_t clen = sizeof(caddr);
        conn_fd_ = ::accept(listen_fd_, reinterpret_cast<sockaddr*>(&caddr), &clen);
        if (conn_fd_ < 0) {
            continue;
        }
        timeval tv{};
        tv.tv_usec = 100 * 1000;
        ::setsockopt(conn_fd_, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));

        while (running_.load(std::memory_order_acquire)) {
            std::uint8_t header[kFrameHeaderBytes];
            if (!recv_exact(conn_fd_, header, sizeof(header))) {
                break;
            }
            const auto len = static_cast<std::uint32_t>(get_be(header, 4));
            const std::uint64_t version = get_be(header + 4, 2);
            if ((version != kReplicationFrameVersion && version != kCommandFrameVersion) || len > kMaxEntryBytes) {
                break;  // unknown version or oversized frame: drop the connection
            }
            const std::uint64_t epoch = get_be(header + 6, 8);
            std::vector<std::uint8_t> entry(len);
            if (!recv_exact(conn_fd_, entry.data(), len)) {
                break;
            }
            // rule (d): epoch < max_seen is rejected
            if (!lease_.accept_and_apply(epoch, [&] { apply_entry(entry); })) {
                rejected_stale_.fetch_add(1, std::memory_order_acq_rel);
            }
        }

        ::close(conn_fd_);
        conn_fd_ = -1;
    }
}

namespace command_codec {
namespace {
constexpr std::uint8_t kMagic0 = 'A';
constexpr std::uint8_t kMagic1 = 'C';
constexpr std::uint8_t kVersion = 1;
constexpr std::size_t kBytes = 50;

void put(std::vector<std::uint8_t>& out, std::uint64_t value, int bytes) {
    for (int i = bytes - 1; i >= 0; --i) out.push_back(static_cast<std::uint8_t>(value >> (8 * i)));
}
std::uint64_t take(const std::uint8_t*& at, int bytes) {
    std::uint64_t value = 0;
    for (int i = 0; i < bytes; ++i) value = (value << 8) | *at++;
    return value;
}
}  // namespace

// [magic 2][version 1][type 1][order id 8][symbol 4][owner 4][price 8][qty 4][side 1][quiet 1][time 8]
// [session 4][account 4], big-endian.
std::vector<std::uint8_t> encode(const Order& command) {
    std::vector<std::uint8_t> out{kMagic0, kMagic1, kVersion, static_cast<std::uint8_t>(command.command)};
    out.reserve(kBytes);
    put(out, command.order_id, 8);
    put(out, command.symbol_id, 4);
    put(out, command.source, 4);
    put(out, static_cast<std::uint64_t>(command.price), 8);
    put(out, command.qty, 4);
    put(out, static_cast<std::uint8_t>(command.side), 1);
    put(out, command.quiet ? 1 : 0, 1);
    put(out, command.timestamp_ns, 8);
    put(out, command.session_id, 4);
    put(out, command.account_id, 4);
    return out;
}

bool decode(const std::uint8_t* data, std::size_t len, Order& command) {
    if (len != kBytes || data[0] != kMagic0 || data[1] != kMagic1 || data[2] != kVersion ||
        data[3] > static_cast<std::uint8_t>(CommandType::Execute)) {
        return false;
    }
    const std::uint8_t* at = data + 4;
    Order out;
    out.command = static_cast<CommandType>(data[3]);
    out.order_id = take(at, 8);
    out.symbol_id = static_cast<std::uint32_t>(take(at, 4));
    out.source = static_cast<std::uint32_t>(take(at, 4));
    out.price = static_cast<std::int64_t>(take(at, 8));
    out.qty = static_cast<std::uint32_t>(take(at, 4));
    const std::uint64_t side = take(at, 1);
    const std::uint64_t quiet = take(at, 1);
    if (side > 1 || quiet > 1) {
        return false;
    }
    out.side = static_cast<Side>(side);
    out.quiet = quiet == 1;
    out.timestamp_ns = take(at, 8);
    out.session_id = static_cast<std::uint32_t>(take(at, 4));
    out.account_id = static_cast<std::uint32_t>(take(at, 4));
    command = out;
    return true;
}

}  // namespace command_codec
