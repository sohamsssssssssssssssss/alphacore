"""The #17 downloader against a local fake server. Nothing here touches the network."""
import hashlib
import io
import json
import threading
import zipfile
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from experiments.pit import download, loader

TODAY = date(2026, 12, 23)


def zipped(text="x"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.csv", text)
    return buf.getvalue()


@pytest.fixture
def server():
    """routes: url path -> (status, body) or "cut"; anything else is 404."""
    routes, asked = {}, []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.path, self.headers["User-Agent"]))
            got = routes.get(self.path, (404, b"no"))
            status, body = (200, zipped()) if got == "cut" else got
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body[: len(body) // 2] if got == "cut" else body)

        def log_message(self, *a):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", routes, asked
    httpd.shutdown()


def day(base, d):
    return download.bhavcopy_job(d, base)


def run(tmp_path, jobs, **kw):
    lines = []
    code = download.run(tmp_path / "a", jobs, raw=kw.pop("raw", tmp_path / "noraw"), pause=0, out=lines.append, **kw)
    return code, "\n".join(lines)


def manifest(tmp_path):
    return json.loads((tmp_path / "a" / "MANIFEST.json").read_text())


def readable(tmp_path):
    """The loader's own reader accepts the folder: every file listed, every listed file intact."""
    archive = loader.Archive(tmp_path / "a")
    for path, entry in archive.entries.items():
        archive.read(path)
        date.fromisoformat(entry["retrieved"])
    return archive


def test_normal_day_and_weekend_404(tmp_path, server):
    base, routes, asked = server
    fri, sat = day(base, date(2013, 4, 5)), day(base, date(2013, 4, 6))
    routes[fri.url[len(base):]] = (200, zipped())
    code, out = run(tmp_path, [fri, sat])
    assert code == 0 and asked[0][1] == "Mozilla/5.0"
    assert fri.path == "bhavcopy/cm05APR2013bhav.csv.zip"
    entry = readable(tmp_path).entries[fri.path]
    assert entry["url"] == fri.url and entry["bytes"] == len(zipped()) and entry["retrieved_utc"].endswith("Z")
    assert (tmp_path / "a" / "MISSING.txt").read_text() == ""
    assert sat.path in manifest(tmp_path)["not_found"]
    run(tmp_path, [fri, sat])
    assert len(asked) == 2  # nothing is asked twice


def test_missing_weekday_is_listed_and_retried_but_a_listed_holiday_is_not(tmp_path, server):
    base, routes, asked = server
    mon, tue = day(base, date(2013, 4, 8)), day(base, date(2013, 4, 9))
    terms = tmp_path / "a" / "terms"
    terms.mkdir(parents=True)
    (terms / "holidays.json").write_text('{"2013-04-09": "circular"}')
    run(tmp_path, [mon, tue])
    assert (tmp_path / "a" / "MISSING.txt").read_text() == f"{mon.path} {mon.url}\n"
    routes[mon.url[len(base):]] = (200, zipped())
    run(tmp_path, [mon, tue])
    assert (tmp_path / "a" / "MISSING.txt").read_text() == "" and len(asked) == 3


@pytest.mark.parametrize("answer", [(200, b"<!DOCTYPE html><html>blocked</html>"), "cut", (200, b"PK\x03\x04junk")],
                         ids=["html", "interrupted", "bad_zip"])
def test_a_bad_answer_is_not_saved_and_is_asked_again(tmp_path, server, answer):
    base, routes, _ = server
    job = day(base, date(2013, 4, 8))
    routes[job.url[len(base):]] = answer
    run(tmp_path, [job])
    assert not (tmp_path / "a" / job.path).exists() and not list((tmp_path / "a").rglob("*.part"))
    assert job.path in (tmp_path / "a" / "MISSING.txt").read_text()
    routes[job.url[len(base):]] = (200, zipped())
    run(tmp_path, [job])
    assert job.path in readable(tmp_path).entries


@pytest.mark.parametrize("status", [403, 429])
def test_refusal_stops_at_once(tmp_path, server, status):
    base, routes, asked = server
    jobs = [day(base, date(2013, 4, d)) for d in (8, 9)]
    routes[jobs[0].url[len(base):]] = (status, b"slow down")
    code, out = run(tmp_path, jobs)
    assert code == 2 and len(asked) == 1 and str(status) in out


@pytest.mark.parametrize("status", [500, 404], ids=["server_error", "weekdays_all_missing"])
def test_five_failures_in_a_row_stop(tmp_path, server, status):
    base, routes, asked = server
    jobs = [day(base, date(2013, 4, d)) for d in (8, 9, 10, 11, 12, 15, 16)]
    for j in jobs:
        routes[j.url[len(base):]] = (status, b"no")
    code, out = run(tmp_path, jobs)
    assert code == 2 and len(asked) == 5 and "5 " in out


def test_ctrl_c_then_resume(tmp_path, server, monkeypatch):
    base, routes, asked = server
    jobs = [day(base, date(2013, 4, d)) for d in (8, 9)]
    for j in jobs:
        routes[j.url[len(base):]] = (200, zipped(j.path))
    real = download.fetch

    def interrupted(url):
        if url == jobs[1].url:
            raise KeyboardInterrupt
        return real(url)

    monkeypatch.setattr(download, "fetch", interrupted)
    assert run(tmp_path, jobs)[0] == 130
    (tmp_path / "a" / "bhavcopy" / "stale.part").write_bytes(b"half")
    monkeypatch.setattr(download, "fetch", real)
    assert run(tmp_path, jobs)[0] == 0 and len(asked) == 2
    assert set(readable(tmp_path).entries) == {jobs[0].path, jobs[1].path, "MISSING.txt"}


def test_a_damaged_file_is_fetched_again(tmp_path, server):
    base, routes, asked = server
    job = day(base, date(2013, 4, 8))
    routes[job.url[len(base):]] = (200, zipped())
    run(tmp_path, [job])
    (tmp_path / "a" / job.path).write_bytes(b"damaged")
    run(tmp_path, [job])
    assert len(asked) == 2 and readable(tmp_path)


def test_a_saved_sample_is_reused_only_when_its_checksum_matches(tmp_path, server):
    base, routes, asked = server
    good, bad = (day(base, date(2013, 4, d)) for d in (8, 9))
    raw = tmp_path / "u" / "raw"
    (raw / "bhavcopy").mkdir(parents=True)
    files = {}
    for job, sha in ((good, hashlib.sha256(zipped()).hexdigest()), (bad, "0" * 64)):
        (raw / job.path).write_bytes(zipped())
        files[job.path] = {"sha256": sha, "retrieved_utc": "2026-12-10T21:00:00Z"}
        routes[job.url[len(base):]] = (200, zipped("fresh"))
    (raw.parent / "MANIFEST.json").write_text(json.dumps({"files": files}))
    run(tmp_path, [good, bad], raw=raw)
    assert [p for p, _ in asked] == [bad.url[len(base):]]
    assert readable(tmp_path).entries[good.path]["retrieved"] == "2026-12-10"


def test_the_full_job_list():
    jobs = download.all_jobs(TODAY)
    paths = [j.path for j in jobs]
    assert len(paths) == len(set(paths))
    assert sum(p.startswith("bhavcopy/") for p in paths) == (date(2023, 3, 31) - date(2012, 4, 1)).days + 1
    assert sum(p.startswith("lists/") for p in paths) == 108
    actions = [j for j in jobs if j.path.startswith("actions/")]
    assert len(actions) == 15 and actions[0].extra == {"from": "2012-01-01", "to": "2012-12-31"}
    assert actions[-1].extra["to"] == "2026-12-23"
    assert actions[-1].raw is None  # an older saved copy of the running year would not cover up to "to"
    assert "symbolchange.csv" in paths and sum(p.startswith("holidays/") for p in paths) == 3
    assert paths[-1].startswith("bhavcopy/")  # the small sets first: a stop there does not hide them
    sample = next(j for j in jobs if j.path == "bhavcopy/cm01APR2013bhav.csv.zip")
    assert sample.url == "https://nsearchives.nseindia.com/content/historical/EQUITIES/2013/APR/cm01APR2013bhav.csv.zip"


def test_too_little_disk(tmp_path, monkeypatch):
    monkeypatch.setattr(download.shutil, "disk_usage", lambda p: type("U", (), {"free": 10**9})())
    code, out = run(tmp_path, [])
    assert code == 2 and "5 GB" in out


def test_a_rerun_does_not_count_holidays_weeks_apart_as_in_a_row(tmp_path, server):
    base, routes, asked = server
    jobs = [day(base, date(2013, 4, 1) + timedelta(n)) for n in range(0, 49) if n % 7 < 5]
    holidays = jobs[::6]
    for j in jobs:
        if j not in holidays:
            routes[j.url[len(base):]] = (200, zipped())
    assert run(tmp_path, jobs)[0] == 0 and len(holidays) > 5
    del asked[:]
    assert run(tmp_path, jobs)[0] == 0 and len(asked) == len(holidays)


def test_a_day_later_listed_as_a_holiday_leaves_missing_txt(tmp_path, server):
    base, _, _ = server
    job = day(base, date(2013, 4, 9))
    run(tmp_path, [job])
    assert job.path in (tmp_path / "a" / "MISSING.txt").read_text()
    (tmp_path / "a" / "terms").mkdir()
    (tmp_path / "a" / "terms" / "holidays.json").write_text('{"2013-04-09": "circular"}')
    run(tmp_path, [job])
    assert (tmp_path / "a" / "MISSING.txt").read_text() == ""
