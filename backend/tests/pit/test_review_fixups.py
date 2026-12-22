"""Gaps in the review fixes themselves: symbol holders and the resumed-reduction row."""
from datetime import date

import pytest

from experiments.pit import actions as ac
from experiments.pit import identity as idn
from experiments.pit import loader

from .test_review_r1 import CASH_REDUCTION, DAYS, closes, phase_one

E1, E2, E3 = date(2014, 1, 6), date(2015, 1, 5), date(2016, 1, 4)


def changes(*rows):
    return idn.SymbolChanges(idn.SymbolChange(*r) for r in rows)


def index(obs, ch):
    chains = idn.Chains({isin: isin for _, _, isin in obs}, [])
    return loader.SymbolIndex(obs, chains, ch)


def test_an_old_holder_is_not_carried_along_by_the_new_holders_next_rename():
    ch = changes(("A", "B", E1), ("B", "D", E2))  # the old B was delisted before E1
    assert idn.canonical("B", date(2013, 1, 1), ch) != idn.canonical("A", date(2013, 1, 1), ch)


def test_a_later_name_resolves_to_its_own_security_after_a_second_takeover():
    ch = changes(("A", "B", E1), ("B", "D", E2), ("C", "B", E3))
    obs = [(date(2013, 1, 1), "A", "IA"), (date(2013, 1, 1), "C", "IC"), (E1, "B", "IA"), (E3, "B", "IC")]
    assert index(obs, ch)("B", date(2013, 6, 3)) == "IA"


def test_the_export_history_of_a_renamed_name_is_one_history():
    ch = changes(("A", "B", E1))
    split = {"symbol": "B", "company": "Old Name Ltd", "ex_date": date(2013, 6, 3), "purpose": "Split"}
    later = {"symbol": "B", "company": "New Name Ltd", "ex_date": date(2014, 6, 2), "purpose": "Dividend"}
    assert (split["ex_date"], "Split") in ac.RowHistory([split, later], ch).of(later)


def test_the_raw_check_key_of_a_later_name_is_the_key_of_its_bars():
    ch = changes(("A", "B", E1))
    lookup = index([(date(2013, 1, 1), "A", "IA")], ch)
    assert lookup.key("B", date(2013, 6, 3)) == idn.canonical("A", date(2013, 1, 1), ch)


@pytest.mark.parametrize("ex", [date(2013, 7, 19), date(2013, 6, 17)])
def test_a_reduction_row_on_another_date_than_the_ledger_record_is_not_dropped(tmp_path, ex):
    series = closes()
    for d in [d for d in DAYS if date(2013, 6, 14) < d <= date(2013, 6, 24)]:
        del series["N59"][d]
    record = phase_one(tmp_path, series=series, terms={"cessations": [CASH_REDUCTION]},
                       export_rows=[("N59", "Capital Reduction", ex)])
    assert record["status"] == "fail" and record["scheme_rows_to_cessation"] == []
