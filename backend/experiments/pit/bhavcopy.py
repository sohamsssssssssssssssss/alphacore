"""Legacy CM bhavcopy parser and row selection (PIT Amendment 2 §2)."""
from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import date

from .aborts import PitAbort, Problem, Reason

SERIES = ("EQ", "BE", "BZ")  # priority order
HEADER = ["SYMBOL", "SERIES", "OPEN", "HIGH", "LOW", "CLOSE", "LAST", "PREVCLOSE", "TOTTRDQTY", "TOTTRDVAL",
          "TIMESTAMP", "TOTALTRADES", "ISIN", ""]


@dataclass(frozen=True)
class Row:
    symbol: str
    series: str
    open: float
    close: float
    prevclose: float
    qty: float
    isin: str


def parse_bhavcopy(data, day):
    """EQ/BE/BZ rows of one zipped bhavcopy. Any schema fault stops the run."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            (name,) = z.namelist()
            table = list(csv.reader(io.StringIO(z.read(name).decode("ascii"))))
        if table[0] != HEADER:
            raise ValueError(f"header {table[0]}")
        stamp, rows = day.strftime("%d-%b-%Y").upper(), []
        for cells in table[1:]:
            if len(cells) != len(HEADER):
                raise ValueError(f"row width {len(cells)}")
            f = dict(zip(HEADER, cells))
            if f["TIMESTAMP"].upper() != stamp:
                raise ValueError(f"row dated {f['TIMESTAMP']}")
            if f["SERIES"] not in SERIES:
                continue
            numbers = [float(f[k]) for k in ("OPEN", "CLOSE", "PREVCLOSE", "TOTTRDQTY")]
            if not all(0 <= x < float("inf") for x in numbers) or not f["SYMBOL"] or not f["ISIN"]:
                raise ValueError(f"bad value in {f['SYMBOL']}")
            rows.append(Row(f["SYMBOL"], f["SERIES"], *numbers, f["ISIN"]))
    except (ValueError, IndexError, zipfile.BadZipFile) as exc:
        raise PitAbort([Problem(Reason.SCHEMA, f"bhavcopy {day}: {exc}", on=day)]) from exc
    return rows


def valid_observation(row):
    return row.close > 0 and row.qty > 0


def valid_execution(row):
    return valid_observation(row) and row.open > 0


def select_rows(rows, day, security_of):
    """
    One row per security. security_of maps an ISIN to its chain id, or None.
    Returns (chosen, problems, ignored); a security with a problem gets no row.
    """
    by_security, by_symbol_series, ignored = {}, {}, []
    for r in rows:
        security = security_of(r.isin)
        if security is None and r.series == "BZ":
            ignored.append(r)  # A2 §2: a BZ row counts only if its ISIN is already in a chain
            continue
        security = security or r.isin
        by_security.setdefault(security, []).append(r)
        by_symbol_series.setdefault((r.symbol, r.series), set()).add(security)

    problems, bad = [], set()

    def flag(reason, detail, security, symbol):
        bad.add(security)
        problems.append(Problem(reason, detail, symbol, day))

    for (symbol, series), securities in by_symbol_series.items():
        if len(securities) > 1:
            for security in securities:
                flag(Reason.AMBIGUOUS_RULE, f"two securities share symbol and series {series}", security, symbol)
    chosen = {}
    for security, group in by_security.items():
        for series in SERIES:
            same = [r for r in group if r.series == series]
            if len(same) > 1:
                if len({r.isin for r in same}) == 1:
                    flag(Reason.DUPLICATE_ROW, f"two {series} rows", security, same[0].symbol)
                else:
                    flag(Reason.AMBIGUOUS_RULE, f"two ISINs of one chain in {series}", security, same[0].symbol)
        ranked = sorted(group, key=lambda r: SERIES.index(r.series))
        if not valid_observation(ranked[0]) and any(valid_observation(r) for r in ranked[1:]):
            flag(Reason.AMBIGUOUS_RULE, "priority-series row is invalid but a lower series is valid",
                 security, ranked[0].symbol)
        if security not in bad:
            chosen[security] = ranked[0]
    return chosen, problems, ignored


