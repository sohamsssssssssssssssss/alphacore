"""
Raw files for registry #17, as published. Run by hand; safe to stop with Ctrl+C and start again:

  cd backend && python3.11 -m experiments.pit.download --dest ~/alphacore-wt/pit-archive

It stores files and reads none of their contents beyond "is this the kind of file asked for".
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

NSE = "https://nsearchives.nseindia.com"
NIFTY = "https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage"
ACTIONS = "https://www.nseindia.in/api/corporates-corporateActions?index=equities"
# shortcut: only the circulars whose URL research/universe/PRICE_COVERAGE.md records; add others with --circular
CIRCULARS = [f"{NSE}/content/circulars/CMTR{n}.pdf" for n in (25326, 33746, 36475)]
RAW = Path(__file__).resolve().parents[3] / "data_snapshots" / "pit-universe" / "raw"
NEED_BYTES = 5 * 10**9
IN_A_ROW = 5


@dataclass(frozen=True)
class Job:
    path: str                    # in the archive, the layout loader.py reads
    url: str
    raw: str | None = None       # name of the same file among the feasibility samples
    day: date | None = None      # bhavcopy only
    extra: dict = field(default_factory=dict)


def bhavcopy_job(d, base=NSE):
    mon = d.strftime("%b").upper()
    name = f"cm{d:%d}{mon}{d.year}bhav.csv.zip"
    return Job(f"bhavcopy/{name}", f"{base}/content/historical/EQUITIES/{d.year}/{mon}/{name}",
               f"bhavcopy/{name}", d)


def all_jobs(today, circulars=()):
    jobs = [Job("symbolchange.csv", f"{NSE}/content/equities/symbolchange.csv", "symbolchange.csv")]
    jobs += [Job(f"holidays/{u.rsplit('/', 1)[1]}", u) for u in dict.fromkeys([*CIRCULARS, *circulars])]
    for y in range(2012, 2027):
        jobs.append(Job(f"actions/nse-{y}.csv", f"{ACTIONS}&from_date=01-01-{y}&to_date=31-12-{y}&csv=true",
                        # the running year is always fetched: a saved copy stops before "to"
                        f"corporate-actions/nse-{y}.csv" if y < today.year else None,
                        extra={"from": f"{y}-01-01", "to": min(date(y, 12, 31), today).isoformat()}))
    for n in range(108):  # Apr 2013 .. Mar 2022
        y, m = divmod(2013 * 12 + 3 + n, 12)
        name = f"indices_data{date(y, m + 1, 1):%b%Y}.zip"
        jobs.append(Job(f"lists/{name}", f"{NIFTY}/{name}", name))
    d = date(2012, 4, 1)
    while d <= date(2023, 3, 31):
        jobs.append(bhavcopy_job(d))
        d += timedelta(days=1)
    return jobs


def fetch(url):
    """The whole body, or an exception: read() raises on a body shorter than announced."""
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def wrong_kind(path, data):
    """Why `data` is not the file asked for, or None."""
    if data[:200].lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<"):
        return "an HTML page"
    if path.endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                return "a damaged zip" if z.testzip() else None
        except Exception:  # zipfile raises several types on junk
            return "not a zip"
    if path.endswith(".pdf"):
        return None if data.startswith(b"%PDF") and b"%%EOF" in data[-2048:] else "not a whole PDF"
    head = data[:500].lstrip(b"\xef\xbb\xbf").split(b"\n", 1)[0]
    if path.startswith("actions/") and not head.startswith(b'"SYMBOL","COMPANY NAME"'):
        return "not a corporate-action export"
    return None if b"," in head else "not a CSV"


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    os.replace(part, path)


def _intact(path, entry):
    return bool(entry) and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]


def _entry(job, data, retrieved_utc):
    return {"path": job.path, "url": job.url, "retrieved_utc": retrieved_utc, "retrieved": retrieved_utc[:10],
            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), **job.extra}


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(dest, jobs, raw=RAW, pause=2.0, out=print):
    """0: every job was tried. 2: stopped, the message says why. 130: Ctrl+C."""
    dest = Path(dest).expanduser()
    near = next(p for p in (dest, *dest.resolve().parents) if p.exists())
    if shutil.disk_usage(near).free < NEED_BYTES:
        out(f"STOPPED: less than 5 GB free on the disk of {dest}")
        return 2
    dest.mkdir(parents=True, exist_ok=True)
    for stale in dest.rglob("*.part"):
        stale.unlink()
    book = dest / "MANIFEST.json"
    old = json.loads(book.read_text()) if book.exists() else {}
    files = {e["path"]: e for e in old.get("files", [])}  # entries added by hand (terms/) are kept
    not_found, missing = old.get("not_found", {}), old.get("missing", {})
    holidays = dest / "terms" / "holidays.json"
    holidays = json.loads(holidays.read_text()) if holidays.exists() else {}
    samples = raw.parent / "MANIFEST.json"
    samples = json.loads(samples.read_text())["files"] if samples.exists() else {}

    def save():
        text = "".join(f"{p} {u}\n" for p, u in sorted(missing.items())).encode()
        _write(dest / "MISSING.txt", text)
        # the loader refuses a folder with a file the manifest does not list, so MISSING.txt is listed too
        files["MISSING.txt"] = {"path": "MISSING.txt", "retrieved": _now()[:10], "bytes": len(text),
                                "sha256": hashlib.sha256(text).hexdigest()}
        _write(book, json.dumps({"files": [files[p] for p in sorted(files)], "not_found": not_found,
                                 "missing": missing}, indent=1).encode())

    def keep(job, data, when):
        _write(dest / job.path, data)
        files[job.path] = _entry(job, data, when)
        missing.pop(job.path, None)
        not_found.pop(job.path, None)

    count, code, failures, gaps, asked = Counter(), 0, 0, 0, False
    try:
        for n, job in enumerate(jobs, 1):
            if n % 50 == 0:
                out(f"{n}/{len(jobs)} " + " ".join(f"{k}={v}" for k, v in sorted(count.items())))
            if _intact(dest / job.path, files.get(job.path)):
                count["already_here"] += 1
                gaps = 0 if job.day and job.day.weekday() < 5 else gaps
                continue
            if job.path in not_found:
                count["no_file_weekend_or_holiday"] += 1
                continue
            sample = samples.get(job.raw)
            if sample and _intact(raw / job.raw, sample):
                keep(job, (raw / job.raw).read_bytes(), sample["retrieved_utc"])
                count["reused"] += 1
                gaps = 0 if job.day and job.day.weekday() < 5 else gaps
                save()
                continue
            if asked:
                time.sleep(pause)
            asked, when, status, why = True, _now(), None, None
            try:
                data = fetch(job.url)
                why = wrong_kind(job.path, data)
            except urllib.error.HTTPError as exc:
                status, why = exc.code, f"HTTP {exc.code}"
            except (OSError, http.client.HTTPException) as exc:  # URLError and timeouts are OSError
                why = f"{type(exc).__name__}: {exc}"
            if why is None:
                keep(job, data, when)
                count["downloaded"] += 1
                failures = gaps = 0
            elif status in (403, 429):
                out(f"STOPPED: the server answered {status} for {job.url}\n"
                    "Wait some hours, then run the same command again. Do not use another source.")
                code = 2
                break
            elif status == 404 and job.day and (job.day.weekday() >= 5 or job.day.isoformat() in holidays):
                not_found[job.path] = {"url": job.url, "retrieved_utc": when}
                missing.pop(job.path, None)
                count["no_file_weekend_or_holiday"] += 1
                failures = 0
            else:
                missing[job.path] = job.url
                count["missing"] += 1
                if status == 404 and job.day:  # one holiday is normal; five weekdays running are not
                    gaps, failures = gaps + 1, 0
                else:
                    failures += 1
                    out(f"failed: {job.path}: {why}")
                if max(failures, gaps) >= IN_A_ROW:
                    out(f"STOPPED: {IN_A_ROW} failures in a row, the last {job.url} ({why})\n"
                        "Check the network and the URL, then run the same command again.")
                    code = 2
                    save()
                    break
            save()
    except KeyboardInterrupt:
        out("Stopped by Ctrl+C. Run the same command again to continue.")
        code = 130
    save()

    out(("FINISHED" if code == 0 else "INCOMPLETE") + " " +
        " ".join(f"{k}={v}" for k, v in sorted(count.items())))
    folders = Counter(p.split("/")[0] for p in files if p != "MISSING.txt")
    out("files by folder: " + " ".join(f"{k}={v}" for k, v in sorted(folders.items())))
    out(f"total size: {sum(e.get('bytes', 0) for e in files.values()) / 1e6:.0f} MB")
    out(f"missing: {len(missing)}, listed in {dest / 'MISSING.txt'}")
    return code


def main(argv=None):
    parser = argparse.ArgumentParser(description="Download the raw files for registry #17.")
    parser.add_argument("--dest", required=True)
    parser.add_argument("--circular", action="append", default=[], help="URL of another NSE holiday circular (PDF)")
    args = parser.parse_args(argv)
    return run(args.dest, all_jobs(datetime.now(timezone.utc).date(), args.circular))


if __name__ == "__main__":
    sys.exit(main())
