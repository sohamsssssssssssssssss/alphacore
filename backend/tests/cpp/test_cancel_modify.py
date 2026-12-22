"""cancel() and modify() through the bridge (engine/CANCEL_MODIFY_SPEC.md)."""

import pytest

cpp = pytest.importorskip("alphacore_cpp")


def order(order_id, side, price, qty, symbol=1):
    o = cpp.Order()
    o.order_id, o.side, o.price, o.qty, o.symbol_id = order_id, side, price, qty, symbol
    return o


def reports_after(engine, *orders_and_calls):
    engine.start()
    for step in orders_and_calls:
        assert step() is None
    engine.stop()
    trades = []
    while (t := engine.pop_trade()) is not None:
        trades.append((t.buy_order_id, t.sell_order_id, t.price, t.qty))
    reports = []
    while (r := engine.pop_report()) is not None:
        reports.append((r.kind, r.order_id, r.price, r.filled, r.leaves, r.reason))
    return trades, reports


def test_cancel_and_modify():
    e = cpp.MatchingEngine(1)
    trades, reports = reports_after(
        e,
        lambda: e.submit(order(1, "B", 100, 10)),
        lambda: e.submit(order(2, "S", 100, 4)),
        lambda: e.modify(1, 1, 101, 8),
        lambda: e.cancel(1, 1),
        lambda: e.cancel(1, 1),
    )
    assert trades == [(1, 2, 100, 4)]
    assert reports == [
        ("replaced", 1, 101, 4, 4, None),
        ("cancelled", 1, 101, 4, 4, None),
        ("cancel rejected", 1, 0, 0, 0, "unknown or closed order"),
    ]
    assert e.reject_counts() == {"unknown or closed order": 1}


def test_modify_refused_before_queueing():
    e = cpp.MatchingEngine(1, max_price=1000)
    e.start()
    assert e.modify(1, 1, 5000, 1) == "price out of range"
    e.stop()
    assert e.pop_report() is None
