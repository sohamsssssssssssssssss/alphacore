"""Put holidays.json and its circulars into the PIT archive and list them in MANIFEST.json. Offline.

  python3.11 research/universe/holidays/place.py --src <folder of circular PDFs> --dest <archive>
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "backend"))
from experiments.pit.download import _entry, _write, Job  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--src", required=True, type=Path)
parser.add_argument("--dest", required=True, type=Path)
args = parser.parse_args()
src, dest = args.src.expanduser(), args.dest.expanduser()

book = json.loads((dest / "MANIFEST.json").read_bytes())
files = {e["path"]: e for e in book["files"]}
circulars = json.loads((HERE / "circulars.json").read_text())
new = {}
for c in circulars:  # every source file is checked before anything is written
    data = (src / c["file"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != c["sha256"]:
        sys.exit(f"STOPPED: {src / c['file']} is not the file that was read (sha256 differs)")
    path = f"holidays/{c['file']}"
    if path in files and files[path]["sha256"] != c["sha256"]:
        sys.exit(f"STOPPED: the archive already lists a different {path}")
    if path not in files:
        new[path] = (data, _entry(Job(path, c["url"]), data, c["retrieved_utc"]))
terms = (HERE / "holidays.json").read_bytes()
new["terms/holidays.json"] = (terms, {"path": "terms/holidays.json", "bytes": len(terms),
                                      "sha256": hashlib.sha256(terms).hexdigest()})
for path, (data, entry) in new.items():
    _write(dest / path, data)
    files[path] = entry
book["files"] = [files[p] for p in sorted(files)]
_write(dest / "MANIFEST.json", json.dumps(book, indent=1).encode())
print(f"placed {len(new)} files in {dest}")
