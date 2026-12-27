"""Writes a small synthetic archive to disk in the loader's layout. No market data."""
import hashlib
import io
import json
import zipfile
from datetime import date, timedelta

from experiments.pit.bhavcopy import HEADER
from experiments.pit.loader import Window

WINDOW = Window(date(2012, 4, 2), date(2013, 12, 31), (2013, 4), (2013, 8))
DAYS = [d for d in (WINDOW.start + timedelta(i) for i in range((WINDOW.end - WINDOW.start).days + 1))
        if d.weekday() < 5]
NAMES = [f"N{i:02d}" for i in range(60)]
FILLER = [f"Z{i:03d}" for i in range(440)]  # on the lists, never traded: listed, not aborting
MONTHS = [(2013, m) for m in range(4, 9)]


def price(i, day_index):
    """A steady, name-specific drift so signals differ."""
    return round(100 * (1 + (i + 1) * 0.00002) ** day_index, 4)


def closes(names=NAMES, days=DAYS):
    return {n: {d: price(i, j) for j, d in enumerate(days)} for i, n in enumerate(names)}


def _zip(name, text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, text)
    return buf.getvalue()


def bhavcopy(day, series, no_open=(), isins=None, codes=None):
    """series: {symbol: {day: close}}; PREVCLOSE is the previous raw close."""
    lines = [",".join(HEADER)]
    for symbol, by_day in series.items():
        if day in by_day:
            earlier = [d for d in by_day if d < day]
            prev = by_day[max(earlier)] if earlier else by_day[day]
            c = by_day[day]
            o = 0 if (symbol, day) in no_open else c
            lines.append(f"{symbol},{(codes or {}).get(symbol, 'EQ')},{o},{c},{c},{c},{c},{prev},1000000,0,{day:%d-%b-%Y},1,{(isins or {}).get(symbol, 'INE' + symbol)},")
    return _zip("cm.csv", "\n".join(lines) + "\n")


def monthly_list(day, symbols):
    lines = ["Date,Index Name,Symbol,Security Name,Industry,Close Price,Index MCap(Rs. Crores),Weightage(%)"]
    lines += [f"{day:%d-%m-%Y},CNX 500,{s},{s} Company Ltd.,X,1,1,1" for s in symbols]
    return _zip(f"cnx500_{day:%b%Y}.csv", "\n".join(lines) + "\n")


def export(rows):
    head = ('"SYMBOL","COMPANY NAME","SERIES","PURPOSE","FACE VALUE","EX-DATE","RECORD DATE",'
            '"BOOK CLOSURE START DATE","BOOK CLOSURE END DATE"')
    return "\n".join([head] + [f'"{s}","{(company or [f"{s} Company Ltd."])[0]}","EQ","{p}","10","{d:%d-%b-%Y}","-","-","-"'
                               for s, p, d, *company in rows]) + "\n"


def write_archive(root, series=None, days=DAYS, lists=None, export_rows=(), terms=None, no_open=(), isins=None, changes="",
                  list_days=None, codes=None):
    series = series or closes()
    files = {}
    for day in days:
        files[f"bhavcopy/cm{day:%d%b%Y}bhav.csv.zip".replace(day.strftime("%b"), day.strftime("%b").upper())] = (
            bhavcopy(day, series, no_open, isins, *([codes] if codes else [])))
    for y, m in MONTHS:
        last = max(d for d in days if (d.year, d.month) == (y, m))
        dated = (list_days or {}).get((y, m), last)
        files[f"lists/indices_data{last:%b%Y}.zip"] = monthly_list(dated, lists[(y, m)] if lists else NAMES + FILLER)
    files["actions/nse.csv"] = export(export_rows).encode()
    files["symbolchange.csv"] = ("NAME,OLD,NEW,DATE\n" + changes).encode()
    for name in ("actions", "cessations", "notices", "isin_links", "reviews", "confirmations", "open_cases"):
        records = (terms or {}).get(name, [])
        files[f"terms/{name}.jsonl"] = "".join(json.dumps(r) + "\n" for r in records).encode()
    files["terms/holidays.json"] = b"{}"
    entries = []
    for path, data in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
        entry = {"path": path, "sha256": hashlib.sha256(data).hexdigest()}
        if path.startswith("actions/"):
            entry.update({"from": "2012-04-01", "to": "2023-03-31", "retrieved": "2023-03-31"})
        entries.append(entry)
    (root / "MANIFEST.json").write_text(json.dumps({"files": entries}))
    return root


def universe_file(root, names):
    path = root / "universe.txt"
    path.write_text("# synthetic\n" + "\n".join(names) + "\n")
    return path
