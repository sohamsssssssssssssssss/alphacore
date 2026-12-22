#include <cstdint>
#include <string>

#include <pybind11/pybind11.h>

#include "engine.hpp"
#include "flat_price_map.hpp"
#include "itch_parser.hpp"

namespace py = pybind11;

namespace {

char side_to_char(Side s) {
    return (s == Side::ASK) ? 'S' : 'B';
}

Side char_to_side(char c) {
    return (c == 'S') ? Side::ASK : Side::BID;
}

class PyItchReplayer {
public:
    PyItchReplayer(std::string filepath, MatchingEngine& engine)
        : filepath_(std::move(filepath)), replayer_(engine) {}

    int replay() {
        return static_cast<int>(replayer_.replay_file_count(filepath_));
    }

    std::size_t rejected() const { return replayer_.rejected(); }

private:
    std::string filepath_;
    itch::ItchReplayer replayer_;
};

}  // namespace

PYBIND11_MODULE(alphacore_cpp, m) {
    py::class_<Order>(m, "Order")
        .def(py::init<>())
        .def_readwrite("order_id", &Order::order_id)
        .def_readwrite("symbol_id", &Order::symbol_id)
        .def_readwrite("price", &Order::price)
        .def_readwrite("qty", &Order::qty)
        .def_readwrite("timestamp_ns", &Order::timestamp_ns)
        .def_property(
            "side",
            [](const Order& o) { return std::string(1, side_to_char(o.side)); },
            [](Order& o, const std::string& v) {
                if (v.empty()) {
                    throw std::runtime_error("side must be 'B' or 'S'");
                }
                o.side = char_to_side(v[0]);
            });

    py::class_<Trade>(m, "Trade")
        .def(py::init<>())
        .def_readwrite("buy_order_id", &Trade::buy_order_id)
        .def_readwrite("sell_order_id", &Trade::sell_order_id)
        .def_readwrite("price", &Trade::price)
        .def_readwrite("qty", &Trade::qty)
        .def_readwrite("timestamp_ns", &Trade::timestamp_ns);

    py::class_<Reject>(m, "Reject")
        .def_readonly("order_id", &Reject::order_id)
        .def_readonly("symbol_id", &Reject::symbol_id)
        .def_property_readonly("reason", [](const Reject& r) { return to_string(r.reason); });

    py::class_<Report>(m, "Report")
        .def_property_readonly("kind", [](const Report& r) {
            static constexpr const char* kKinds[] = {"cancelled", "replaced", "cancel rejected", "modify rejected"};
            return kKinds[static_cast<std::size_t>(r.kind)];
        })
        .def_readonly("order_id", &Report::order_id)
        .def_readonly("symbol_id", &Report::symbol_id)
        .def_readonly("price", &Report::price)
        .def_readonly("filled", &Report::filled)
        .def_readonly("leaves", &Report::leaves)
        .def_property_readonly("reason", [](const Report& r) -> py::object {
            const bool rejected = r.kind == ReportKind::CancelRejected || r.kind == ReportKind::ModifyRejected;
            return rejected ? py::object(py::str(to_string(r.reason))) : py::object(py::none());
        });

    py::class_<MatchingEngine>(m, "MatchingEngine")
        // Prices are integers; an ItchReplayer takes the range of the engine it is given.
        .def(py::init([](std::size_t num_threads, std::int64_t min_price, std::int64_t max_price,
                         std::int64_t tick_size, std::size_t max_books_per_worker) {
                 return std::make_unique<MatchingEngine>(num_threads, min_price, max_price, tick_size, 0,
                                                         max_books_per_worker);
             }),
             py::arg("num_threads"), py::arg("min_price") = 1, py::arg("max_price") = 100'000'001,
             py::arg("tick_size") = 1, py::arg("max_books_per_worker") = 16384)
        .def("start", &MatchingEngine::start)
        .def("stop", &MatchingEngine::stop, py::call_guard<py::gil_scoped_release>())
        .def("submit", [](MatchingEngine& eng, const Order& o) {
            if (o.qty == 0) {
                throw std::runtime_error("qty must be > 0");
            }
            if (o.price <= 0) {
                throw std::runtime_error("price must be > 0");
            }
            // None: queued. Otherwise the reason it was refused; worker-side rejects arrive via pop_reject().
            const Order order = o;  // another thread may change the Python object while we wait
            RejectReason why{};
            bool queued = false;
            {
                py::gil_scoped_release release;  // a Python consumer thread has to be able to drain the trades
                queued = eng.route(order, &why);
            }
            return queued ? py::object(py::none()) : py::object(py::str(to_string(why)));
        }, py::arg("order"))
        // cancel/modify return None when queued, else the reason; the answer arrives through pop_report(),
        // which holds what pop_trade() has passed over, so drain the trades first.
        .def("cancel", [](MatchingEngine& eng, std::uint64_t order_id, std::uint32_t symbol_id) {
            RejectReason why{};
            bool queued = false;
            {
                py::gil_scoped_release release;
                queued = eng.cancel(order_id, symbol_id, 0, &why);
            }
            return queued ? py::object(py::none()) : py::object(py::str(to_string(why)));
        }, py::arg("order_id"), py::arg("symbol_id"))
        .def("modify", [](MatchingEngine& eng, std::uint64_t order_id, std::uint32_t symbol_id, std::int64_t price,
                          std::uint32_t qty) {
            RejectReason why{};
            bool queued = false;
            {
                py::gil_scoped_release release;
                queued = eng.modify(order_id, symbol_id, price, qty, 0, &why);
            }
            return queued ? py::object(py::none()) : py::object(py::str(to_string(why)));
        }, py::arg("order_id"), py::arg("symbol_id"), py::arg("price"), py::arg("qty"))
        .def("pop_report", [](MatchingEngine& eng) -> py::object {
            Report r{};
            if (eng.pop_report(r)) {
                return py::cast(r);
            }
            return py::none();
        })
        .def_property_readonly("reports_dropped", &MatchingEngine::reports_dropped)
        .def_property_readonly("rejected_orders", &MatchingEngine::rejected_orders)
        .def_property_readonly("rejects_dropped", &MatchingEngine::rejects_dropped)
        .def("reject_counts", [](const MatchingEngine& eng) {
            py::dict counts;
            for (std::size_t i = 0; i < static_cast<std::size_t>(RejectReason::Count); ++i) {
                const auto reason = static_cast<RejectReason>(i);
                if (const auto n = eng.reject_count(reason)) {
                    counts[to_string(reason)] = n;
                }
            }
            return counts;
        })
        .def("pop_reject", [](MatchingEngine& eng) -> py::object {
            Reject r{};
            if (eng.pop_reject(r)) {
                return py::cast(r);
            }
            return py::none();
        })
        .def("pop_trade", [](MatchingEngine& eng) -> py::object {
            Trade t{};
            if (eng.pop_trade(t)) {
                return py::cast(t);
            }
            return py::none();
        });

    py::class_<PyItchReplayer>(m, "ItchReplayer")
        .def(py::init<std::string, MatchingEngine&>(), py::arg("filepath"), py::arg("engine"),
             py::keep_alive<1, 3>())  // the replayer holds a reference to the engine
        .def("replay", &PyItchReplayer::replay, py::call_guard<py::gil_scoped_release>())
        .def_property_readonly("rejected", &PyItchReplayer::rejected);

    py::class_<FlatPriceMap>(m, "FlatPriceMap")
        .def(py::init<std::int64_t, std::int64_t, std::int64_t>(),
             py::arg("min_price"),
             py::arg("max_price"),
             py::arg("tick_size"))
        .def("best_bid", &FlatPriceMap::best_bid_price)
        .def("best_ask", &FlatPriceMap::best_ask_price);
}
