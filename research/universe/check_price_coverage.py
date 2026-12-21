"""Read the saved feasibility inputs and emit one CSV row per name-month.

Run with Python 3.11 and pypdf from any directory. No networking or trading code.
"""

import csv
import json
import math
import re
import sys
from collections import defaultdict
from datetime import date, datetime
from io import TextIOWrapper
from zoneinfo import ZoneInfo
from zipfile import ZipFile

from check_sample import RAW, monthly_list, notice_changes, symbol_changes

IST = ZoneInfo("Asia/Kolkata")
SERIES = ("EQ", "BE", "BZ")
# Listing circular CML52890 documents RUCHI → PATANJALI after the audit window.
YAHOO_ALIASES = {"RUCHISOYA": ("PATANJALI", "RUCHI")}


def month_after(start, offset):
    year, month = divmod(start.year * 12 + start.month - 1 + offset, 12)
    return date(year, month + 1, 1)


def exit_set():
    sep, _ = notice_changes("28082017", "NIFTY 500 Index")
    early, _ = notice_changes("29082017", "NIFTY 500 Index")
    mar, incoming = notice_changes("24022022_1", "NIFTY 500")
    feb_list = set(monthly_list("Feb2022")[1])
    mar_list = set(monthly_list("Mar2022")[1])
    assert feb_list - mar_list == mar | {"CADILAHC"}
    assert mar_list - feb_list == incoming | {"ZYDUSLIFE"}
    aug_list = set(monthly_list("Aug2017")[1])
    sep_list = set(monthly_list("Sep2017")[1])
    assert aug_list - sep_list == sep | {"RDEL"}
    assert early == {"RELCAPITAL"}
    assert set(monthly_list("Apr2013")[1]) == set(monthly_list("May2013")[1])

    exits = {symbol: date(2017, 9, 29) for symbol in sep}
    exits["RELCAPITAL"] = date(2017, 9, 5)
    exits.update(dict.fromkeys(mar, date(2022, 3, 31)))
    # Ten former members with dated index exclusions and later NSE delistings.
    exits["KSOILS"] = date(2013, 6, 21)
    exits["FKONCO"] = date(2013, 11, 18)
    for symbol in ("DRDATSONS", "ESSAROIL", "INNOIND", "SHREEASHTA", "TULIP", "UBHOLDINGS"):
        exits[symbol] = date(2014, 3, 28)
    for symbol in ("DHFL", "LAKSHVILAS"):
        exits[symbol] = date(2020, 6, 26)
    assert len(sep) == 25 and len(mar) == 32 and len(exits) == 67
    return exits


def bhavcopy():
    samples = {}
    for path in sorted((RAW / "bhavcopy").glob("cm*bhav.csv.zip")):
        day = datetime.strptime(path.name[2:11], "%d%b%Y").date()
        month = day.replace(day=1)
        if month in samples and day >= samples[month][0]:
            continue
        rows = {}
        with ZipFile(path) as archive, archive.open(path.stem) as source:
            for row in csv.DictReader(TextIOWrapper(source, encoding="utf-8-sig")):
                if row["SERIES"] in SERIES and float(row["TOTTRDQTY"]) > 0 and float(row["CLOSE"]) > 0:
                    assert datetime.strptime(row["TIMESTAMP"], "%d-%b-%Y").date() == day
                    rows[row["SYMBOL"], row["SERIES"]] = row
        samples[month] = (day, rows)
    return samples


def alias_history(symbol, changes):
    aliases = [(date.min, symbol)]
    while symbol in changes:
        symbol, effective = changes[symbol]
        day = datetime.strptime(effective, "%d-%b-%Y").date()
        assert day > aliases[-1][0]
        aliases.append((day, symbol))
    return aliases


def yahoo_bars(symbol, aliases):
    # Yahoo generally stocks historical bars under its latest ticker. A fallback
    # can only use an official alias for the same security, never an acquirer.
    candidates = (*YAHOO_ALIASES.get(symbol, ()), *(alias for _, alias in reversed(aliases)))
    for ticker in candidates:
        path = RAW / "yahoo" / f"{ticker}.NS.json"
        if not path.exists():
            continue
        results = json.loads(path.read_bytes())["chart"]["result"] or []
        if not results:
            continue
        result = results[0]
        if result["meta"]["symbol"] != ticker + ".NS":
            continue
        dates = [datetime.fromtimestamp(timestamp, IST).date() for timestamp in result.get("timestamp", [])]
        indicators = result["indicators"]
        adjusted = (indicators.get("adjclose") or [{}])[0].get("adjclose", [])
        quote = (indicators.get("quote") or [{}])[0]
        quoted = quote.get("close", [])
        volumes = quote.get("volume", [])
        if not (len(dates) == len(adjusted) == len(quoted) == len(volumes)):
            continue
        bars = {day: (adj, close, volume)
                for day, adj, close, volume in zip(dates, adjusted, quoted, volumes)
                if adj is not None and adj > 0 and math.isfinite(adj)}
        if bars:
            return ticker + ".NS", bars
    return "", {}


def main():
    samples = bhavcopy()
    changes = symbol_changes()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("symbol_at_exit", "exit_date", "month", "nse_sample_date", "nse_symbol", "nse_series",
                     "nse_isin", "nse_close", "yahoo_ticker", "yahoo_price_days_in_month", "yahoo_adjusted_close",
                     "yahoo_quoted_close", "yahoo_volume", "adjusted_close_within_1pct"))
    for symbol, exit_date in sorted(exit_set().items(), key=lambda item: (item[1], item[0])):
        aliases = alias_history(symbol, changes)
        ticker, yahoo = yahoo_bars(symbol, aliases)
        days_by_month = defaultdict(int)
        for day in yahoo:
            days_by_month[day.replace(day=1)] += 1
        for offset in range(1, 14):
            month = month_after(exit_date, offset)
            day, rows = samples.get(month, (None, {}))
            alias = next(alias for effective, alias in reversed(aliases) if effective <= (day or month))
            row = next((rows[(alias, series)] for series in SERIES if (alias, series) in rows), {})
            nse_close = row.get("CLOSE")
            adjusted, quoted, volume = yahoo.get(day, (None, None, None))
            within = ""
            if nse_close is not None and adjusted is not None:
                within = "YES" if abs(adjusted / float(nse_close) - 1) <= 0.01 else "NO"
            writer.writerow((symbol, exit_date, month.strftime("%Y-%m"), day or "MISSING", alias,
                             row.get("SERIES", ""), row.get("ISIN", ""), nse_close or "MISSING", ticker,
                             days_by_month[month] or "MISSING", adjusted if adjusted is not None else "MISSING",
                             quoted if quoted is not None else "MISSING",
                             volume if volume is not None else "MISSING", within))


if __name__ == "__main__":
    main()
