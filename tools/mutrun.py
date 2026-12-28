"""mutrun.py MUTANTS OUT [--full] [--ids a,b] : each mutant in its own copy of the tree, on its tests, fastest first, stop at the first failure."""
import argparse, json, os, shutil, signal, sys, time
from pathlib import Path
S = Path(__file__).resolve().parent
ap = argparse.ArgumentParser(); ap.add_argument("mutants"); ap.add_argument("out"); ap.add_argument("--full", action="store_true")
ap.add_argument("--cap", type=int, default=0, help="seconds, then set aside as open and run again without a cap")
ap.add_argument("--all", action="store_true", help="every test that sees a difference, and the tests that start other processes"); ap.add_argument("--rest", action="store_true", help="the slow and fuzz tests that see a difference, and the tests that start other processes")
ap.add_argument("--limit", type=float, default=1e9, help="own tests longer than this are left to --rest"); ap.add_argument("--budget", type=float, default=1e9); ap.add_argument("--jobs", type=int, default=4); ap.add_argument("--trees", default="wt")
a = ap.parse_args()
dur, infect = json.loads((S / "durations.json").read_text()), json.loads((S / "infect.json").read_text())
FUZZ = ("test_fuzz.py", "test_fuzz_files.py")
APART = ("test_the_record_does_not_depend_on_the_hash_seed", "test_two_processes", "test_only_one")  # they start Python processes the watch cannot see
isfuzz = lambda t: any("/" + f in t for f in FUZZ)
import pytest, _pytest.assertion.rewrite, numpy, pandas  # noqa  loaded once, before the forks
import asyncio, pytest_asyncio, sqlite3, zipfile, xml.etree.ElementTree, csv, decimal, unittest.mock, subprocess  # noqa
try: import pydantic, fastapi, sqlalchemy, requests, hypothesis  # noqa
except ImportError: pass

def tests_of(m):
    got = infect.get(str(m["id"]), [])
    if "" in got: return [t for t in dur if not isfuzz(t)]  # it differs at import
    return [t for t in got if not isfuzz(t)]

import pickle, functools
WATCH = json.loads((S / "seedwatch.json").read_text()); ATIMPORT = set(WATCH.pop("import")); WATCH = {tuple(json.loads(k)): set(v) | ATIMPORT for k, v in WATCH.items()}
@functools.lru_cache(None)
def load(): return pickle.loads((S / "seedbase.pkl").read_bytes())  # read in the child: its classes are those of the child's tree
class Sel:
    def __init__(s, order, res, mid): s.mid = mid; s.order, s.res, s.done = {t: i for i, t in enumerate(order)}, res, 0
    def pytest_collection_modifyitems(s, items):
        items[:] = sorted((i for i in items if i.nodeid in s.order), key=lambda i: s.order[i.nodeid])
        s.res["selected"] = len(items)
        sees = lambda j: j not in WATCH or s.mid in WATCH[j]
        M = sys.modules.get("tests.pit.test_fuzz")
        if M:
            from collections import Counter
            whole = M.run; M.shrink = lambda spec, prop: spec  # a failure is enough
            def first(seeds, make=M.generate10):  # stop at the first failing seed; a market that sees no difference keeps its result
                stats = Counter()
                for x in seeds:
                    j = ("f", make.__name__, x); got, bad = whole([x], make) if sees(j) else load()[j]
                    stats += got
                    if bad: return stats, bad
                return stats, []
            M.run = first
        V = sys.modules.get("tests.pit.test_vs_reference")
        if V:
            cmp_ = V.compare
            V.compare = lambda seed, variant=None: cmp_(seed, variant) if sees(("r", variant, seed)) else load()["r", variant, seed]
        A = sys.modules.get("tests.pit.test_fuzz_files")
        if A:
            chk = A.check
            A.check = lambda seed: chk(seed) if sees(("a", None, seed)) else load()["a", None, seed]
    def pytest_runtest_logstart(s, nodeid):
        s.res["at"] = nodeid; s.dump(); signal.setitimer(signal.ITIMER_REAL, (60 if s.res.get("ran") else 600) + 15 * dur.get(nodeid, 1))
    def pytest_runtest_logreport(s, report):
        if report.when == "call": s.res["ran"] = s.res.get("ran", 0) + 1
        if report.failed: s.res["failed"] = report.nodeid; s.res["why"] = str(getattr(report.longrepr, "reprcrash", None) and report.longrepr.reprcrash.message)[:200]
    def pytest_collectreport(s, report):
        if report.failed: s.res["failed"] = "collect " + report.nodeid; s.res["why"] = str(report.longrepr)[-300:]
    def dump(s): Path(s.res["path"]).write_text(json.dumps(s.res))

def child(slot, order, path, mid):
    os.setsid(); signal.signal(signal.SIGALRM, signal.SIG_DFL)
    if a.cap:
        import threading
        threading.Timer(a.cap, lambda: os.kill(os.getpid(), signal.SIGUSR1)).start()
    tree = S / a.trees / str(slot) / "backend"; os.chdir(tree); sys.path.insert(0, str(tree)); sys.dont_write_bytecode = True
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"; os.environ.pop("PYTHONPATH", None)
    fd = os.open(str(path) + ".log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC); os.dup2(fd, 1); os.dup2(fd, 2)
    res = {"path": str(path)}; sel = Sel(order, res, mid); signal.setitimer(signal.ITIMER_REAL, 120)
    rc = pytest.main(["-q", "-x", "-p", "no:cacheprovider", "-p", "no:xdist", "--tb=short", f"--basetemp={S}/tmp{a.trees}{slot}", *sorted({t.split("::")[0] for t in order})], plugins=[sel])
    res["rc"] = int(rc); sel.dump(); os._exit(0)

subprocess.run(f"for i in $(seq 0 {a.jobs - 1}); do git -C {S}/{a.trees}/$i checkout -q -- . ; done; python {S}/speed.py {S}/{a.trees}/*/backend/tests/pit/archive_helpers.py", shell=True, check=True)
killers = {}  # (file, function) -> tests that caught a mutant there: tried first, since the order does not change a verdict
muts = [json.loads(l) for l in open(a.mutants)]
done = {json.loads(l)["id"] for l in open(a.out)} if os.path.exists(a.out) else set()
byid = {m["id"]: m for m in muts}
for l in open(a.out) if os.path.exists(a.out) else ():
    r = json.loads(l)
    if r["verdict"] == "caught" and r["by"] in dur: killers.setdefault(byid[r["id"]]["file"], []).append((byid[r["id"]]["line"], r["by"]))
todo = [m for m in muts if m["id"] not in done]; free = list(range(a.jobs)); live = {}; t0 = time.time()
out = open(a.out, "a", buffering=1)
def finish(m, slot, path, start, status):
    f = S / a.trees / str(slot) / m["file"]; f.write_bytes(m["_orig"])
    res = json.loads(path.read_text()) if path.exists() else {}
    if os.WIFSIGNALED(status): v = "timeout" if os.WTERMSIG(status) == signal.SIGALRM else "open" if os.WTERMSIG(status) == signal.SIGUSR1 else f"signal {os.WTERMSIG(status)}"
    elif res.get("failed"): v = "caught"
    elif res.get("rc") == 0 and res.get("ran"): v = "survived"
    else: v = f"error rc {res.get('rc')}"
    if v == "caught" and res["failed"] in dur:
        killers.setdefault(m["file"], []).append((m["line"], res["failed"]))
    out.write(json.dumps({"id": m["id"], "verdict": v, "by": res.get("failed") or (res.get("at") if v == "timeout" else None), "why": res.get("why"),
                          "selected": res.get("selected"), "ran": res.get("ran"), "secs": round(time.time() - start, 1)}) + "\n")
while todo or live:
    while todo and free and time.time() - t0 < a.budget:
        m = todo.pop(0); mapped = tests_of(m)
        if a.full: order = sorted((t for t in dur), key=lambda t: (isfuzz(t), t in set(mapped), dur[t]))
        elif a.rest or a.all:
            got = infect.get(str(m["id"]), []); got = list(dur) if "" in got else got
            order = sorted({t for t in got if a.all or isfuzz(t) or dur[t] > a.limit} | {t for t in dur if t.split("::")[1].startswith(APART)}, key=lambda t: dur[t])
        else: mapped = [t for t in mapped if dur[t] <= a.limit]; order = sorted(mapped, key=lambda t: dur[t])
        near = sorted((abs(l - m["line"]), n, t) for n, (l, t) in enumerate(killers.get(m["file"], [])))
        first = [t for t in dict.fromkeys(t for _, _, t in near) if t in set(order)][:8]
        order = sorted(order, key=lambda t: ("test_amendment_12" not in t, dur[t])) if not a.full else order
        if not a.full: order = first + [t for t in order if t not in first]
        if not order:
            out.write(json.dumps({"id": m["id"], "verdict": "no test reaches it"}) + "\n"); continue
        slot = free.pop(0); f = S / a.trees / str(slot) / m["file"]; src = m["_orig"] = f.read_bytes()
        assert src[m["a"]:m["b"]].decode() == m["old"], m
        f.write_bytes(src[:m["a"]] + m["new"].encode() + src[m["b"]:])
        path = S / f"res{a.trees}{slot}.json"; path.unlink(missing_ok=True)
        pid = os.fork()
        if not pid:
            try: child(slot, order, path, m["id"])
            finally: os._exit(3)
        live[pid] = (m, slot, path, time.time())
    if not live: break
    pid, status = os.waitpid(-1, 0)
    if pid in live:
        try: os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError: pass
        m, slot, path, start = live.pop(pid); finish(m, slot, path, start, status); free.append(slot)
print("left", len(todo), "secs", round(time.time() - t0))
