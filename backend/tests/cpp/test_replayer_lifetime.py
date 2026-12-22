"""ItchReplayer holds a C++ reference to its engine, so it must keep the engine alive."""
from __future__ import annotations

import gc
import os
import subprocess
import sys
import weakref

import pytest

alphacore_cpp = pytest.importorskip("alphacore_cpp")


def test_replayer_keeps_engine_alive(tmp_path):
    engine = alphacore_cpp.MatchingEngine(1)
    ref = weakref.ref(engine)
    replayer = alphacore_cpp.ItchReplayer(str(tmp_path / "none.bin"), engine)

    del engine
    gc.collect()
    assert ref() is not None, "engine was destroyed while a replayer still references it"

    del replayer
    gc.collect()
    assert ref() is None


def test_replay_after_engine_goes_out_of_scope(tmp_path):
    # One valid Add, so replay() writes into the engine's order queue.
    path = tmp_path / "one.bin"
    path.write_bytes(b"A" + (1).to_bytes(8, "big") + bytes(8) + (1).to_bytes(4, "big")
                     + b"B" + (100).to_bytes(8, "big") + (1).to_bytes(4, "big"))
    code = (
        "import sys, gc, alphacore_cpp\n"
        "r = alphacore_cpp.ItchReplayer(sys.argv[1], alphacore_cpp.MatchingEngine(1))\n"
        "gc.collect()\n"
        "assert r.replay() == 1\n"
    )
    env = dict(os.environ, PYTHONPATH=os.path.dirname(alphacore_cpp.__file__), MallocScribble="1")
    proc = subprocess.run([sys.executable, "-c", code, str(path)], capture_output=True, text=True,
                          env=env, timeout=60)
    assert proc.returncode == 0, f"rc={proc.returncode} {proc.stderr}"
