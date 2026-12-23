// Cancel / modify cases from CANCEL_MODIFY_SPEC.md. Each runs in its own process, so a hang or crash is a FAIL.
// Usage: cancel_test [case-name-prefix]
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#include <atomic>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <memory>
#include <string>
#include <thread>
#include <vector>

#include "cancel_reference.hpp"
#include "command_codec.hpp"
#include "heartbeat.hpp"
#include "itch_parser.hpp"
#include "replication.hpp"

#define CHECK(x)                                                   \
    do {                                                           \
        if (!(x)) {                                                \
            std::printf("  CHECK failed line %d: %s\n", __LINE__, #x); \
            return false;                                          \
        }                                                          \
    } while (0)

namespace {

using difftest::report_line;
using difftest::trade_line;
using Lines = std::vector<std::string>;

std::unique_ptr<MatchingEngine> engine() {
    auto e = std::make_unique<MatchingEngine>(1, 1, 1000, 1);
    e->start();
    return e;
}

bool add(MatchingEngine& e, std::uint64_t id, Side side, std::int64_t px, std::uint32_t qty,
         std::uint32_t owner = 0, std::uint32_t symbol = 1) {
    Order o(id, px, qty, side, symbol);
    o.source = owner;
    return e.route(o);
}

// Stops the engine and returns everything it said, in order.
Lines events(MatchingEngine& e) {
    e.stop();
    Lines out;
    Event event;
    while (e.pop_event(event)) {
        if (const Trade* t = std::get_if<Trade>(&event))
            out.push_back(trade_line(t->buy_order_id, t->sell_order_id, t->price, t->qty));
        else
            out.push_back(report_line(std::get<Report>(event)));
    }
    return out;
}

bool same(const Lines& got, const Lines& want) {
    if (got == want) return true;
    for (const auto& s : got) std::printf("    got:  %s\n", s.c_str());
    for (const auto& s : want) std::printf("    want: %s\n", s.c_str());
    return false;
}

// "id:open/filled@price" for every resting order, bids then asks, best first.
std::string book(const MatchingEngine& e) {
    std::string out;
    for (const BookSnapshot& b : e.snapshot_all()) {
        for (const BookSideSnapshot* side : {&b.bids, &b.asks})
            for (const auto& level : side->levels)
                for (const auto& o : level.orders)
                    out += std::to_string(o.order_id) + ":" + std::to_string(o.qty) + "/" + std::to_string(o.filled) +
                           "@" + std::to_string(level.price) + " ";
    }
    return out;
}

bool cancel_resting() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    CHECK(e->cancel(1, 1));
    CHECK(same(events(*e), {"cancelled 1 px 100 filled 0 leaves 10"}));
    CHECK(book(*e).empty());
    return true;
}

bool cancel_after_full_fill_is_rejected() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    add(*e, 2, Side::ASK, 100, 10);
    CHECK(e->cancel(1, 1));
    CHECK(same(events(*e), {"trade 1/2 10@100", "cancel-rejected 1 unknown or closed order"}));
    CHECK(e->reject_count(RejectReason::UnknownOrder) == 1);
    return true;
}

bool cancel_after_partial_fill_reports_filled() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    add(*e, 2, Side::ASK, 100, 4);
    CHECK(e->cancel(1, 1));
    CHECK(same(events(*e), {"trade 1/2 4@100", "cancelled 1 px 100 filled 4 leaves 6"}));
    CHECK(book(*e).empty());
    return true;
}

bool cancel_twice_is_rejected() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    e->cancel(1, 1);
    e->cancel(1, 1);
    e->modify(1, 1, 100, 5);
    CHECK(same(events(*e), {"cancelled 1 px 100 filled 0 leaves 10", "cancel-rejected 1 unknown or closed order",
                            "modify-rejected 1 unknown or closed order"}));
    return true;
}

bool modify_after_full_fill_is_rejected() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    add(*e, 2, Side::ASK, 100, 10);
    CHECK(e->modify(1, 1, 101, 20));
    CHECK(same(events(*e), {"trade 1/2 10@100", "modify-rejected 1 unknown or closed order"}));
    CHECK(book(*e).empty());
    return true;
}

bool modify_to_filled_quantity_or_less_cancels() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    add(*e, 2, Side::ASK, 100, 4);
    add(*e, 3, Side::BID, 99, 10);
    e->modify(1, 1, 100, 4);  // exactly the filled quantity
    e->modify(3, 1, 99, 0);
    CHECK(same(events(*e), {"trade 1/2 4@100", "cancelled 1 px 100 filled 4 leaves 6",
                            "cancelled 3 px 99 filled 0 leaves 10"}));
    CHECK(book(*e).empty());
    return true;
}

bool decrease_keeps_priority() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    add(*e, 2, Side::BID, 100, 10);
    e->modify(1, 1, 100, 3);
    add(*e, 3, Side::ASK, 100, 5);
    CHECK(same(events(*e), {"replaced 1 px 100 filled 0 leaves 3", "trade 1/3 3@100", "trade 2/3 2@100"}));
    CHECK(book(*e) == "2:8/2@100 ");
    CHECK(e->snapshot_all().at(0).bids.levels.at(0).total_qty == 8);
    return true;
}

bool unchanged_modify_keeps_priority() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    add(*e, 2, Side::BID, 100, 10);
    e->modify(1, 1, 100, 10);
    events(*e);
    CHECK(book(*e) == "1:10/0@100 2:10/0@100 ");
    return true;
}

bool increase_loses_priority() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    add(*e, 2, Side::BID, 100, 10);
    e->modify(1, 1, 100, 11);
    CHECK(same(events(*e), {"replaced 1 px 100 filled 0 leaves 11"}));
    CHECK(book(*e) == "2:10/0@100 1:11/0@100 ");
    return true;
}

bool price_change_loses_priority_and_keeps_filled() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    add(*e, 2, Side::ASK, 100, 4);
    add(*e, 3, Side::BID, 101, 1);
    e->modify(1, 1, 101, 9);
    CHECK(same(events(*e), {"trade 1/2 4@100", "replaced 1 px 101 filled 4 leaves 5"}));
    CHECK(book(*e) == "3:1/0@101 1:5/4@101 ");
    return true;
}

bool crossing_modify_reports_before_it_trades() {
    auto e = engine();
    add(*e, 1, Side::ASK, 105, 4);
    add(*e, 2, Side::BID, 100, 10);
    e->modify(2, 1, 110, 10);
    CHECK(same(events(*e), {"replaced 2 px 110 filled 0 leaves 10", "trade 2/1 4@105"}));
    CHECK(book(*e) == "2:6/4@110 ");
    return true;
}

bool requests_queued_before_the_order_are_rejected() {
    auto e = engine();
    e->cancel(7, 1);
    add(*e, 7, Side::BID, 100, 10);
    CHECK(same(events(*e), {"cancel-rejected 7 unknown or closed order"}));
    CHECK(book(*e) == "7:10/0@100 ");
    return true;
}

bool back_to_back_requests_apply_in_order() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    e->modify(1, 1, 101, 7);
    e->cancel(1, 1);
    CHECK(same(events(*e), {"replaced 1 px 101 filled 0 leaves 7", "cancelled 1 px 101 filled 0 leaves 7"}));
    return true;
}

bool bad_price_modify_leaves_the_order_alone() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    RejectReason why{};
    CHECK(!e->modify(1, 1, 5000, 3, 0, &why));
    CHECK(why == RejectReason::PriceOutOfRange);
    CHECK(events(*e).empty());
    CHECK(book(*e) == "1:10/0@100 ");
    return true;
}

bool only_the_owner_may_cancel_or_modify() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10, /*owner=*/5);
    add(*e, 2, Side::BID, 99, 10);  // unowned
    e->cancel(1, 1, 6);
    e->modify(1, 1, 100, 1, 0);
    e->cancel(2, 1, 6);
    e->cancel(1, 1, 5);
    CHECK(same(events(*e), {"cancel-rejected 1 not the owner", "modify-rejected 1 not the owner",
                            "cancelled 2 px 99 filled 0 leaves 10", "cancelled 1 px 100 filled 0 leaves 10"}));
    return true;
}

bool wrong_symbol_is_unknown_and_creates_no_book() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    e->cancel(1, 2);
    CHECK(same(events(*e), {"cancel-rejected 1 unknown or closed order"}));
    CHECK(e->snapshot_all().size() == 1);
    return true;
}

bool id_is_reusable_after_cancel() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    e->cancel(1, 1);
    add(*e, 1, Side::ASK, 102, 3);
    events(*e);
    CHECK(e->rejected_orders() == 0);
    CHECK(book(*e) == "1:3/0@102 ");
    return true;
}

bool pop_trade_keeps_reports() {
    auto e = engine();
    add(*e, 1, Side::BID, 100, 10);
    e->modify(1, 1, 100, 8);
    add(*e, 2, Side::ASK, 100, 1);
    e->stop();
    Trade t{};
    CHECK(e->pop_trade(t) && t.qty == 1);
    CHECK(!e->pop_trade(t));
    Report r{};
    CHECK(e->pop_report(r) && r.kind == ReportKind::Replaced);
    CHECK(!e->pop_report(r));
    return true;
}

// Fills the single worker's pool with 100,000 one-lot bids at 100.
void fill_pool(MatchingEngine& e, std::uint64_t first = 1) {
    for (std::uint64_t id = first; id < first + 100'000; ++id) add(e, id, Side::BID, 100, 1);
}

bool full_pool_still_trades() {
    auto e = engine();
    fill_pool(*e);
    add(*e, 500'000, Side::ASK, 100, 1);
    CHECK(same(events(*e), {"trade 1/500000 1@100"}));
    CHECK(e->rejected_orders() == 0);
    return true;
}

bool full_pool_rests_the_remainder_of_a_trade_in_the_freed_slot() {
    auto e = engine();
    fill_pool(*e);
    add(*e, 500'000, Side::ASK, 100, 100'005);  // takes every bid, rests 5
    const Lines out = events(*e);
    CHECK(out.size() == 100'000);
    CHECK(e->rejected_orders() == 0);
    CHECK(book(*e) == "500000:5/100000@100 ");
    return true;
}

bool full_pool_rejects_only_what_would_rest() {
    auto e = engine();
    fill_pool(*e);
    add(*e, 500'000, Side::ASK, 200, 1);
    CHECK(events(*e).empty());
    CHECK(e->reject_count(RejectReason::OrderPoolFull) == 1);
    return true;
}

bool full_pool_slot_is_reusable_after_cancel_and_modify_needs_none() {
    auto e = engine();
    fill_pool(*e);
    e->modify(5, 1, 99, 2);  // loses priority, keeps its slot
    add(*e, 500'000, Side::BID, 50, 1);  // still full
    e->cancel(7, 1);
    add(*e, 500'001, Side::BID, 50, 1);  // fits
    const Lines out = events(*e);
    CHECK(same(out, {"replaced 5 px 99 filled 0 leaves 2", "cancelled 7 px 100 filled 0 leaves 1"}));
    CHECK(e->reject_count(RejectReason::OrderPoolFull) == 1);
    CHECK(book(*e).find("500001:1/0@50") != std::string::npos);
    return true;
}

bool no_slot_is_lost_after_cancelling_everything() {
    auto e = engine();
    fill_pool(*e);
    for (std::uint64_t id = 1; id <= 100'000; ++id) e->cancel(id, 1);
    fill_pool(*e, 200'000);
    e->stop();
    CHECK(e->rejected_orders() == 0);
    return true;
}

bool codec_round_trips_and_refuses_junk() {
    Order o(0x1122334455667788ULL, -5, 77, Side::ASK, 9, 123, 4, 6);
    o.command = CommandType::Modify;
    o.source = 3;
    o.quiet = true;
    const auto bytes = command_codec::encode(o);
    CHECK(!bytes.empty());
    Order d;
    CHECK(command_codec::decode(bytes.data(), bytes.size(), d));
    CHECK(d.order_id == o.order_id && d.price == o.price && d.qty == o.qty && d.side == o.side);
    CHECK(d.symbol_id == 9 && d.timestamp_ns == 123 && d.session_id == 4 && d.account_id == 6);
    CHECK(d.command == CommandType::Modify && d.source == 3 && d.quiet);
    Order untouched;
    CHECK(!command_codec::decode(bytes.data(), bytes.size() - 1, untouched));
    for (const std::size_t at : {0u, 2u, 3u}) {  // magic, version, command type
        auto bad = bytes;
        bad[at] = 0x7f;
        CHECK(!command_codec::decode(bad.data(), bad.size(), untouched));
    }
    CHECK(untouched.order_id == 0);
    return true;
}

std::vector<Order> a_session() {
    std::vector<Order> ops;
    auto op = [&](CommandType type, std::uint64_t id, std::int64_t px, std::uint32_t qty, Side side) {
        Order o(id, px, qty, side, 1);
        o.command = type;
        o.source = 1;
        ops.push_back(o);
    };
    op(CommandType::New, 1, 100, 10, Side::BID);
    op(CommandType::New, 2, 101, 10, Side::ASK);
    op(CommandType::New, 3, 99, 5, Side::BID);
    op(CommandType::Modify, 1, 101, 10, Side::BID);  // crosses
    op(CommandType::Cancel, 3, 99, 0, Side::BID);
    op(CommandType::New, 4, 98, 5, Side::BID);
    op(CommandType::Modify, 4, 98, 2, Side::BID);
    return ops;
}

bool replayed_journal_gives_the_same_book() {
    const std::string path = "/tmp/alphacore_cancel_" + std::to_string(::getpid());
    std::remove(path.c_str());
    LeaderLease lease(0, kUnsafeForRestarts);
    lease.promote();
    auto primary = engine();
    {
        ReplicationLog log(path, lease);
        for (const Order& o : a_session()) {
            CHECK(log.append_command(o));
            CHECK(primary->route(o));
        }
    }
    auto backup = engine();
    const JournalContents journal = ReplicationLog::read_journal(path);
    CHECK(journal.complete && journal.records.size() == a_session().size());
    for (const auto& record : journal.records) {
        Order o;
        CHECK(command_codec::decode(record.data(), record.size(), o));
        CHECK(backup->replay(o));
    }
    CHECK(same(events(*backup), events(*primary)));
    CHECK(!book(*primary).empty() && book(*backup) == book(*primary));
    CHECK(backup->new_source() > 1);  // a promoted backup does not reissue an owner tag
    std::remove(path.c_str());
    return true;
}

// Ids from new_order_id() are the engine's: a caller cannot put an order under one, so cannot collide with it.
bool issued_ids_are_refused_from_callers() {
    auto e = engine();
    const std::uint64_t id = e->new_order_id();
    CHECK(id >= MatchingEngine::kIssuedIdBase);
    for (const std::uint64_t taken : {id, id + 1, MatchingEngine::kIssuedIdBase, ~std::uint64_t{0}}) {
        RejectReason why{};
        Order o(taken, 100, 5, Side::BID, 1);
        CHECK(!e->route(o, &why) && why == RejectReason::ReservedOrderId);
    }
    CHECK(add(*e, MatchingEngine::kIssuedIdBase - 1, Side::BID, 100, 5));  // the last id a caller may choose
    events(*e);                                                          // drains the queue
    CHECK(book(*e) == std::to_string(MatchingEngine::kIssuedIdBase - 1) + ":5/0@100 ");
    return true;
}

// A journaled command may carry an issued id; the backup takes it and does not issue it again.
bool replay_takes_issued_ids() {
    auto primary = engine();
    auto backup = engine();
    primary->new_order_id();
    Order o(primary->new_order_id(), 100, 5, Side::BID, 1);
    CHECK(backup->replay(o));
    CHECK(backup->new_order_id() > o.order_id);
    Order far = o;  // only a New moves the counter: a cancel may name anything
    far.command = CommandType::Cancel;
    far.order_id = ~std::uint64_t{0} - 1;
    CHECK(backup->replay(far));
    CHECK(backup->new_order_id() < far.order_id && backup->new_order_id() >= MatchingEngine::kIssuedIdBase);
    return true;
}

int listen_on_any_port(std::uint16_t& port) {
    const int server = ::socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    socklen_t len = sizeof(addr);
    ::bind(server, reinterpret_cast<sockaddr*>(&addr), len);
    ::listen(server, 1);
    ::getsockname(server, reinterpret_cast<sockaddr*>(&addr), &len);
    port = ntohs(addr.sin_port);
    return server;
}

// A version 1 node drops the connection at the first frame that is not version 1.
bool command_frames_are_version_2() {
    std::uint16_t port = 0;
    const int server = listen_on_any_port(port);
    const std::string path = "/tmp/alphacore_cancel_v2_" + std::to_string(::getpid());
    std::remove(path.c_str());
    LeaderLease lease(0, kUnsafeForRestarts);
    lease.promote();
    ReplicationLog log(path, lease);
    CHECK(log.connect_to_backup("127.0.0.1", port));
    const int conn = ::accept(server, nullptr, nullptr);
    CHECK(log.append_command(a_session().front()));  // a plain add
    std::uint8_t header[14];
    CHECK(::recv(conn, header, sizeof(header), MSG_WAITALL) == sizeof(header));
    CHECK(header[4] == 0 && header[5] == 2);
    std::remove(path.c_str());
    return true;
}

bool live_replication_gives_the_same_book() {
    const std::string path = "/tmp/alphacore_cancel_live_" + std::to_string(::getpid());
    std::remove(path.c_str());
    LeaderLease primary_lease(0, kUnsafeForRestarts), backup_lease(1, kUnsafeForRestarts);
    primary_lease.promote();
    auto primary = engine();
    auto backup = engine();
    std::atomic<std::size_t> applied{0};
    BackupReceiver receiver(backup_lease);
    receiver.set_apply_handler([&](const std::vector<std::uint8_t>& entry) {
        Order o;
        if (command_codec::decode(entry.data(), entry.size(), o) && backup->replay(o)) ++applied;
    });
    const std::uint16_t port = 19555;
    receiver.listen(port);
    while (!receiver.is_listening()) std::this_thread::sleep_for(std::chrono::milliseconds(10));
    ReplicationLog log(path, primary_lease);
    CHECK(log.connect_to_backup("127.0.0.1", port));
    for (const Order& o : a_session()) {
        CHECK(log.append_command(o));
        CHECK(primary->route(o));
    }
    for (int i = 0; i < 500 && applied < a_session().size(); ++i)
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    CHECK(applied == a_session().size());
    receiver.stop();
    CHECK(same(events(*backup), events(*primary)));
    CHECK(book(*backup) == book(*primary));
    std::remove(path.c_str());
    return true;
}

struct Itch {
    std::string bytes;
    Itch& be(std::uint64_t v, int n) {
        for (int i = n - 1; i >= 0; --i) bytes += static_cast<char>((v >> (8 * i)) & 0xff);
        return *this;
    }
    Itch& add(std::uint64_t id, char side, std::int64_t px, std::uint32_t qty) {
        bytes += 'A';
        be(id, 8).be(0, 8).be(1, 4);
        bytes += side;
        return be(static_cast<std::uint64_t>(px), 8).be(qty, 4);
    }
    Itch& modify(std::uint64_t id, std::uint32_t qty, std::int64_t px) {
        bytes += 'M';
        return be(id, 8).be(0, 8).be(qty, 4).be(static_cast<std::uint64_t>(px), 8);
    }
    Itch& del(std::uint64_t id) {
        bytes += 'D';
        return be(id, 8).be(0, 8);
    }
    Itch& trade(std::uint64_t buy, std::uint64_t sell, std::uint32_t qty) {
        bytes += 'T';
        return be(buy, 8).be(sell, 8).be(0, 8).be(100, 8).be(qty, 4);
    }
    bool replay(MatchingEngine& e) const {
        const std::string path = "/tmp/alphacore_cancel_itch_" + std::to_string(::getpid());
        std::ofstream(path, std::ios::binary) << bytes;
        itch::ItchReplayer replayer(e);
        const bool ok = replayer.replay_file(path);
        std::remove(path.c_str());
        return ok;
    }
};

bool itch_replace_delete_and_executed_change_the_book() {
    auto e = engine();
    Itch feed;
    feed.add(1, 'B', 100, 10).add(2, 'B', 99, 10).add(3, 'S', 105, 10);
    feed.modify(1, 7, 101);      // new price, 7 open
    feed.del(2);
    feed.trade(999, 3, 4);       // the buyer is not in the feed: 4 of order 3 executed
    feed.modify(3, 0, 105);      // no quantity left: removed
    feed.add(4, 'S', 110, 10).trade(999, 4, 3);
    CHECK(feed.replay(*e));
    CHECK(events(*e).empty());  // a feed replay makes no reports
    CHECK(book(*e) == "1:7/0@101 4:7/3@110 ");
    return true;
}

// The engine matches the feed's crossing adds itself, so their executed message must not fill them again.
bool itch_executed_between_two_added_orders_is_not_applied_twice() {
    auto e = engine();
    Itch feed;
    feed.add(1, 'B', 100, 10).add(2, 'S', 100, 4).trade(1, 2, 4);
    CHECK(feed.replay(*e));
    CHECK(same(events(*e), {"trade 1/2 4@100"}));
    CHECK(book(*e) == "1:6/4@100 ");
    return true;
}

// A worker that has to wait for the consumer releases the books; the order being modified must still be there.
bool order_stays_visible_while_its_modify_waits_to_publish() {
    auto e = engine();
    add(*e, 1, Side::BID, 500, 5);
    for (std::uint64_t i = 0; i < (1u << 20); ++i) {  // fill the event queue
        add(*e, 10 + 2 * i, Side::ASK, 900, 1, 0, 2);
        add(*e, 11 + 2 * i, Side::BID, 900, 1, 0, 2);
    }
    CHECK(e->modify(1, 1, 600, 5));
    std::this_thread::sleep_for(std::chrono::seconds(2));
    CHECK(book(*e) == "1:5/0@500 ");
    Event event;
    while (e->pop_event(event)) {
    }
    events(*e);
    CHECK(book(*e) == "1:5/0@600 ");
    return true;
}

// The feed reuses a live id on another symbol; the engine (one worker) refuses it. The first order is
// still the replayer's to delete.
bool itch_duplicate_add_does_not_hide_the_first_order() {
    auto e = engine();
    Itch feed;
    feed.add(1, 'B', 100, 10);
    feed.bytes += 'A';
    feed.be(1, 8).be(0, 8).be(2, 4);
    feed.bytes += 'B';
    feed.be(100, 8).be(10, 4);
    feed.del(1);
    CHECK(feed.replay(*e));
    events(*e);
    CHECK(book(*e).empty());
    return true;
}

// At the book cap a new symbol takes over an empty book, including one emptied by a cancel.
bool a_book_emptied_by_cancel_is_reusable() {
    auto e = std::make_unique<MatchingEngine>(1, 1, 1000, 1, 0, 1);
    e->start();
    add(*e, 1, Side::BID, 100, 10);
    e->cancel(1, 1);
    add(*e, 2, Side::BID, 100, 10, 0, 2);
    events(*e);
    CHECK(e->rejected_orders() == 0);
    CHECK(book(*e) == "2:10/0@100 ");
    return true;
}

// M carries the new open quantity: what was executed before does not come off it again.
bool itch_modify_after_an_execution_sets_the_open_quantity() {
    auto e = engine();
    Itch feed;
    feed.add(1, 'B', 100, 10).trade(1, 999, 4).modify(1, 7, 100);
    CHECK(feed.replay(*e));
    events(*e);
    CHECK(book(*e) == "1:7/4@100 ");
    return true;
}

// Ids of filled and deleted orders are not held for ever; live ones and recent closes are.
bool itch_ids_of_closed_orders_are_dropped() {
    auto e = engine();
    Itch feed;
    feed.add(1, 'B', 50, 10);  // stays live throughout
    for (std::uint64_t i = 0; i < 100'000; ++i) {
        feed.add(10 + 3 * i, 'B', 100, 1).add(11 + 3 * i, 'S', 100, 1);  // both filled
        feed.add(12 + 3 * i, 'B', 40, 1).del(12 + 3 * i);                // deleted
    }
    const std::string path = "/tmp/alphacore_cancel_itch_bound_" + std::to_string(::getpid());
    std::ofstream(path, std::ios::binary) << feed.bytes;
    itch::ItchReplayer replayer(*e);
    CHECK(replayer.replay_file(path));
    e->stop();
    std::ofstream(path, std::ios::binary | std::ios::trunc);  // empty: only collects what has closed since
    replayer.replay_file(path);
    std::remove(path.c_str());
    CHECK(replayer.tracked() <= 1 + 65'536);
    e->start();
    Itch after;
    after.del(1);
    std::ofstream(path, std::ios::binary) << after.bytes;
    CHECK(replayer.replay_file(path));  // the live order was not forgotten
    std::remove(path.c_str());
    e->stop();
    CHECK(book(*e).empty());
    return true;
}

// A deleted id counts as not added, also when its fill had already been collected.
bool itch_delete_of_a_filled_order_forgets_it() {
    auto e = engine();
    const std::string path = "/tmp/alphacore_cancel_itch_filled_del_" + std::to_string(::getpid());
    itch::ItchReplayer replayer(*e);
    const auto replay = [&](const std::string& bytes) {
        std::ofstream(path, std::ios::binary | std::ios::trunc) << bytes;
        replayer.replay_file(path);
        std::remove(path.c_str());
    };
    Itch cross;
    cross.add(1, 'B', 100, 10).add(2, 'S', 100, 10);
    replay(cross.bytes);
    e->stop();
    replay("");  // collects the two closes
    e->start();
    Itch then;
    then.del(1).add(3, 'S', 105, 10).trade(1, 3, 4);  // one side is added: 4 of order 3 executed
    replay(then.bytes);
    e->stop();
    CHECK(book(*e) == "3:6/4@105 ");
    return true;
}

// The T for a match the engine made itself can arrive after that fill has been collected.
bool itch_executed_after_its_fill_was_collected() {
    auto e = engine();
    const std::string path = "/tmp/alphacore_cancel_itch_late_t_" + std::to_string(::getpid());
    itch::ItchReplayer replayer(*e);
    const auto replay = [&](const std::string& bytes) {
        std::ofstream(path, std::ios::binary | std::ios::trunc) << bytes;
        replayer.replay_file(path);
        std::remove(path.c_str());
    };
    Itch cross;
    cross.add(1, 'B', 100, 10).add(2, 'S', 100, 4);
    replay(cross.bytes);
    e->stop();
    replay("");  // collects the sell's close
    e->start();
    Itch then;
    then.trade(1, 2, 4);
    replay(then.bytes);
    e->stop();
    CHECK(book(*e) == "1:6/4@100 ");
    return true;
}

// An id closed and then used again is still the replayer's to act on.
bool itch_reused_id_can_still_be_deleted() {
    auto e = engine();
    Itch feed;
    for (int i = 0; i < 1000; ++i) feed.add(1, 'B', 100, 10).del(1);
    feed.add(1, 'B', 101, 10).modify(1, 6, 101);
    CHECK(feed.replay(*e));
    events(*e);
    CHECK(book(*e) == "1:6/0@101 ");
    return true;
}

std::size_t drain_reports(MatchingEngine& e) {
    std::size_t reports = 0;
    Event event;
    while (e.pop_event(event)) reports += std::holds_alternative<Report>(event);
    return reports;
}

// An engine that is not running cannot clear its queue: the request is refused, and every accepted one is answered.
bool cancel_is_refused_when_the_queue_cannot_clear() {
    auto e = std::make_unique<MatchingEngine>(1, 1, 1000, 1);
    std::size_t accepted = 0;
    RejectReason why{};
    while (e->cancel(1, 1, 0, &why)) ++accepted;
    CHECK(why == RejectReason::QueueFull && accepted > 0);
    CHECK(!e->modify(1, 1, 100, 5, 0, &why) && why == RejectReason::QueueFull);
    e->start();
    e->stop();
    CHECK(drain_reports(*e) == accepted);
    return true;
}

bool cancel_is_refused_while_the_engine_stops() {
    auto e = engine();
    std::atomic<std::size_t> accepted{0};
    RejectReason why{};
    std::thread sender([&] {
        while (e->cancel(1, 1, 0, &why)) ++accepted;
    });
    while (accepted < 1000) std::this_thread::yield();
    e->stop();
    sender.join();
    CHECK(why == RejectReason::EngineStopping || why == RejectReason::QueueFull);
    std::size_t reports = drain_reports(*e);
    e->start();  // anything queued after the worker left is answered now
    e->stop();
    reports += drain_reports(*e);
    CHECK(reports == accepted);
    return true;
}

struct Case {
    const char* name;
    bool (*run)();
};

#define C(name) {#name, name}
const std::vector<Case> kCases = {
    C(cancel_resting),
    C(cancel_after_full_fill_is_rejected),
    C(cancel_after_partial_fill_reports_filled),
    C(cancel_twice_is_rejected),
    C(modify_after_full_fill_is_rejected),
    C(modify_to_filled_quantity_or_less_cancels),
    C(decrease_keeps_priority),
    C(unchanged_modify_keeps_priority),
    C(increase_loses_priority),
    C(price_change_loses_priority_and_keeps_filled),
    C(crossing_modify_reports_before_it_trades),
    C(requests_queued_before_the_order_are_rejected),
    C(back_to_back_requests_apply_in_order),
    C(bad_price_modify_leaves_the_order_alone),
    C(only_the_owner_may_cancel_or_modify),
    C(wrong_symbol_is_unknown_and_creates_no_book),
    C(id_is_reusable_after_cancel),
    C(pop_trade_keeps_reports),
    C(full_pool_still_trades),
    C(full_pool_rests_the_remainder_of_a_trade_in_the_freed_slot),
    C(full_pool_rejects_only_what_would_rest),
    C(full_pool_slot_is_reusable_after_cancel_and_modify_needs_none),
    C(no_slot_is_lost_after_cancelling_everything),
    C(codec_round_trips_and_refuses_junk),
    C(replayed_journal_gives_the_same_book),
    C(command_frames_are_version_2),
    C(issued_ids_are_refused_from_callers),
    C(replay_takes_issued_ids),
    C(live_replication_gives_the_same_book),
    C(itch_replace_delete_and_executed_change_the_book),
    C(itch_executed_between_two_added_orders_is_not_applied_twice),
    C(order_stays_visible_while_its_modify_waits_to_publish),
    C(itch_duplicate_add_does_not_hide_the_first_order),
    C(a_book_emptied_by_cancel_is_reusable),
    C(itch_modify_after_an_execution_sets_the_open_quantity),
    C(itch_ids_of_closed_orders_are_dropped),
    C(itch_reused_id_can_still_be_deleted),
    C(itch_delete_of_a_filled_order_forgets_it),
    C(itch_executed_after_its_fill_was_collected),
    C(cancel_is_refused_when_the_queue_cannot_clear),
    C(cancel_is_refused_while_the_engine_stops),
};

}  // namespace

int main(int argc, char** argv) {
    const std::string filter = argc > 1 ? argv[1] : "";
    int failed = 0;
    for (const auto& c : kCases) {
        if (std::string(c.name).rfind(filter, 0) != 0) continue;
        std::fflush(stdout);
        const pid_t child = ::fork();
        if (child == 0) {
            ::alarm(300);
            const bool ok = c.run();
            std::fflush(stdout);
            ::_exit(ok ? 0 : 1);
        }
        int status = 0;
        ::waitpid(child, &status, 0);
        const bool ok = WIFEXITED(status) && WEXITSTATUS(status) == 0;
        if (WIFSIGNALED(status)) std::printf("  killed by signal %d\n", WTERMSIG(status));
        std::printf("%s: %s\n", c.name, ok ? "PASS" : "FAIL");
        failed += ok ? 0 : 1;
    }
    std::printf("%d failed\n", failed);
    return failed ? 1 : 0;
}
