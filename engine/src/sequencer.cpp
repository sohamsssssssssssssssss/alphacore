#include "sequencer.hpp"

#include <dirent.h>
#include <sys/file.h>
#include <sys/stat.h>

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <thread>
#include <utility>

#include "command_codec.hpp"
#include "durable_file.hpp"

namespace {

constexpr std::uint32_t kJournalMagic = 0x4143574c;   // "ACWL"
constexpr std::uint32_t kSnapshotMagic = 0x4143534e;  // "ACSN"
constexpr std::uint32_t kVersion = 1;
constexpr std::size_t kPayloadBytes = 50;                          // command_codec
constexpr std::size_t kRecordBytes = 4 + 8 + 2 + kPayloadBytes + 4;  // length, seq, version, payload, crc
constexpr std::size_t kHeaderBytes = 4 + 4 + 44 + 4;               // magic, version, config, crc
constexpr std::size_t kSnapshotFixedBytes = 4 + 4 + 44 + 8 + 4 + 8 + 4 + 8 + 4;
constexpr std::size_t kSnapshotOrderBytes = kPayloadBytes + 4;

using Bytes = std::vector<std::uint8_t>;

void put(Bytes& out, std::uint64_t v, int bytes) {
    for (int i = bytes - 1; i >= 0; --i) out.push_back(static_cast<std::uint8_t>(v >> (8 * i)));
}
std::uint64_t take(const std::uint8_t*& at, int bytes) {
    std::uint64_t v = 0;
    for (int i = 0; i < bytes; ++i) v = (v << 8) | *at++;
    return v;
}
void seal(Bytes& out, std::size_t from = 0) { put(out, durable::crc32(out.data() + from, out.size() - from), 4); }
std::uint32_t chained(std::uint32_t before, const std::uint8_t* record) {
    Bytes link;
    put(link, before, 4);
    link.insert(link.end(), record + kRecordBytes - 4, record + kRecordBytes);
    return durable::crc32(link.data(), link.size());
}
bool sealed(const std::uint8_t* p, std::size_t n) {
    const std::uint8_t* at = p + n - 4;
    return take(at, 4) == durable::crc32(p, n - 4);
}

void put_config(Bytes& out, const SequencerConfig& c) {
    put(out, c.workers, 4);
    put(out, static_cast<std::uint64_t>(c.min_price), 8);
    put(out, static_cast<std::uint64_t>(c.max_price), 8);
    put(out, static_cast<std::uint64_t>(c.tick_size), 8);
    put(out, static_cast<std::uint64_t>(c.price_band), 8);
    put(out, c.max_books, 8);
}
SequencerConfig take_config(const std::uint8_t*& at) {
    SequencerConfig c;
    c.workers = static_cast<std::uint32_t>(take(at, 4));
    c.min_price = static_cast<std::int64_t>(take(at, 8));
    c.max_price = static_cast<std::int64_t>(take(at, 8));
    c.tick_size = static_cast<std::int64_t>(take(at, 8));
    c.price_band = static_cast<std::int64_t>(take(at, 8));
    c.max_books = take(at, 8);
    return c;
}

Bytes header_of(const SequencerConfig& config) {
    Bytes out;
    put(out, kJournalMagic, 4);
    put(out, kVersion, 4);
    put_config(out, config);
    seal(out);
    return out;
}

// Test point before each step; false means "fail this step".
bool step([[maybe_unused]] const char* point) {
#ifdef ALPHACORE_TEST_HOOKS
    if (sequencer_test_hooks::step) return sequencer_test_hooks::step(point);
#endif
    return true;
}

[[noreturn]] void refuse(const std::string& path, const std::string& why) {
    throw std::runtime_error("journal " + path + ": " + why);
}

bool write_at(int fd, const std::uint8_t* data, std::size_t len, std::uint64_t offset) {
    for (std::size_t off = 0; off < len;) {
        const ssize_t n = ::pwrite(fd, data + off, len - off, static_cast<off_t>(offset + off));
        if (n > 0) off += static_cast<std::size_t>(n);
        else if (n == 0 || errno != EINTR) return false;
    }
    return true;
}

// write_at with a test point part way through.
bool write_split(int fd, const Bytes& data, std::uint64_t offset, [[maybe_unused]] const char* point) {
#ifdef ALPHACORE_TEST_HOOKS
    const std::size_t first = std::min(sequencer_test_hooks::split, data.size());
    return write_at(fd, data.data(), first, offset) && step(point) &&
           write_at(fd, data.data() + first, data.size() - first, offset + first);
#else
    return write_at(fd, data.data(), data.size(), offset);
#endif
}

// The flush test point sits inside, so a call removed by mistake is missed by the tests.
bool flush(int fd, const char* point) { return step(point) && durable::flush(fd); }

bool flush_dir(const std::string& path) {
    const int fd = ::open(durable::parent_dir(path).c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    const bool ok = flush(fd, "dirsync");
    ::close(fd);
    return ok;
}

bool read_all(int fd, Bytes& out) {
    struct stat st{};
    if (::fstat(fd, &st) != 0) return false;
    out.resize(static_cast<std::size_t>(st.st_size));
    for (std::size_t off = 0; off < out.size();) {
        const ssize_t n = ::pread(fd, out.data() + off, out.size() - off, static_cast<off_t>(off));
        if (n > 0) off += static_cast<std::size_t>(n);
        else if (n == 0 || errno != EINTR) return false;
    }
    return true;
}

// Checks everything and changes nothing. A file cut short inside the header gives no config.
JournalData parse(const std::string& path, const Bytes& file) {
    JournalData data;
    if (file.size() < kHeaderBytes) {
        Bytes start;
        put(start, kJournalMagic, 4);
        put(start, kVersion, 4);
        // std::equal, not memcmp: an empty file has a null data().
        if (!std::equal(file.begin(), file.begin() + static_cast<long>(std::min(file.size(), start.size())), start.begin())) {
            refuse(path, "not a sequencer journal (an old ReplicationLog journal, or another file)");
        }
        data.torn_bytes = file.size();
        return data;
    }
    const std::uint8_t* at = file.data();
    if (take(at, 4) != kJournalMagic) {
        refuse(path, "not a sequencer journal (an old ReplicationLog journal, or another file)");
    }
    if (take(at, 4) != kVersion || !sealed(file.data(), kHeaderBytes)) refuse(path, "damaged header");
    data.config = take_config(at);

    std::size_t off = kHeaderBytes;
    while (off < file.size()) {
        const std::size_t left = file.size() - off;
        const std::uint8_t* p = file.data() + off;
        const std::string where = "bad record at offset " + std::to_string(off) + ": ";
        if (left < 4) break;  // torn
        at = p;
        if (take(at, 4) != kPayloadBytes) {
            // At most one record of zeros: the file grew but the data never arrived. More could be
            // acknowledged records wiped, so that is refused.
            if (left <= kRecordBytes && std::all_of(p, p + left, [](std::uint8_t b) { return b == 0; })) break;
            refuse(path, where + "wrong length");
        }
        if (left < kRecordBytes) break;  // torn
        if (!sealed(p, kRecordBytes)) refuse(path, where + "checksum");
        if (take(at, 8) != data.commands.size() + 1) refuse(path, where + "sequence number");
        Order command;
        if (take(at, 2) != kVersion || !command_codec::decode(at, kPayloadBytes, command)) {
            refuse(path, where + "unknown version or payload");
        }
        data.checksums.push_back(chained(data.checksums.empty() ? 0 : data.checksums.back(), p));
        data.commands.push_back(command);
        off += kRecordBytes;
    }
    data.whole_bytes = off;
    data.torn_bytes = file.size() - off;
    return data;
}

// Snapshot files of `path`, newest first, with their sequence numbers.
std::vector<std::pair<std::uint64_t, std::string>> snapshot_files(const std::string& path) {
    const std::string dir = durable::parent_dir(path);
    const std::string prefix = path.substr(path.rfind('/') + 1) + ".snap-";
    std::vector<std::pair<std::uint64_t, std::string>> found;
    DIR* d = ::opendir(dir.c_str());
    if (d == nullptr) refuse(path, "cannot read its directory");
    while (const dirent* entry = ::readdir(d)) {
        const std::string name = entry->d_name;
        if (name.size() <= prefix.size() || name.compare(0, prefix.size(), prefix) != 0) continue;
        const std::string digits = name.substr(prefix.size());
        if (digits.size() > 19 || digits.find_first_not_of("0123456789") != std::string::npos) continue;  // .tmp
        found.emplace_back(std::stoull(digits), dir + "/" + name);
    }
    ::closedir(d);
    std::sort(found.rbegin(), found.rend());
    return found;
}

struct Snapshot {
    std::uint64_t seq{0};
    std::uint32_t checksum{0};
    std::uint64_t next_order_id{0};
    std::uint32_t next_source{0};
    std::vector<Order> orders;  // qty is what is open, filled what has traded
};

bool load_snapshot(const std::string& file, const SequencerConfig& config, Snapshot& out) {
    const int fd = ::open(file.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    Bytes bytes;
    const bool read = read_all(fd, bytes);
    ::close(fd);
    if (!read || bytes.size() < kSnapshotFixedBytes || !sealed(bytes.data(), bytes.size())) return false;
    const std::uint8_t* at = bytes.data();
    if (take(at, 4) != kSnapshotMagic || take(at, 4) != kVersion || !(take_config(at) == config)) return false;
    out.seq = take(at, 8);
    out.checksum = static_cast<std::uint32_t>(take(at, 4));
    out.next_order_id = take(at, 8);
    out.next_source = static_cast<std::uint32_t>(take(at, 4));
    const std::uint64_t count = take(at, 8);
    if (out.seq == 0 || (bytes.size() - kSnapshotFixedBytes) % kSnapshotOrderBytes != 0 ||
        count != (bytes.size() - kSnapshotFixedBytes) / kSnapshotOrderBytes) {
        return false;
    }
    out.orders.clear();
    for (std::uint64_t i = 0; i < count; ++i) {
        Order order;
        if (!command_codec::decode(at, kPayloadBytes, order)) return false;
        at += kPayloadBytes;
        order.filled = static_cast<std::uint32_t>(take(at, 4));
        out.orders.push_back(order);
    }
    return true;
}

}  // namespace

JournalData Sequencer::read_journal(const std::string& path) {
    const int fd = ::open(path.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) refuse(path, std::string("cannot open: ") + std::strerror(errno));
    Bytes file;
    const bool read = read_all(fd, file);
    ::close(fd);
    if (!read) refuse(path, "cannot read");
    return parse(path, file);
}

Sequencer::Sequencer(MatchingEngine& engine, const std::string& path, Options options)
    : engine_(engine), path_(path.find('/') == std::string::npos ? "./" + path : path), options_(options) {
    if (engine_.started_.load() || !engine_.snapshot_all().empty()) {
        refuse(path_, "the engine must be new and not started");
    }
    fd_ = ::open(path_.c_str(), O_RDWR | O_CREAT | O_CLOEXEC, 0644);
    if (fd_ < 0) refuse(path_, std::string("cannot open: ") + std::strerror(errno));
    try {
        recover();
    } catch (...) {
        ::close(fd_);
        throw;
    }
}

Sequencer::~Sequencer() {
    ::close(fd_);  // releases the lock
}

SequencerConfig Sequencer::config() const {
    return {static_cast<std::uint32_t>(engine_.workers_.size()), engine_.min_price_,  engine_.max_price_,
            engine_.tick_size_,                                  engine_.price_band_, engine_.workers_[0]->max_books_};
}

void Sequencer::recover() {
    // On the journal itself, which is never renamed: two names for one file still meet here.
    if (::flock(fd_, LOCK_EX | LOCK_NB) != 0) refuse(path_, std::string("in use: ") + std::strerror(errno));
    Bytes file;
    if (!read_all(fd_, file)) refuse(path_, "cannot read");
    const SequencerConfig here = config();
    const Bytes header = header_of(here);
    const auto snapshots = snapshot_files(path_);

    JournalData data = parse(path_, file);
    const bool fresh = file.size() < kHeaderBytes;
    if (fresh) {
        // Killed while the header was being written, or new. Nothing was ever acknowledged from such a file.
        if (!std::equal(file.begin(), file.end(), header.begin())) refuse(path_, "damaged header");
        if (!snapshots.empty()) refuse(path_, "there are snapshots but no journal: records are missing");
    } else if (!(data.config == here)) {
        refuse(path_, "written by an engine of another configuration");
    }

    Snapshot snapshot;
    for (const auto& [seq, name] : snapshots) {
        Snapshot candidate;
        if (!load_snapshot(name, here, candidate) || candidate.seq != seq) continue;
        if (seq > data.commands.size()) refuse(path_, "ends before " + name + ": acknowledged records are missing");
        if (candidate.checksum != data.checksums[seq - 1]) continue;  // another journal's
        snapshot = std::move(candidate);
        break;
    }

    // Everything checked; only now is anything written.
    if (fresh) {
        if (!write_at(fd_, header.data(), header.size(), 0)) refuse(path_, "cannot write the header");
        data.whole_bytes = header.size();
    } else if (data.torn_bytes != 0) {
        recovery_.torn_bytes = data.torn_bytes;
        if (!step("recover-truncate") || ::ftruncate(fd_, static_cast<off_t>(data.whole_bytes)) != 0) {
            refuse(path_, "cannot cut the torn tail");
        }
    }
    // What survived a killed process may still be only in the page cache.
    if (!flush(fd_, "recover-flush") || !flush_dir(path_)) refuse(path_, "cannot flush");
    bytes_ = data.whole_bytes;
    seq_ = data.commands.size();
    checksum_ = seq_ ? data.checksums.back() : 0;

    const Idle drop = [this] { discard_events(); };
    engine_.start();
    std::size_t n = 0;
    const auto feed = [&](const Order& command, const char* point) {
        (void)step(point);
        if (!apply(command, drop)) refuse(path_, "the engine was stopped during recovery");
        if (++n % 1024 == 0) discard_events();
    };
    const auto refusals = [&] {
        return engine_.rejected_orders() - engine_.reject_count(RejectReason::QueueFull) -
               engine_.reject_count(RejectReason::EngineStopping);
    };
    const std::uint64_t before = refusals();
    for (const Order& order : snapshot.orders) {
        Order add = order;
        add.command = CommandType::New;
        add.qty = order.qty + order.filled;
        feed(add, "recover-restore");
        if (order.filled != 0) {
            Order fill = order;
            fill.command = CommandType::Execute;
            fill.qty = order.filled;
            feed(fill, "recover-restore");
        }
    }
    if (snapshot.seq != 0) {
        quiesce();
        if (refusals() != before) refuse(path_, "a snapshot order was refused");
        engine_.next_order_id_.store(std::max(engine_.next_order_id_.load(), snapshot.next_order_id));
        engine_.next_source_.store(std::max(engine_.next_source_.load(), snapshot.next_source));
    }
    for (std::size_t i = snapshot.seq; i < data.commands.size(); ++i) feed(data.commands[i], "recover-replay");
    // Replayed trades and reports were published before the restart, or are lost: never again.
    quiesce();
    discard_events();

    recovery_.snapshot_seq = snapshot_seq_ = snapshot.seq;
    recovery_.replayed = data.commands.size() - snapshot.seq;
}

void Sequencer::discard_events() {
    Event event;
    while (engine_.pop_event(event)) {
    }
    Reject reject{};
    while (engine_.pop_reject(reject)) {
    }
}

// Stopping drains every worker; events that find the queue full are set aside, not lost.
void Sequencer::quiesce() {
    engine_.stop();
    engine_.start();
}

// The record is already in the journal, so a queue that is full for the moment is retried, never skipped.
bool Sequencer::apply(const Order& command, const Idle& idle) {
    for (;;) {
        RejectReason why = RejectReason::QueueFull;  // what a test that fails this step stands for
        if (step("apply") && engine_.replay(command, &why)) return true;
        if (why != RejectReason::QueueFull && why != RejectReason::EngineStopping) return true;
        if (!engine_.started_.load()) return false;  // a stopped engine's queue never empties
        if (idle) idle();
        else std::this_thread::yield();
    }
}

std::uint64_t Sequencer::append(const Order& command, RejectReason* why) {
    if (command.command == CommandType::New && command.order_id >= MatchingEngine::kIssuedIdBase) {
        if (why != nullptr) *why = RejectReason::ReservedOrderId;
        return 0;
    }
    return hold(command, why);
}

std::uint64_t Sequencer::append_issued(const Order& command, RejectReason* why) { return hold(command, why); }

std::uint64_t Sequencer::hold(const Order& command, RejectReason* why) {
    if (failed_) return 0;
    // What route() refuses for the command itself; these must not reach the journal as accepted commands.
    const bool priced = command.command == CommandType::New || command.command == CommandType::Modify ||
                        command.command == CommandType::Replace;
    const auto reject = [&](RejectReason reason) {
        if (why != nullptr) *why = reason;
        return std::uint64_t{0};
    };
    if (priced && (command.price < engine_.min_price_ || command.price >= engine_.max_price_)) {
        return reject(RejectReason::PriceOutOfRange);
    }
    if (priced && (command.price - engine_.min_price_) % engine_.tick_size_ != 0) {
        return reject(RejectReason::PriceOffTick);
    }
    if (command.qty == 0 && (command.command == CommandType::New || command.command == CommandType::Execute)) {
        return reject(RejectReason::ZeroQty);
    }

    const std::uint64_t seq = seq_ + held_.size() + 1;
    const Bytes payload = command_codec::encode(command);
    Held held;
    // Apply what a recovery would read back, not the caller's object.
    if (!command_codec::decode(payload.data(), payload.size(), held.command)) return reject(RejectReason::SafetyCheck);
    put(held.record, kPayloadBytes, 4);
    put(held.record, seq, 8);
    put(held.record, kVersion, 2);
    held.record.insert(held.record.end(), payload.begin(), payload.end());
    seal(held.record);
    held_.push_back(std::move(held));
    return seq;
}

bool Sequencer::commit(const Done& done, const Idle& idle) {
    if (failed_ || committing_) return false;
    if (held_.empty()) return true;
    std::vector<Held> batch;
    batch.swap(held_);
    Bytes out;
    out.reserve(batch.size() * kRecordBytes);
    for (const Held& h : batch) out.insert(out.end(), h.record.begin(), h.record.end());

    if (!(step("write") && write_split(fd_, out, bytes_, "mid-write") && step("written") && flush(fd_, "flush"))) {
        // Never flush again: after a failed flush the kernel may have dropped the data. Cut the batch off so
        // that a later reader does not take it for durable.
        failed_ = true;
        if (::ftruncate(fd_, static_cast<off_t>(bytes_)) != 0) {
            // Nothing more to try: the batch was not acknowledged, so it may or may not be there after a restart.
        }
        return false;
    }
    (void)step("flushed");
    bytes_ += out.size();
    for (std::size_t at = 0; at < out.size(); at += kRecordBytes) checksum_ = chained(checksum_, out.data() + at);
    const std::uint64_t first = seq_ + 1;
    seq_ += batch.size();

    committing_ = true;
    try {
        for (std::size_t i = 0; i < batch.size(); ++i) {
            if (!apply(batch[i].command, idle)) {
                failed_ = true;
                break;
            }
            (void)step("applied");
            if (done) done(batch[i].command, first + i);
        }
    } catch (...) {
        failed_ = true;  // the rest of the batch is not applied, so nothing may run on this book
        committing_ = false;
        throw;
    }
    committing_ = false;
    if (failed_) return false;
    if (options_.snapshot_every != 0 && seq_ - snapshot_seq_ >= options_.snapshot_every) (void)snapshot();
    return true;
}

bool Sequencer::cancel_issued_orders(const Idle& idle) {
    // A stopped engine still queues, and stop() does not drain it: its book may be behind the journal.
    if (failed_ || committing_ || !engine_.started_.load()) return false;
    quiesce();
    for (const BookSnapshot& book : engine_.snapshot_all()) {
        for (const auto* side : {&book.bids, &book.asks}) {
            for (const LevelSnapshot& level : side->levels) {
                for (const OrderSnapshot& order : level.orders) {
                    if (order.order_id < MatchingEngine::kIssuedIdBase) continue;
                    Order cancel;
                    cancel.command = CommandType::Cancel;
                    cancel.order_id = order.order_id;
                    cancel.symbol_id = book.symbol_id;
                    cancel.source = order.source;
                    if (hold(cancel, nullptr) == 0) return false;
                }
            }
        }
    }
    return commit({}, idle);
}

bool Sequencer::snapshot() {
    // Stopped by someone else: commands may be queued that the books do not show yet.
    if (failed_ || committing_ || seq_ == 0 || !engine_.started_.load()) return false;
    snapshot_seq_ = seq_;  // also after a failure: the next try is a full interval later

    engine_.stop();
    const std::vector<BookSnapshot> books = engine_.snapshot_all();
    engine_.start();

    Bytes orders;
    std::uint64_t count = 0;
    for (const BookSnapshot& book : books) {
        for (const auto* side : {&book.bids, &book.asks}) {
            for (const LevelSnapshot& level : side->levels) {
                for (const OrderSnapshot& o : level.orders) {
                    if (o.qty > std::numeric_limits<std::uint32_t>::max() - o.filled) return false;
                    Order order(o.order_id, level.price, o.qty, o.side, book.symbol_id, o.timestamp_ns,
                                o.session_id, o.account_id);
                    order.source = o.source;
                    const Bytes payload = command_codec::encode(order);
                    orders.insert(orders.end(), payload.begin(), payload.end());
                    put(orders, o.filled, 4);
                    ++count;
                }
            }
        }
    }
    Bytes out;
    put(out, kSnapshotMagic, 4);
    put(out, kVersion, 4);
    put_config(out, config());
    put(out, seq_, 8);
    put(out, checksum_, 4);
    put(out, engine_.next_order_id_.load(), 8);
    put(out, engine_.next_source_.load(), 4);
    put(out, count, 8);
    out.insert(out.end(), orders.begin(), orders.end());
    seal(out);

    const std::string name = path_ + ".snap-" + std::to_string(seq_);
    const std::string tmp = name + ".tmp";
    if (!step("snap-write")) return false;
    const int fd = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (fd < 0) return false;
    bool ok = write_split(fd, out, 0, "snap-mid-write") && flush(fd, "snap-flush");
    ok = (::close(fd) == 0) && ok;
    if (!(ok && step("snap-rename") && ::rename(tmp.c_str(), name.c_str()) == 0)) {
        ::unlink(tmp.c_str());
        return false;
    }
    (void)step("snap-renamed");
    if (!flush_dir(path_)) return false;
    const auto files = snapshot_files(path_);
    for (std::size_t i = 2; i < files.size(); ++i) ::unlink(files[i].second.c_str());
    return true;
}

bool Sequencer::failed() const { return failed_; }
std::uint64_t Sequencer::last_seq() const { return seq_; }
