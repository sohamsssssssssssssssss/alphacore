from datetime import date
from pathlib import Path

import pytest

from experiments.pit import monthly_lists as ml
from experiments.pit.aborts import Reason
from experiments.pit.identity import SymbolChange

from .helpers import stops

RAW = Path(__file__).resolve().parents[3] / "data_snapshots" / "pit-universe" / "raw"
CSV_HEAD = "Date,Index Name,Symbol,Security Name,Industry,Close Price,Index MCap(Rs. Crores),Weightage(%)"


def csv_text(n, head=CSV_HEAD):
    return "\n".join([head] + [f"18-04-2013,CNX 500,S{i},Name,IND,10.0,1.0,0.1" for i in range(n)])


def pdf_lines(n, extra=()):
    return ["Symbol Security Name Industry Close Price Index Mcap (Rs. Crores) Weightage (%)",
            "Constituents of NIFTY 500", "September 29, 2017",
            *[f"S{i} Name Ltd. SERVICES 14301.40 0.074028" for i in range(n)], *extra, "1",
            "Disclaimer: All information is for reference only.", "professional advice."]


def test_csv_and_pdf_parse():
    a = ml.parse_csv(csv_text(500))
    assert a.as_of == date(2013, 4, 18) and len(a.symbols) == 500
    b = ml.parse_pdf_lines(pdf_lines(501))
    assert b.as_of == date(2017, 9, 29) and len(b.symbols) == 501


@pytest.mark.parametrize("n,ok", [(494, False), (495, True), (505, True), (506, False)])
def test_row_count_bounds(n, ok):
    for parse, data in ((ml.parse_csv, csv_text(n)), (ml.parse_pdf_lines, pdf_lines(n))):
        if ok:
            assert len(parse(data).symbols) == n
        else:
            stops(Reason.LIST_ROW_COUNT, parse, data)


def test_csv_schema_aborts():
    stops(Reason.LIST_SCHEMA, ml.parse_csv, csv_text(500, CSV_HEAD.replace("Symbol", "Ticker")))
    stops(Reason.LIST_SCHEMA, ml.parse_csv, csv_text(500) + "\n18-04-2013,CNX 500,S1,Name,IND,10.0,1.0,0.1")


def test_pdf_unrecognised_line_aborts_rather_than_dropping_a_row():
    stops(Reason.LIST_SCHEMA, ml.parse_pdf_lines, pdf_lines(500, extra=["BROKEN Name wraps onto"]))


def test_pdf_missing_date_or_title_aborts():
    for skip in (1, 2):
        stops(Reason.LIST_SCHEMA, ml.parse_pdf_lines, [l for i, l in enumerate(pdf_lines(500)) if i != skip])


def test_missing_and_unreadable_files_abort(tmp_path):
    stops(Reason.LIST_MISSING, ml.read_zip, tmp_path / "indices_dataMay2013.zip", 2013, 5)
    bad = tmp_path / "indices_dataJun2013.zip"
    bad.write_text("<html>")
    stops(Reason.LIST_UNREADABLE, ml.read_zip, bad, 2013, 6)
    stops(Reason.LIST_MISSING, ml.read_zip, RAW / "indices_dataApr2022.zip", 2022, 4)  # no Nifty 500 inside


def test_wrong_month_aborts():
    stops(Reason.LIST_SCHEMA, ml.read_zip, RAW / "indices_dataApr2013.zip", 2013, 5)


@pytest.mark.parametrize("name,y,m,n", [("Apr2013", 2013, 4, 500), ("May2013", 2013, 5, 500), ("Aug2017", 2017, 8, 501),
                                        ("Sep2017", 2017, 9, 501), ("Feb2022", 2022, 2, 501), ("Mar2022", 2022, 3, 501)])
def test_saved_samples_parse(name, y, m, n):
    got = ml.read_zip(RAW / f"indices_data{name}.zip", y, m)
    assert len(got.symbols) == n and (got.as_of.year, got.as_of.month) == (y, m)


def lst(d, *symbols):
    return ml.MonthlyList(d, frozenset(symbols))


def test_change_log_renames_notices_unexplained_and_disagreements():
    prev = lst(date(2017, 8, 31), "KEEP", "OLD", "OUT", "GONE")
    cur = lst(date(2017, 9, 29), "KEEP", "NEW", "IN", "SURPRISE")
    changes = [SymbolChange("OLD", "NEW", date(2017, 9, 18))]
    notice = ml.Notice(date(2017, 9, 29), date(2017, 8, 28), frozenset({"IN", "NEVER"}), frozenset({"OUT"}), "url")
    log = ml.change_log(prev, cur, changes, [notice])
    assert log["renamed"] == [("OLD", "NEW")]
    assert log["added"] == ["IN", "SURPRISE"] and log["removed"] == ["GONE", "OUT"]
    assert log["unexplained"] == ["GONE", "SURPRISE"]
    assert log["disagreements"] == [("NEVER", "added", "url")]
    assert log["month"] == (2017, 9) and log["unexplained_count"] == 2


def test_notice_outside_the_window_does_not_explain_a_change():
    notice = ml.Notice(date(2017, 8, 31), date(2017, 8, 1), frozenset({"IN"}), frozenset(), "url")
    log = ml.change_log(lst(date(2017, 8, 31)), lst(date(2017, 9, 29), "IN"), [], [notice])
    assert log["unexplained"] == ["IN"] and log["disagreements"] == []
