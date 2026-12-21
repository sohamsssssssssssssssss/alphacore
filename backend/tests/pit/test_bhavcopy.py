from datetime import date, datetime
from pathlib import Path

from experiments.pit import bhavcopy as bc
from experiments.pit.aborts import Reason

from .helpers import HEADER, bhav_zip, line, row, stops

DAY = date(2013, 4, 1)
RAW = Path(__file__).resolve().parents[3] / "data_snapshots" / "pit-universe" / "raw" / "bhavcopy"


def test_parses_equity_series_only():
    rows = bc.parse_bhavcopy(bhav_zip([line(), line("BBB", "BE"), line("CCC", "BZ"), line("DDD", "N1")]), DAY)
    assert [(r.symbol, r.series) for r in rows] == [("AAA", "EQ"), ("BBB", "BE"), ("CCC", "BZ")]
    assert (rows[0].open, rows[0].close, rows[0].prevclose, rows[0].qty) == (99.0, 100.0, 97.0, 1000.0)


def test_schema_wrong_header_aborts():
    stops(Reason.SCHEMA, bc.parse_bhavcopy, bhav_zip([line()], header=HEADER.replace("PREVCLOSE", "PREV")), DAY)


def test_schema_wrong_date_aborts():
    stops(Reason.SCHEMA, bc.parse_bhavcopy, bhav_zip([line(day="02-APR-2013")]), DAY)


def test_schema_bad_number_aborts():
    stops(Reason.SCHEMA, bc.parse_bhavcopy, bhav_zip([line(close="abc")]), DAY)


def test_schema_not_a_zip_aborts():
    stops(Reason.SCHEMA, bc.parse_bhavcopy, b"<html>", DAY)


def test_every_saved_legacy_bhavcopy_matches_the_schema():
    files = sorted(RAW.glob("cm*bhav.csv.zip"))
    assert len(files) > 60
    for path in files:
        day = datetime.strptime(path.name[2:11], "%d%b%Y").date()
        assert len(bc.parse_bhavcopy(path.read_bytes(), day)) > 1000, path.name


def test_valid_observation_and_execution():
    assert bc.valid_observation(row()) and bc.valid_execution(row())
    assert not bc.valid_observation(row(close=0)) and not bc.valid_observation(row(qty=0))
    assert bc.valid_observation(row(open=0)) and not bc.valid_execution(row(open=0))


def chain(isin):
    return {"I1": "S1"}.get(isin)


def test_series_priority_eq_then_be_then_bz():
    eq, be, bz = (row(series=s, close=c, isin="I1") for s, c in (("EQ", 1), ("BE", 2), ("BZ", 3)))
    for rows, want in (([bz, be, eq], eq), ([bz, be], be), ([bz], bz)):
        chosen, problems, _ = bc.select_rows(rows, DAY, chain)
        assert chosen == {"S1": want} and problems == []


def test_bz_row_outside_chain_does_not_count():
    r = row(series="BZ", isin="NEW")
    assert bc.select_rows([r], DAY, chain) == ({}, [], [r])


def test_duplicate_row_in_one_series_is_a_problem():
    chosen, problems, _ = bc.select_rows([row(isin="I1"), row(isin="I1", close=101)], DAY, chain)
    assert chosen == {} and [p.reason for p in problems] == [Reason.DUPLICATE_ROW]
    assert problems[0].symbol == "AAA" and problems[0].on == DAY


def test_two_isins_in_one_series_is_left_ambiguous():
    for rows, of in (([row(isin="I1"), row(isin="I2")], chain),
                     ([row(isin="I1"), row("BBB", isin="I2")], {"I1": "S1", "I2": "S1"}.get)):
        chosen, problems, _ = bc.select_rows(rows, DAY, of)
        assert chosen == {} and {p.reason for p in problems} == {Reason.AMBIGUOUS_RULE}


def test_invalid_priority_row_with_valid_lower_row_is_left_ambiguous():
    chosen, problems, _ = bc.select_rows([row(isin="I1", qty=0), row(series="BE", isin="I1")], DAY, chain)
    assert chosen == {} and [p.reason for p in problems] == [Reason.AMBIGUOUS_RULE]
