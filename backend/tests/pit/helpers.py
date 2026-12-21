"""Synthetic builders only. No market data."""
import io
import zipfile
from datetime import date, timedelta

import pytest

from experiments.pit.aborts import PitAbort, PitError
from experiments.pit.bhavcopy import Row


def weekdays(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def row(symbol="AAA", series="EQ", open=100.0, close=100.0, prevclose=100.0, qty=1000.0, isin="INE000A01011"):
    return Row(symbol, series, open, close, prevclose, qty, isin)


HEADER = "SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,"


def bhav_zip(lines, header=HEADER) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("cm.csv", "\n".join([header, *lines]) + "\n")
    return buf.getvalue()


def line(symbol="AAA", series="EQ", day="01-APR-2013", isin="INE000A01011", close="100"):
    return f"{symbol},{series},99,101,98,{close},100,97,1000,100000,{day},5,{isin},"


def one(reason, fn, *args, **kwargs):
    """The call raises a per-security PitError with this reason."""
    with pytest.raises(PitError) as e:
        fn(*args, **kwargs)
    assert e.value.problem.reason == reason
    return e.value.problem


def stops(reason, fn, *args, **kwargs):
    """The call raises a run-stopping PitAbort with this reason."""
    with pytest.raises(PitAbort) as e:
        fn(*args, **kwargs)
    assert [p.reason for p in e.value.problems] == [reason]
    return e.value.problems[0]
