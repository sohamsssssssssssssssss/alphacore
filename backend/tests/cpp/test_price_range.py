"""The price range is configurable from Python, and the default takes ordinary ITCH equity prices."""
import struct

import pytest

alphacore_cpp = pytest.importorskip("alphacore_cpp")


def replay_one_bid(tmp_path, engine, price):
    path = tmp_path / f"{price}.itch"
    path.write_bytes(b"A" + struct.pack(">QQIcQI", 1, 1, 1, b"B", price, 1))
    replayer = alphacore_cpp.ItchReplayer(str(path), engine)
    assert replayer.replay() == 1
    return replayer.rejected


def test_default_range_takes_a_150_dollar_itch_price(tmp_path):
    eng = alphacore_cpp.MatchingEngine(1)
    eng.start()
    assert replay_one_bid(tmp_path, eng, 1_500_000) == 0
    eng.stop()


def test_each_replay_uses_the_range_of_its_engine(tmp_path):
    narrow = alphacore_cpp.MatchingEngine(1, max_price=1_000_001)
    wide = alphacore_cpp.MatchingEngine(1, min_price=100, max_price=10_000_000_100, tick_size=100)
    for eng in (narrow, wide):
        eng.start()
    assert replay_one_bid(tmp_path, narrow, 5_000_000_000) == 1
    assert replay_one_bid(tmp_path, wide, 5_000_000_000) == 0  # $500,000 in one-cent ticks
    for eng in (narrow, wide):
        eng.stop()


def test_bad_range_raises():
    with pytest.raises(ValueError):
        alphacore_cpp.MatchingEngine(1, min_price=1, max_price=1000, tick_size=2)
