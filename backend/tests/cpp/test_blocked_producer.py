"""submit() must not hold the GIL while it waits, or a Python consumer thread can never drain the trades."""
import subprocess
import sys

import pytest

pytest.importorskip("alphacore_cpp")

SCRIPT = """
import sys
import threading
import time
import alphacore_cpp

PAIRS = (1 << 20) + 100_000  # more than the trade queue and the input queue hold together
eng = alphacore_cpp.MatchingEngine(1)
eng.start()

def drain():
    time.sleep(0.5)  # meanwhile the queues fill up and submit() has to wait for this thread
    seen = 0
    while seen < PAIRS:
        t = eng.pop_trade()
        seen += t is not None
        if t is None or seen % 1000 == 0:
            time.sleep(0)  # let the producer have the GIL

consumer = threading.Thread(target=drain, daemon=True)
consumer.start()
time.sleep(0.01)
sys.setswitchinterval(1000)  # the GIL changes hands only when somebody gives it up
o = alphacore_cpp.Order()
o.symbol_id, o.price, o.qty = 1, 100, 1
for i in range(2 * PAIRS):
    o.order_id, o.side = i + 1, "S" if i % 2 == 0 else "B"
    result = eng.submit(o)
    assert result is None, result
sys.setswitchinterval(0.005)
consumer.join()
eng.stop()
print("done")
"""


def test_a_consumer_thread_can_drain_while_submit_waits():
    done = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "done", done.stderr
