import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fetch import fetch, ROOT
bad = 0
for u in json.load(open(ROOT / "batches/lead_urls.json")):
    try: r = fetch(u); print(r["status"], r["cached"], u, flush=True)
    except SystemExit as e: bad += 1; print("FAIL", u, e, flush=True)
print("done, failed:", bad)
