import glob, json, xml.etree.ElementTree as ET
from pathlib import Path
S = Path(__file__).resolve().parent; inf = {}
for f in glob.glob(str(S / "cov" / "x.*")):
    for t, ids in json.loads(Path(f).read_text()).items():
        for i in ids: inf.setdefault(i, set()).add(t)
(S / "infect.json").write_text(json.dumps({i: sorted(t) for i, t in sorted(inf.items())}))
dur, bad = {}, []
for t in ET.parse(S.parent / "base.xml").iter("testcase"):
    dur[t.get("classname").replace(".", "/") + ".py::" + t.get("name")] = float(t.get("time"))
for t in ET.parse(S / "cov.xml").iter("testcase"):
    if t.find("failure") is not None or t.find("error") is not None: bad.append(t.get("name"))
(S / "durations.json").write_text(json.dumps(dur))
n = sum(1 for _ in open(S / "core.jsonl")); ids = {json.loads(l)["id"] for l in open(S / "core.jsonl")}
names = {t for v in inf.values() for t in v if t}
print("mutants", n, "never differ", len(ids - set(inf)), "at import", sum("" in v for v in inf.values()), "failed under watch", bad, "unknown names", list(names - set(dur))[:3])
