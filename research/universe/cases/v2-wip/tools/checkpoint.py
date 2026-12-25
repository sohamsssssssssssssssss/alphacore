"""Rewrite RESUME.md from what is on disk. usage: python3 -I checkpoint.py [--loop]  (loop: every 10 min, 14 h max)"""
import datetime, json, pathlib, sys, time
ROOT = pathlib.Path(__file__).resolve().parent.parent

def ids(p):
    out = set()
    if p.exists():
        for l in p.read_text().splitlines():
            try: j = json.loads(l); out.add((j["id"], j.get("field"), json.dumps(j.get("value")) if j.get("field") == "share_event" else None))
            except Exception: pass   # half-written last line
    return out

def write():
    t, todo = [], []
    for n in range(1, 16):
        b = f"B{n:02d}"; want = len(json.load(open(ROOT / f"batches/{b}.json")))
        f, c = len(ids(ROOT / f"out/finder/{b}.jsonl")), len(ids(ROOT / f"out/checker/{b}.jsonl"))
        inp = ROOT / f"out/referee/{b}_in.json"
        need = sum(len(x["differences"]) + len(x["share_events_listed_by_only_one"]) for x in json.load(open(inp))) if inp.exists() else None
        q = ROOT / f"out/referee/{b}.jsonl"; r = sum(l.rstrip().endswith("}") for l in q.read_text().splitlines()) if q.exists() else 0
        t.append(f"| {b} | {f}/{want} | {c}/{want} | {r}/{need if need is not None else '-'} |")
        if f < want: todo.append(f"{b} finder")
        elif c < want: todo.append(f"{b} checker")
        elif need is None or r < need: todo.append(f"{b} referee" if need is not None else f"{b} validate + compare + referee")
    running = json.loads((ROOT / "RUNNING.json").read_text())
    (ROOT / "RESUME.md").write_text(f"""# RESUME: case document swarm
Time: {datetime.datetime.now().astimezone().isoformat(timespec='seconds')}
Chat started in: ~/alphacore-wt (work folder ~/alphacore-wt/case-docs)
Commit: 837cd9a (WIP, pushed at the user's request) on branch wip/case-docs-v2; checkout in tmp/push. Input taken from origin/main c05b0b8d71e1b3336b17e116ba33201486ab9299.
Read with: PROGRESS.md (per-batch commands, consistency pass), PROTOCOL.md, REFEREE.md.

## Done on disk (finder cases / checker cases / referee items)
| batch | finder | checker | referee |
|---|---|---|---|
""" + "\n".join(t) + f"""

## Agents running at last update (dead after a shutdown; counts above are the truth)
""" + "\n".join(f"- {k}: {v}" for k, v in running.items()) + f"""

## Next step
1. For anything unfinished, resume the agent above by SendMessage, or start a new one with the same prompt; agents skip ids already written. Max 6 at once. Order: {', '.join(todo[:12]) or 'all batches done'}{' ...' if len(todo) > 12 else ''}
2. When all 15 are done: consistency pass (announced_date, event_type; see PROGRESS.md) -> out/override/1_consistency.jsonl; hunters for not-found -> out/override/2_hunters.jsonl; `python3 -I tools/build.py`; auditor (40 random facts + every changed value) -> out/override/3_auditor.jsonl; build again; report.
Run `tools/venv/bin/python -I tools/validate.py <file>` again on any finder/checker file whose agent was cut off. A half-written last line must be deleted before use.
""")

if __name__ == "__main__":
    write()
    if "--loop" in sys.argv:
        for _ in range(84): time.sleep(600); write()
