#!/usr/bin/env python3
"""The ONLY way any agent touches a web site. Cache + one request per 3 s per site across all processes.
usage: python3 -I fetch.py URL [--company "Name"]     (--company: URL is that company's/acquirer's own site)
Prints one JSON line: file, sha256, status, retrieved_utc, cached."""
import datetime, fcntl, hashlib, http.cookiejar, json, pathlib, re, shutil, sys, time, urllib.error, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "sources/MANIFEST.jsonl"
OFFICIAL = ("nseindia.com", "nseindia.in", "bseindia.com", "sebi.gov.in", "rbi.org.in", "gov.in", "nic.in")
PRICE = re.compile(r"bhav|sec_bhavdata|/historical/equities|historicaloR|quote-equity|GetQuote|StockReach|priceband|chart(?!er)", re.I)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a): return None

def under(host, d): return host == d or host.endswith("." + d)

def site(host):
    for name in ("nseindia", "bseindia"):
        if re.search(rf"(^|\.){name}\.(com|in)$", host): return name
    p = host.split(".")
    n = 3 if len(p) > 2 and p[-2] in ("co", "org", "gov", "nic", "com", "net") else 2
    return ".".join(p[-n:])

def key(url):
    u = urllib.parse.urlsplit(url.strip())
    host = (u.hostname or "").replace("nseindia.in", "nseindia.com")
    return urllib.parse.urlunsplit(("https", host, u.path, u.query, ""))

def lookup(k):
    if MANIFEST.exists():
        for line in MANIFEST.read_text().splitlines():
            r = json.loads(line)
            if r["key"] == k and r["status"] == 200: return r
        for line in MANIFEST.read_text().splitlines():
            r = json.loads(line)
            if r["key"] == k: return r

def refused():
    p = ROOT / "tools/refused.json"
    return json.loads(p.read_text()) if p.exists() else {}

def update_refused(host, fn):
    with open(ROOT / "locks/refused", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        d = refused(); fn(d.setdefault(host, {"strikes": 0, "blocked": False, "urls": []}))
        (ROOT / "tools/refused.json").write_text(json.dumps(d, indent=1))

def note_refusal(host, status, url, hard):
    def fn(h):
        h["strikes"] += 1; h["urls"].append(f"{status} {url}")
        h["blocked"] = h["blocked"] or hard or h["strikes"] >= 2   # two different URLs in a row
    update_refused(host, fn)

def clear_strikes(host):
    if refused().get(host, {}).get("strikes"):
        update_refused(host, lambda h: h["blocked"] or h.update(strikes=0))

def throttle(url):
    host = urllib.parse.urlsplit(url).hostname
    with open(ROOT / f"locks/site_{site(host)}", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        if refused().get(host, {}).get("blocked"): sys.exit(f"REFUSED: {host} refused us earlier; do not use it")
        f.seek(0); time.sleep(max(0, float(f.read() or 0) + 3.05 - time.time()))
        f.seek(0); f.truncate(); f.write(str(time.time()))
        with open(ROOT / "sources/requests.log", "a") as log:
            log.write(f"{time.time():.3f} {site(host)} {url}\n")

def fetch(url, company=None):
    k = key(url)
    with open(ROOT / f"locks/url_{hashlib.sha1(k.encode()).hexdigest()}", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        hit = lookup(k)
        if hit and (hit["status"] == 200 or hit["url"] == url): return dict(hit, cached=True)   # a 404 on .in says nothing about .com
        if any(x.split(" ", 1)[1] == url.strip().replace(" ", "%20") for h in refused().values() for x in h["urls"]):
            sys.exit("REFUSED earlier for this URL. Do not retry.")
        if shutil.disk_usage(ROOT).free < 4e9: sys.exit("STOP: under 4 GB free disk; report this")
        errs = ROOT / f"locks/err_{hashlib.sha1(k.encode()).hexdigest()}"
        if errs.exists() and len(errs.read_text()) >= 2: sys.exit("UNAVAILABLE: failed twice with a server error; do not retry")
        jar = http.cookiejar.MozillaCookieJar(str(ROOT / "tools/cookies.txt"))
        try: jar.load(ignore_discard=True)
        except OSError: pass
        opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPCookieProcessor(jar))
        cur = url.strip().replace(" ", "%20")
        for _ in range(6):
            u = urllib.parse.urlsplit(cur); host = u.hostname or ""
            if u.scheme not in ("http", "https"): sys.exit("not a web URL")
            if not (any(under(host, d) for d in OFFICIAL) or company):
                sys.exit(f"host not allowed: {host} (regulator/exchange/court, or pass --company for the company's own site)")
            if PRICE.search(u.path + "?" + u.query): sys.exit("price/volume data is forbidden in this job")
            throttle(cur)
            req = urllib.request.Request(cur, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Language": "en-US,en"})
            try: r = opener.open(req, timeout=90)
            except urllib.error.HTTPError as e: r = e
            except Exception as e: sys.exit(f"NETWORK ERROR (not cached, may retry once): {e}")
            if r.status in (301, 302, 303, 307, 308):
                cur = urllib.parse.urljoin(cur, r.headers["Location"]); continue
            try: data = r.read()
            except Exception as e: sys.exit(f"NETWORK ERROR (not cached, may retry once): {e}")
            try: jar.save(ignore_discard=True)
            except OSError: pass
            head = data[:6000].lower()
            captcha = len(data) < 60000 and (b"captcha" in head or b"access denied" in head)
            if r.status in (401, 403, 429) or captcha:
                note_refusal(host, r.status, cur, hard=captcha or r.status == 429)
                sys.exit(f"REFUSED by {host} (status {r.status}{', captcha/denied page' if captcha else ''}). Do not retry.")
            if r.status >= 500:
                with open(errs, "a") as e: e.write("x")
                sys.exit(f"SERVER ERROR {r.status} (not cached, one later retry allowed)")
            clear_strikes(host)
            sha = hashlib.sha256(data).hexdigest()
            ext = (".pdf" if data[:4] == b"%PDF" else ".zip" if data[:2] == b"PK" else
                   ".html" if b"<html" in head or b"<!doctype" in head else ".json" if head.lstrip()[:1] in (b"{", b"[") else ".dat")
            p0, p1 = urllib.parse.urlsplit(url).path, urllib.parse.urlsplit(cur).path
            suspect = (p0.lower().endswith((".pdf", ".zip")) and ext not in (".pdf", ".zip")) or (p1 in ("", "/") and p0 not in ("", "/"))
            path = ROOT / f"sources/{sha[:16]}{ext}"; path.write_bytes(data)
            rec = dict(key=k, url=url, final_url=cur, file=str(path.relative_to(ROOT)), sha256=sha, status=r.status,
                       retrieved_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), company_site=company, suspect=suspect)
            with open(MANIFEST, "a") as m:
                fcntl.flock(m, fcntl.LOCK_EX); m.write(json.dumps(rec) + "\n")
            return dict(rec, cached=False)
        sys.exit("too many redirects")

if __name__ == "__main__":
    a = sys.argv[1:]; company = None
    if "--company" in a:
        i = a.index("--company"); company = a[i + 1]; del a[i:i + 2]
    print(json.dumps(fetch(a[0], company)))
