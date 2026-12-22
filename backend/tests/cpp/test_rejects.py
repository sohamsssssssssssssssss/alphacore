"""An engine reject must be visible to the Python submitter."""
import struct

import pytest

alphacore_cpp = pytest.importorskip("alphacore_cpp")


def make_order(order_id, price, side="B", qty=1, symbol=1):
    o = alphacore_cpp.Order()
    o.order_id, o.price, o.side, o.qty, o.symbol_id = order_id, price, side, qty, symbol
    return o


def test_submit_reports_a_price_reject():
    eng = alphacore_cpp.MatchingEngine(1)
    eng.start()
    assert eng.submit(make_order(1, 100)) is None
    assert eng.submit(make_order(2, 10**12)) == "price out of range"
    eng.stop()
    assert eng.rejected_orders == 1
    assert eng.reject_counts() == {"price out of range": 1}


def test_worker_side_reject_is_queued_with_its_reason():
    eng = alphacore_cpp.MatchingEngine(1)
    eng.start()
    eng.submit(make_order(7, 100))
    eng.submit(make_order(7, 100))
    eng.stop()
    r = eng.pop_reject()
    assert (r.order_id, r.symbol_id, r.reason) == (7, 1, "duplicate order id")
    assert eng.pop_reject() is None
    assert eng.reject_counts() == {"duplicate order id": 1}


def test_replayer_counts_rejected_adds(tmp_path):
    def add(order_id, price):
        return b"A" + struct.pack(">QQIcQI", order_id, 1, 1, b"B", price, 1)

    path = tmp_path / "adds.itch"
    path.write_bytes(add(1, 100) + add(2, 10**12))
    eng = alphacore_cpp.MatchingEngine(1)
    eng.start()
    rep = alphacore_cpp.ItchReplayer(str(path), eng)
    assert rep.replay() == 2  # still the number of messages parsed
    assert rep.rejected == 1
    eng.stop()
