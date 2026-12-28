import glob, json, sqlite3, xml.etree.ElementTree as ET
from pathlib import Path
import coverage
S = Path(__file__).resolve().parent
tests, idx, lines = [], {}, {}
for f in sorted(glob.glob(str(S / "cov" / "c.*"))):
    d = coverage.CoverageData(basename=f); d.read()
    for path in d.measured_files():
        rel = path[path.index("backend/experiments"):]
        for line, ctx in d.contexts_by_lineno(path).items():
            got = lines.setdefault(rel, {}).setdefault(line, set())
            for c in ctx:
                if c not in idx: idx[c] = len(tests); tests.append(c)
                got.add(idx[c])
(S / "cover.json").write_text(json.dumps({"tests": tests, "lines": {f: {str(l): sorted(v) for l, v in ls.items()} for f, ls in lines.items()}}))
dur = {}
for t in ET.parse(S / "cov.xml").iter("testcase"):
    dur[t.get("classname").replace(".", "/") + ".py::" + t.get("name")] = float(t.get("time"))
missing = [t for t in tests if t and t not in dur]
(S / "durations.json").write_text(json.dumps(dur))
print(len(tests), len(dur), "missing", missing[:5], "total secs", round(sum(dur.values())))
b = sorted(dur.items(), key=lambda x: -x[1]); print(b[:25])
from collections import Counter
c = Counter()
for t, x in dur.items(): c[t.split("::")[0].split("/")[-1]] += x
print(c.most_common(20))
