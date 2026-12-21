from datetime import date

from experiments.pit import sessions as se
from experiments.pit.aborts import Reason

from .helpers import stops

MON, TUE, WED, SAT = date(2013, 4, 1), date(2013, 4, 2), date(2013, 4, 3), date(2013, 4, 6)


def test_session_is_a_weekday_with_a_file():
    assert se.build_sessions({MON, WED, SAT}, {TUE: "circular"}, MON, SAT - (SAT - date(2013, 4, 3))) == [MON, WED]


def test_weekend_file_is_not_a_session():
    days = {date(2013, 4, d) for d in (1, 2, 3, 4, 5, 6)}
    assert SAT not in se.build_sessions(days, {}, MON, SAT)


def test_weekday_without_file_or_circular_aborts():
    stops(Reason.MISSING_FILE, se.build_sessions, {MON, WED}, {}, MON, WED)
    stops(Reason.MISSING_FILE, se.build_sessions, {MON, WED}, {TUE: ""}, MON, WED)


def test_appending_later_data_does_not_change_earlier_sessions():
    early = se.build_sessions({MON, TUE}, {}, MON, TUE)
    assert se.build_sessions({MON, TUE, WED}, {}, MON, WED)[:2] == early


def test_low_coverage_aborts_unless_officially_explained():
    closes = {"A": {MON, TUE, WED}, "B": {MON, WED}, "C": {MON, WED}}
    stops(Reason.LOW_COVERAGE, se.check_coverage, closes, [MON, TUE, WED], set())
    se.check_coverage(closes, [MON, TUE, WED], {TUE})
    se.check_coverage({"A": {MON, TUE}, "B": {MON}}, [MON, TUE], set())  # B no longer listed on TUE
