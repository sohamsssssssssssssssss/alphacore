"""Offline check of cited pages. Run with PyMuPDF installed and pass the case-docs directory."""
import argparse
import hashlib
import io
import json
import re
import unicodedata
import zipfile
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path


def normalize(text):
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"(?<=[^\W\d_])[-\u00ad][ \t]*\r?\n\s*(?=[^\W\d_])", "", text)
    return " ".join(text.split())


def matches(text, quote):
    text = normalize(text)
    pos = 0
    pieces = [normalize(s) for s in quote.split("...") if s.strip()]
    for piece in pieces:
        left = r"(?<!\w)" if piece[0].isalnum() else ""
        right = r"(?!\w)" if piece[-1].isalnum() else ""
        if piece[0].isdigit():
            left += r"(?<![+−.-])(?<!\d,)"
        if piece[-1].isdigit():
            right += r"(?![.,]\d)"
        found = re.compile(left + re.escape(piece) + right).search(text, pos)
        if not found:
            return False
        pos = found.end()
    return bool(pieces)


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = False
        self.words = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.words.append(data)


def page_text(data, label):
    if data.startswith(b"PK"):
        member, sep, page = label.partition("#")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            if not sep and len(names) == 1:
                member, page = names[0], label
            elif member not in names and member.startswith("p"):
                member = member[1:]
            if not page or names.count(member) != 1:
                raise ValueError("ambiguous or missing member")
            return page_text(z.read(member), page)
    match = re.fullmatch(r"(?:page |p)?([1-9]\d*)", label)
    if not match:
        raise ValueError("missing or invalid page")
    n = int(match[1])
    if data.startswith(b"%PDF"):
        import pymupdf
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            return doc[n-1].get_text()
    if n != 1:
        raise ValueError("invalid page")
    if data.startswith((b"\xff\xd8", b"\x89PNG")):
        return ""
    encoding = "cp1252" if b"charset=windows-1252" in data[:3000].lower() else "utf-8-sig"
    text = data.decode(encoding)
    if re.search(r"<(?:html|!doctype html|p\b)", text[:3000], re.I) and not text.lstrip().startswith(("[", "{")):
        parser = VisibleText()
        parser.feed(text)
        parser.close()
        return " ".join(parser.words)
    return text


def quotes(obj, path):
    if isinstance(obj, dict):
        if obj.get("quote"):
            yield path, obj
        for k, v in obj.items():
            yield from quotes(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from quotes(v, f"{path}[{i}]")


def verify(cases, root):
    @lru_cache(maxsize=128)
    def read(name, digest, page):
        if not name or not digest or ".." in Path(name).parts or Path(name).is_absolute():
            return None, "missing file or hash"
        path = root / name
        if any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file():
            return None, "missing file"
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            return None, "wrong hash"
        try:
            return page_text(data, page), ""
        except (ValueError, IndexError, zipfile.BadZipFile) as exc:
            return None, str(exc)

    missing = []
    for case in cases:
        for path, fact in quotes(case, case["id"]):
            text, reason = read(fact.get("file"), fact.get("sha256"), str(fact.get("page")))
            ok = text is not None and matches(text, fact["quote"])
            if ok:
                fact["verified_by"] = "text"
            else:
                fact.pop("verified_by", None)
                missing.append((path, reason or "review page"))
            fact["quote_verified"] = ok
    return missing


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cases = json.loads(Path(__file__).with_name("cases.json").read_bytes())
    for path, reason in verify(cases, args.root.resolve()):
        print(path, reason, sep="\t")
    args.out.write_text(json.dumps(cases, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
