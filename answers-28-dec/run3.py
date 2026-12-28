"""run3.py SLOT OUT: each mutant of m3.jsonl on every test that sees a difference, fastest first, stop at the first failure"""
import json, os, subprocess, sys, time, signal
from pathlib import Path
import xml.etree.ElementTree as ET
k, out = int(sys.argv[1]), sys.argv[2]; S = Path(__file__).resolve().parent; T = S / f"t_w{k}"
ms = [json.loads(l) for l in open(S / "m3.jsonl")]
done = {json.loads(l)["id"] for f in S.glob("r3.*.out") for l in open(f)}
sees = {}
for f in (S / "cov3out").glob("x.*"):
    for t, ids in json.loads(f.read_text()).items():
        for i in ids: sees.setdefault(i, set()).add(t)
dur = {t.get("classname").replace(".", "/") + ".py::" + t.get("name"): float(t.get("time")) for t in ET.parse(S / "cov3.xml").iter("testcase")}
APART = [t for t in dur if t.split("::")[1].startswith(("test_the_record_does_not_depend_on_the_hash_seed", "test_two_processes", "test_only_one"))]
import pytest, numpy, pandas, pytest_asyncio, asyncio  # noqa
def run(order):
    r, w = os.pipe(); pid = os.fork()
    if pid: os.close(w); got = os.fdopen(r).read(); os.waitpid(pid, 0); return got
    os.close(r); os.chdir(T / "backend"); sys.path.insert(0, str(T / "backend")); sys.dont_write_bytecode = True
    signal.signal(signal.SIGALRM, signal.SIG_DFL); signal.alarm(1500); import resource; resource.setrlimit(resource.RLIMIT_AS, (6 << 30, 6 << 30))
    d = os.open("/dev/null", os.O_WRONLY); os.dup2(d, 1); os.dup2(d, 2); f = []; n = [0]
    at = {t: i for i, t in enumerate(order)}
    class P:
        def pytest_collection_modifyitems(s, items): items[:] = sorted((i for i in items if i.nodeid in at), key=lambda i: at[i.nodeid])
        def pytest_runtest_logreport(s, report):
            n[0] += report.when == "call"
            if report.failed: f.append(report.nodeid)
        def pytest_collectreport(s, report):
            if report.failed: f.append("COLLECT " + str(report.longrepr)[-200:])
    rc = pytest.main(["-q", "-x", "-p", "no:cacheprovider", "-p", "no:xdist", f"--basetemp={S}/tmp3_{k}", *sorted({t.split("::")[0] for t in order})], plugins=[P()])
    os.write(w, json.dumps([f[0] if f else "SURVIVES" if rc == 0 else f"rc {rc}", n[0]]).encode()); os._exit(0)
own = lambda t: "test_fuzz" not in t and "test_vs_ref" not in t
todo = [m for m in ms if m["id"] not in done]
with open(out, "a", buffering=1) as o:
    for j, m in enumerate(todo):
        if j % 4 != k or m["id"] in done: continue
        t0 = sees.get(m["id"], set()); order = sorted((set(dur) if "" in t0 else t0) | (set(APART) if t0 else set()), key=lambda t: (not own(t), dur[t]))
        if not t0: o.write(json.dumps({"id": m["id"], "by": "NO TEST SEES IT"}) + "\n"); continue
        p = T / m["file"]; src = p.read_bytes(); t = time.time(); assert src[m["a"]:m["b"]].decode() == m["old"]
        p.write_bytes(src[:m["a"]] + m["new"].encode() + src[m["b"]:])
        try: got = run(order) or '["killed (time)", 0]'
        finally: p.write_bytes(src)
        by, n = json.loads(got); o.write(json.dumps({"id": m["id"], "by": by, "ran": n, "of": len(order), "secs": round(time.time() - t)}) + "\n")
