#!/usr/bin/env python3
"""Run PrimaryBackupEpochReuse.tla: one (mode, property, bound) per TLC run.

  run_epoch_reuse.py JAR MODE PROPERTY BOUND [--mutant parity|fencing] [--out DIR] [--minutes N]

Exit status is TLC's (0 no violation, 12 invariant violated), 124 if stopped early.
"""
import argparse, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "PrimaryBackupEpochReuse"
BOUNDS = {  # MaxEpoch, MaxEntries, MaxRestarts, MaxFrames, MaxHbs
    "S": (4, 2, 1, 2, 1),
    "M": (4, 3, 1, 2, 2),
    "L": (6, 3, 2, 3, 2),
    "XL": (8, 4, 3, 3, 2),
}
MODES = {  # Persist, KeepJournal, restarts allowed, PosMode
    "baseline": ("none", True, False, "sender"),
    "baseline_recvpos": ("none", True, False, "recv"),
    "volatile_kept": ("none", True, True, "sender"),
    "volatile_lost": ("none", False, True, "sender"),
    "volatile_kept_jpos": ("none", True, True, "journal"),
    "volatile_lost_jpos": ("none", False, True, "journal"),
    "own_kept": ("own", True, True, "sender"),
    "own_lost": ("own", False, True, "sender"),
    "all_kept": ("all", True, True, "sender"),
    "all_lost": ("all", False, True, "sender"),
}
MIN_FREE_BYTES = 6 * 2**30  # TLC spills states to disk; leave room for everything else
PROPS = ["P1_OneOwner", "P2_NoLostEntry", "P3_Agreement", "P4_NoFailover", "P5_NoStaleApply", "P6_NoDeposedPrimary"]
MUTANTS = {  # line to replace -> replacement
    "parity": (r"^NextOwned\(m, n\) == .*$", "NextOwned(m, n) == m + 1"),
    "fencing": (r"^RuleD\(e, d\) == .*$", "RuleD(e, d) == TRUE"),
    # not a broken copy: promote() has no role check in the C++ (heartbeat.cpp:96)
    "repromote": (r'^(Promote\(n\) ==\n)    /\\ role\[n\] = "backup"\n', r"\1"),
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("jar")
    p.add_argument("mode", choices=MODES)
    p.add_argument("props", help="comma-separated, e.g. P1,P3")
    p.add_argument("bound", choices=BOUNDS)
    p.add_argument("--mutant", choices=MUTANTS)
    p.add_argument("--out")
    p.add_argument("--workers", type=int, default=4, help="1 gives a shortest trace")
    p.add_argument("--minutes", type=float, default=60)
    a = p.parse_args()

    props = [next(x for x in PROPS if x.startswith(k + "_")) for k in a.props.split(",")]
    persist, keep, restarts, pos = MODES[a.mode]
    epoch, entries, n_restarts, nframes, nhbs = BOUNDS[a.bound]
    cfg = (f"SPECIFICATION Spec\nCONSTANTS\n  MaxEpoch = {epoch}\n  MaxEntries = {entries}\n"
           f"  MaxRestarts = {n_restarts if restarts else 0}\n  MaxFrames = {nframes}\n  MaxHbs = {nhbs}\n"
           f'  Persist = "{persist}"\n  KeepJournal = {str(keep).upper()}\n  PosMode = "{pos}"\n'
           + "".join(f"INVARIANT {x}\n" for x in props))
    spec = (HERE / f"{NAME}.tla").read_text()
    if a.mutant:
        spec, n = re.subn(*MUTANTS[a.mutant], spec, flags=re.M)
        assert n == 1, "mutation did not apply"

    run = "-".join([a.mode, "".join(x[:2] for x in props), a.bound] + ([a.mutant] if a.mutant else []) +
                   ([f"w{a.workers}"] if a.workers != 4 else []))
    work = Path(tempfile.mkdtemp(prefix="epoch-reuse-"))
    (work / f"{NAME}.tla").write_text(spec)
    (work / "run.cfg").write_text(cfg)
    log = work / "tlc.log"
    cmd = ["java", "-Xmx8g", "-XX:+UseParallelGC", "-cp", str(Path(a.jar).resolve()), "tlc2.TLC",
           f"{NAME}.tla", "-config", "run.cfg", "-deadlock", "-workers", str(a.workers),
           "-metadir", str(work / "states")]
    start = time.time()
    with log.open("w") as f:
        tlc = subprocess.Popen(cmd, cwd=work, stdout=f, stderr=subprocess.STDOUT)
        stopped = None
        while tlc.poll() is None:
            if time.time() - start > a.minutes * 60:
                stopped = "time limit"
            elif shutil.disk_usage(work).free < MIN_FREE_BYTES:
                stopped = "low disk"
            if stopped:
                tlc.kill()
                tlc.wait()
                break
            time.sleep(0.2)
        code = 124 if stopped else tlc.returncode
    secs = time.time() - start
    text = log.read_text()

    # Last "N states generated, M distinct states found" line, progress or final.
    counts = re.findall(r"([\d,]+) states generated.*?([\d,]+) distinct states found", text)
    gen, dist = counts[-1] if counts else ("?", "?")
    depth = re.findall(r"depth of the complete state graph search is (\d+)", text)
    progress = re.findall(r"^Progress\((\d+)\)", text, flags=re.M)
    trace = re.findall(r"^State (\d+):", text, flags=re.M)
    if code == 0:
        result = "no violation, finished"
    elif code == 12:
        result = f"violated, trace of {trace[-1]} states"
    elif code == 124:
        result = f"stopped early ({stopped}), no violation so far"
    else:
        result = f"TLC error, exit {code}"
    depth_s = depth[-1] if depth else (f">={progress[-1]}" if progress else "-")
    row = [run, ",".join(x[:2] for x in props), gen, dist, depth_s, f"{secs:.1f}", result]
    print("\t".join(row))
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        dest = out / f"{run}.txt"
        i = 2
        while dest.exists():  # never overwrite a recorded run
            dest, i = out / f"{run}-{i}.txt", i + 1
        dest.write_text(cfg + "\n----\n" + text)
        with (out / "runs.tsv").open("a") as f:
            f.write("\t".join(row) + "\n")
    elif code not in (0, 12):
        print(text[-3000:], file=sys.stderr)
    shutil.rmtree(work, ignore_errors=True)
    sys.exit(code)


if __name__ == "__main__":
    main()
