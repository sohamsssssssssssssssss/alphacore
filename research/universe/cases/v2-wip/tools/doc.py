#!/usr/bin/env python3
"""Text of a cached document, page by page. OCR (one at a time, one core) when a PDF page has no text.
usage: tools/venv/bin/python -I tools/doc.py sources/FILE [--pages 1-5] [--grep REGEX]"""
import fcntl, hashlib, html, io, os, pathlib, re, subprocess, sys, zipfile
import pypdfium2 as pdfium
ROOT = pathlib.Path(__file__).resolve().parent.parent

def ocr_bytes(img):
    with open(ROOT / "locks/ocr", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        p = subprocess.run(["nice", "-n", "15", "tesseract", "stdin", "stdout"], input=img,
                           capture_output=True, env=dict(os.environ, OMP_THREAD_LIMIT="1"))
        return p.stdout.decode("utf-8", "replace")

def ocr(page):
    buf = io.BytesIO(); page.render(scale=2.5).to_pil().save(buf, "PNG")
    return ocr_bytes(buf.getvalue())

def pages(data, prefix=""):
    """yield (label, thunk) so only requested pages are extracted / OCRed. Labels: "3", or "inner.pdf#3" in a zip."""
    if data[:4] == b"%PDF":
        d = pdfium.PdfDocument(data)
        def get(i):
            t = d[i].get_textpage().get_text_range()
            return "[OCR]\n" + ocr(d[i]) if len(t.strip()) < 40 else t
        for i in range(len(d)): yield f"{prefix}{i+1}", (lambda i=i: get(i))
    elif data[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(data))
        for name in z.namelist():
            if not name.endswith("/"): yield from pages(z.read(name), prefix + name + "#")
    elif data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n":   # scanned notice as an image
        yield prefix + "1", (lambda: "[OCR]\n" + ocr_bytes(data))
    else:
        t = data.decode("utf-8", "replace")
        if "<html" in t[:3000].lower() or "<!doctype" in t[:200].lower():
            t = re.sub(r"<(script|style).*?</\1>", " ", t, flags=re.S | re.I)
            t = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"</(tr|p|div|li)>|<br[^>]*>", "\n", t)))
            t = re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r\xa0]+", " ", t))
        yield prefix + "1", (lambda: t)

def wanted(label, want):
    return not want or int(label.rsplit("#", 1)[-1]) in want

def text(path, want=None):
    """{page label: text}, cached per page so an interrupted OCR run resumes"""
    path = pathlib.Path(path); out = {}
    cache = ROOT / "locks/text" / path.name; cache.mkdir(parents=True, exist_ok=True)
    for label, get in pages(path.read_bytes()):
        if not wanted(label, want): continue
        c = cache / hashlib.sha1(label.encode()).hexdigest()
        if not c.exists(): c.write_text(get())
        out[label] = c.read_text()
    return out

def png(path, n):
    """render page n of a PDF (or of each PDF in a zip) so a reader can check OCR by eye"""
    path = pathlib.Path(path); data = path.read_bytes(); items = [("", data)]
    if data[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(data)); items = [(f"-{i}", z.read(x)) for i, x in enumerate(z.namelist()) if x.lower().endswith(".pdf")]
    for tag, d in items:
        doc = pdfium.PdfDocument(d)
        if n <= len(doc):
            out = ROOT / f"locks/png/{path.stem}{tag}-p{n}.png"; out.parent.mkdir(exist_ok=True)
            doc[n-1].render(scale=1.6).to_pil().save(out); print(out)

if __name__ == "__main__":
    a = sys.argv[1:]; want = grep = None
    if "--png" in a:
        i = a.index("--png"); n = int(a[i + 1]); del a[i:i + 2]; png(ROOT / a[0], n); sys.exit()
    if "--pages" in a:
        i = a.index("--pages"); lo, _, hi = a[i + 1].partition("-"); want = set(range(int(lo), int(hi or lo) + 1)); del a[i:i + 2]
    if "--grep" in a:
        i = a.index("--grep"); grep = re.compile(a[i + 1], re.I); del a[i:i + 2]
    for n, t in text(ROOT / a[0], want).items():
        if grep:
            L = t.splitlines()
            for i, l in enumerate(L):
                if grep.search(l): print(f"p{n}: " + " | ".join(L[max(0, i - 1):i + 3])[:400])
        else: print(f"===== page {n} =====\n{t}")
