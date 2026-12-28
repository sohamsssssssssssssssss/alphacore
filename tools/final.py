"""final.py SLOTS SLOT OUT IN...: mutants of the original list the original tests missed, moved to the fixed code, against the new tests only."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
from mapm import move
n, k, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
S = Path(__file__).resolve().parent; T = S / f"fin{k}"; R = "/home/user/alphacore"
head = subprocess.run(["git", "-C", R, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
subprocess.run(["git", "-C", str(T), "checkout", "-q", "-f", "--detach", head], check=True)
subprocess.run([sys.executable, str(S / "speed.py"), str(T / "backend/tests/pit/archive_helpers.py")], check=True)
ms = []
for f in sys.argv[4:]:
    new = f.startswith("newcode")
    for l in open(S / f):
        m = json.loads(l); m["key"] = ("N" if new else "") + str(m["id"]); ms.append(m if new else {**(move(m) or {**m, "gone": 1})})
done = {json.loads(l)["key"] for l in open(out)} if os.path.exists(out) else set()
import pytest, numpy, pandas, pytest_asyncio, asyncio  # noqa
hints = json.loads((S / "hints.json").read_text())
def run(files, only=None):
    r, w = os.pipe(); pid = os.fork()
    if pid: os.close(w); got = os.fdopen(r).read(); os.waitpid(pid, 0); return got
    os.close(r); os.chdir(T / "backend"); sys.path.insert(0, str(T / "backend")); sys.dont_write_bytecode = True
    d = os.open("/dev/null", os.O_WRONLY); os.dup2(d, 1); os.dup2(d, 2); f = []
    class P:
        def pytest_collection_modifyitems(s, items):
            order = {t: n for n, t in enumerate(only)}; items[:] = sorted((i for i in items if i.nodeid in order), key=lambda i: order[i.nodeid])
        def pytest_runtest_logreport(s, report):
            if report.failed: f.append(report.nodeid.split("::")[-1])
        def pytest_collectreport(s, report):
            if report.failed: f.append("COLLECT " + str(report.longrepr)[-200:])
    rc = pytest.main(["-q", "-x", "-p", "no:cacheprovider", f"--basetemp={S}/tmpfin{k}", *files], plugins=[P()])
    os.write(w, (f[0] if f else "SURVIVES" if rc == 0 else f"rc {rc}").encode()); os._exit(0)
SIM = ["tests/pit/test_mutation_gaps_12.py"]; FILES = ["tests/pit/test_missing_renames.py", "tests/pit/test_mutation_gaps_12_files.py"]
sees = {}  # mutant -> tests that see a difference, measured on the fixed code (cov2)
for f in (S / "cov2").glob("x.*"):
    for t, ids in json.loads(f.read_text()).items():
        for i in ids: sees.setdefault(i, []).append(t)
import xml.etree.ElementTree as ET
dur = {t.get("classname").replace(".", "/") + ".py::" + t.get("name"): float(t.get("time")) for t in ET.parse(S / "cov2.xml").iter("testcase")}
with open(out, "a", buffering=1) as o:
    for j, m in enumerate(ms):
        if j % n != k or m["key"] in done: continue
        if m.get("gone"): o.write(json.dumps({"key": m["key"], "by": "line rewritten by a fix"}) + "\n"); continue
        i = int(m["id"]) + 100000 * m["key"].startswith("N")
        t0 = [t for t in sees.get(i, []) if t]
        whole = m["key"].startswith("N")  # a mutant of a line the fixes wrote: every test counts
        pick = sorted((t for t in (dur if "" in sees.get(i, []) else t0) if whole or t.split("::")[0] in SIM + FILES), key=lambda t: dur[t])
        if not pick: o.write(json.dumps({"key": m["key"], "by": "never differs in the new tests", "seen": len(t0)}) + "\n"); continue
        p = T / m["file"]; src = p.read_bytes(); t = time.time()
        assert src[m["a"]:m["b"]].decode() == m["old"]
        p.write_bytes(src[:m["a"]] + m["new"].encode() + src[m["b"]:])
        try: got = run(sorted({x.split("::")[0] for x in pick}), pick)
        finally: p.write_bytes(src)
        o.write(json.dumps({"key": m["key"], "head": head[:7], "by": got, "tests": len(pick), "secs": round(time.time() - t)}) + "\n")
