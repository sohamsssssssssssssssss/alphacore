"""kill.py ids(comma) test files or node ids...: which of these mutants do these tests catch? (own tree, new tests copied from the repo)"""
import json, os, shutil, subprocess, sys
from pathlib import Path
S = Path(__file__).resolve().parent; T = S / "mine2"; R = Path("/home/user/alphacore")
subprocess.run(["git", "-C", str(T), "checkout", "-q", "--", "."], check=True)
for f in (R / "backend/tests/pit").glob("*.py"): shutil.copy(f, T / "backend/tests/pit" / f.name)
ms = {json.loads(l)["id"]: json.loads(l) for l in open(S / "mutants.jsonl")}
JOBS = []
import pytest, numpy, pandas, pytest_asyncio, asyncio  # noqa
def run(i, tests):
    r, w = os.pipe(); pid = os.fork()
    if pid: os.close(w); out = os.fdopen(r).read(); os.waitpid(pid, 0); return out
    os.close(r); os.chdir(T / "backend"); sys.path.insert(0, str(T / "backend")); sys.dont_write_bytecode = True
    n = os.open("/dev/null", os.O_WRONLY); os.dup2(n, 1); os.dup2(n, 2); f = []
    class P:
        def pytest_runtest_logreport(s, report):
            if report.failed: f.append(report.nodeid.split("::")[-1])
        def pytest_collectreport(s, report):
            if report.failed: f.append("COLLECT " + str(report.longrepr)[-200:])
    pytest.main(["-q", "-x", "-p", "no:cacheprovider", f"--basetemp={S}/tmpmine2", *tests], plugins=[P()]); os.write(w, ("caught by " + f[0] if f else "SURVIVES").encode()); os._exit(0)
import json as _j
for line in open(sys.argv[1]):
    if not line.strip(): continue
    ids, k = line.strip().split(" ", 1)
    for i in map(int, ids.split(",")): JOBS.append((i, ["-k", k, "tests/pit/test_mutation_gaps_12.py", "tests/pit/test_mutation_gaps_12_files.py", "tests/pit/test_missing_renames.py", "tests/pit/test_amendment_12_files.py"]))
for i, tests in JOBS:
    m = ms[i]; p = T / m["file"]; src = p.read_bytes()
    p.write_bytes(src[:m["a"]] + m["new"].encode() + src[m["b"]:])
    try: print(i, m["file"].split("/")[-1], m["line"], m["kind"], "->", run(i, tests), flush=True)
    finally: p.write_bytes(src)
