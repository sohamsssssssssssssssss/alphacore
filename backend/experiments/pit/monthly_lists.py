"""Official monthly Nifty 500 lists and the list-to-list change log (PIT Amendment 2 §7)."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime

from .aborts import PitAbort, Problem, Reason

ROWS = (495, 505)
CSV_HEADER = ["Date", "Index Name", "Symbol", "Security Name", "Industry", "Close Price", "Index MCap(Rs. Crores)",
              "Weightage(%)"]
COLUMNS = "Symbol Security Name Industry Close Price Index Mcap (Rs. Crores) Weightage (%)"
TITLE = re.compile(r"^Constituents of (CNX|Nifty|NIFTY) 500$")
DATE_LINE = re.compile(r"^[A-Z][a-z]+ \d{1,2}, \d{4}$")
PDF_ROW = re.compile(r"^([A-Z0-9][A-Z0-9&\-]*)\s+(\S.*?)\s+\d[\d,]*\.\d+\s+\d*\.?\d+$")
LTD = re.compile(r"^(.*\b(?:Ltd\b\.?|Limited\b))\s*(.*)$", re.IGNORECASE)
INDEX_FILE = re.compile(r"(?:^|/)(?:cnx500|NIFTY_500)_[A-Z][a-z]{2}\d{4}\.(?:csv|pdf)$")


def _stop(reason, detail):
    return PitAbort([Problem(reason, detail)])


def name_key(name):
    """Case, punctuation and Ltd/Limited normalised (A3 §10)."""
    plain = re.sub(r"[^a-z0-9]+", " ", re.sub(r"[.\u2019']", "", name.lower()))
    return " ".join("limited" if word == "ltd" else word for word in plain.split())


def split_names(rests):
    """
    (names, unsplit) from PDF 'Company Name INDUSTRY' text. A name ends at Ltd/Limited; other rows lose the
    longest industry seen after Ltd in the same file. What still cannot be split is returned whole.
    """
    hits = [LTD.match(r) for r in rests]
    industries = sorted({h.group(2) for h in hits if h and h.group(2)}, key=len, reverse=True)
    names, unsplit = [], []
    for rest, hit in zip(rests, hits):
        industry = next((i for i in industries if rest.endswith(" " + i)), None)
        if hit:
            names.append(hit.group(1))
        elif industry:
            names.append(rest[:-len(industry)].rstrip())
        else:
            unsplit.append(rest)
    return frozenset(names), frozenset(unsplit)


def _build(as_of, symbols, names=frozenset(), unsplit=frozenset(), named=frozenset()):
    if len(symbols) != len(set(symbols)):
        raise _stop(Reason.LIST_SCHEMA, f"list {as_of}: repeated symbol")
    if not ROWS[0] <= len(symbols) <= ROWS[1]:
        raise _stop(Reason.LIST_ROW_COUNT, f"list {as_of}: {len(symbols)} rows")
    return MonthlyList(as_of, frozenset(symbols), names, unsplit, named)


@dataclass(frozen=True)
class MonthlyList:
    as_of: date
    symbols: frozenset
    names: frozenset = frozenset()
    unsplit_names: frozenset = frozenset()  # PDF "name industry" text that could not be split
    named: frozenset = frozenset()          # (symbol, company name), where the name could be read


@dataclass(frozen=True)
class Notice:
    effective: date
    notice_date: date
    added: frozenset
    removed: frozenset
    source: str


def parse_csv(text):
    table = [r for r in csv.reader(io.StringIO(text.lstrip("\ufeff"))) if r]
    if not table or table[0] != CSV_HEADER or any(len(r) != len(CSV_HEADER) for r in table):
        raise _stop(Reason.LIST_SCHEMA, "CSV header or row width")
    dates = {r[0] for r in table[1:]}
    if len(dates) != 1 or any(r[1] not in ("CNX 500", "Nifty 500", "NIFTY 500") for r in table[1:]):
        raise _stop(Reason.LIST_SCHEMA, "CSV date or index name")
    try:
        as_of = datetime.strptime(dates.pop(), "%d-%m-%Y").date()
    except ValueError as exc:
        raise _stop(Reason.LIST_SCHEMA, f"CSV date: {exc}") from exc
    return _build(as_of, [r[2].strip() for r in table[1:]], frozenset(r[3].strip() for r in table[1:]),
                  named=frozenset((r[2].strip(), r[3].strip()) for r in table[1:]))


def parse_pdf_lines(lines):
    """Every line must be a row or known boilerplate, so a garbled row cannot vanish inside 495-505."""
    symbols, rests, dates, titled, disclaimer = [], [], set(), False, False
    for raw in lines:
        line = raw.strip()
        row = PDF_ROW.match(line)
        if disclaimer:
            if row:
                raise _stop(Reason.LIST_SCHEMA, f"row after disclaimer: {line}")
        elif row:
            symbols.append(row.group(1))
            rests.append(row.group(2))
        elif TITLE.match(line):
            titled = True
        elif DATE_LINE.match(line):
            dates.add(line)
        elif line.startswith("Disclaimer:"):
            disclaimer = True
        elif line and line != COLUMNS and not line.isdigit():
            raise _stop(Reason.LIST_SCHEMA, f"unrecognised line: {line}")
    if not titled or len(dates) != 1:
        raise _stop(Reason.LIST_SCHEMA, f"title found: {titled}; date lines: {sorted(dates)}")
    names, unsplit = split_names(rests)
    named = frozenset((s, n) for s, rest in zip(symbols, rests) for n in names
                      if rest == n or rest.startswith(n + " "))
    return _build(datetime.strptime(dates.pop(), "%B %d, %Y").date(), symbols, names, unsplit, named)


def read_zip(path, year, month, data=None):
    """The CNX/Nifty 500 file of one indices_data<Mon><YYYY>.zip."""
    if data is None and not path.is_file():
        raise _stop(Reason.LIST_MISSING, f"{path.name} not found")
    try:
        with zipfile.ZipFile(path if data is None else io.BytesIO(data)) as z:
            names = [n for n in z.namelist() if INDEX_FILE.search(n)]
            data = z.read(names[0]) if len(names) == 1 else None
        if data is None:
            raise _stop(Reason.LIST_MISSING, f"{path.name}: {len(names)} Nifty 500 files")
        if names[0].endswith(".csv"):
            result = parse_csv(data.decode("utf-8-sig"))
        else:
            import pypdf  # only the PDF months need it

            pages = pypdf.PdfReader(io.BytesIO(data)).pages
            result = parse_pdf_lines([ln for p in pages for ln in p.extract_text().splitlines()])
    except PitAbort:
        raise
    except Exception as exc:  # pypdf raises many types; any of them means unreadable
        raise _stop(Reason.LIST_UNREADABLE, f"{path.name}: {exc!r}") from exc
    if (result.as_of.year, result.as_of.month) != (year, month):
        raise _stop(Reason.LIST_SCHEMA, f"{path.name}: dated {result.as_of}, expected {year}-{month:02d}")
    return result


def change_log(prev, cur, symbol_changes, notices):
    """The list is authoritative: differences are logged, never aborted on."""
    removed, added, renamed = set(prev.symbols - cur.symbols), set(cur.symbols - prev.symbols), []
    for c in sorted(symbol_changes, key=lambda c: c.effective):
        if prev.as_of < c.effective <= cur.as_of and c.old in removed and c.new in added:
            renamed.append((c.old, c.new))
            removed.remove(c.old)
            added.remove(c.new)
    window = [n for n in notices if prev.as_of < n.effective <= cur.as_of]
    said_added = set().union(*(n.added for n in window)) if window else set()
    said_removed = set().union(*(n.removed for n in window)) if window else set()
    unexplained = sorted((added - said_added) | (removed - said_removed))
    disagreements = sorted(
        [(s, "added", n.source) for n in window for s in n.added - added]
        + [(s, "removed", n.source) for n in window for s in n.removed - removed])
    return {"month": (cur.as_of.year, cur.as_of.month), "added": sorted(added), "removed": sorted(removed),
            "renamed": renamed, "unexplained": unexplained, "unexplained_count": len(unexplained),
            "disagreements": disagreements,
            "notices": [(n.source, n.notice_date, n.effective) for n in window]}


