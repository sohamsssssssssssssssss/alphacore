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
def run(files):
    r, w = os.pipe(); pid = os.fork()
    if pid: os.close(w); got = os.fdopen(r).read(); os.waitpid(pid, 0); return got
    os.close(r); os.chdir(T / "backend"); sys.path.insert(0, str(T / "backend")); sys.dont_write_bytecode = True
    d = os.open("/dev/null", os.O_WRONLY); os.dup2(d, 1); os.dup2(d, 2); f = []
    class P:
        def pytest_runtest_logreport(s, report):
            if report.failed: f.append(report.nodeid.split("::")[-1])
        def pytest_collectreport(s, report):
            if report.failed: f.append("COLLECT " + str(report.longrepr)[-200:])
    rc = pytest.main(["-q", "-x", "-p", "no:cacheprovider", f"--basetemp={S}/tmpfin{k}", *files], plugins=[P()])
    os.write(w, (f[0] if f else "SURVIVES" if rc == 0 else f"rc {rc}").encode()); os._exit(0)
SIM = ["tests/pit/test_mutation_gaps_12.py"]; FILES = ["tests/pit/test_missing_renames.py", "tests/pit/test_mutation_gaps_12_files.py"]
with open(out, "a", buffering=1) as o:
    for j, m in enumerate(ms):
        if j % n != k or m["key"] in done: continue
        if m.get("gone"): o.write(json.dumps({"key": m["key"], "by": "line rewritten by a fix"}) + "\n"); continue
        p = T / m["file"]; src = p.read_bytes(); t = time.time()
        assert src[m["a"]:m["b"]].decode() == m["old"]
        p.write_bytes(src[:m["a"]] + m["new"].encode() + src[m["b"]:])
        try: got = run(SIM + FILES if "simulator" in m["file"] else FILES + SIM)
        finally: p.write_bytes(src)
        o.write(json.dumps({"key": m["key"], "head": head[:7], "by": got, "secs": round(time.time() - t)}) + "\n")
