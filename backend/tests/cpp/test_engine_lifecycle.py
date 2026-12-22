"""stop() releases the GIL, so another thread can call start() while it is still joining the workers."""
import subprocess
import sys

import pytest

pytest.importorskip("alphacore_cpp")

SCRIPT = """
import threading, time
import alphacore_cpp

for _ in range(10):
    eng = alphacore_cpp.MatchingEngine(1)
    o = alphacore_cpp.Order()
    o.qty, o.side = 1, "B"
    for i in range(1, 65001):  # queued before start, so stop() has work to drain
        o.order_id, o.price, o.symbol_id = i, 100 + i % 20000, i % 50
        eng.submit(o)
    eng.start()
    stopper = threading.Thread(target=eng.stop)
    stopper.start()
    time.sleep(0.002)
    eng.start()
    stopper.join()
    eng.stop()
print("done")
"""


def test_start_during_stop_does_not_kill_the_process():
    done = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, timeout=120)
    assert done.stdout.strip() == "done", f"rc={done.returncode} {done.stderr}"
