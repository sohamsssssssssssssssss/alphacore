"""quotecheck.py FILE... : every referee/hunter line with a url has its quote on the cited page. Run with the venv python."""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from validate import check
for f in sys.argv[1:]:
    n = bad = 0
    for l in pathlib.Path(f).read_text().splitlines():
        if not l.strip(): continue
        v = json.loads(l)
        if v.get("url") and v.get("verdict") == "settled":
            n += 1; e = check(v)
            if e: bad += 1; print("  ", v["id"], v["field"], e)
    print(f, n, "quotes,", bad, "problems")
