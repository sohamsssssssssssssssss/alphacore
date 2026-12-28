"""Sam's answers of 28 December 2026 (Amendment 12) from the files up: 1, 2 and 6."""
import zipfile
from datetime import timedelta

import pytest

from experiments.pit.aborts import Reason

from .archive_helpers import DAYS
from .test_amendment_10_files import EXEC, I, RANK, STOP, iso, name, rewrite
from .test_amendment_12_files import (A_LEAVES, B_TAKES, DIV, EX, FLAT, at, changed, dividend, flat, go, in_bz, link, move, since,
                                      suspension, until)
from .test_mutation_gaps_12 import holders

# ------------------------------------------------------------ 1: a new ISIN only in BZ

FIRST = I[RANK[0]] - 252  # the first session of the first ranking year


@pytest.mark.parametrize("day", [DAYS[1], DAYS[FIRST - 1], DAYS[FIRST], RANK[1]])
def test_a_new_isin_only_in_bz_stops_whenever_it_starts(tmp_path, day):
    got = go(tmp_path, edit=lambda root: in_bz(root, day))
    found = [p for p in got.stop if p.reason is Reason.UNEXPLAINED_ISIN_CHANGE]
    assert [(p.symbol, p.on, p.security) for p in found] == [("N05", max(day, DAYS[FIRST]), "INEN05")]


def test_with_its_link_on_file_it_is_ranked_and_held(tmp_path):
    day = DAYS[FIRST - 1]
    got = go(tmp_path, edit=lambda root: in_bz(root, day), isin_links=[link("INEN05", "INENEW", day, "face_value", count_unchanged="circular")])
    assert got.returns == FLAT and "INEN05" in got.prepared.walks["point_in_time"].held


def test_a_change_that_ends_before_the_first_ranking_year_is_only_listed(tmp_path):
    # INENEW trades in BZ on two sessions before that year; from then on N05 trades in EQ under its own ISIN
    def edit(root):
        for d in DAYS[FIRST - 3:FIRST - 1]:
            rewrite(root / "bhavcopy" / name(d), d, "\nN05,EQ,", "\nN05,BZ,")
            rewrite(root / "bhavcopy" / name(d), d, ",INEN05,", ",INENEW,")
    got = go(tmp_path, edit=edit)
    assert got.returns == FLAT
    assert [p.on for p in got.listed if p.reason is Reason.UNEXPLAINED_ISIN_CHANGE] == [DAYS[FIRST - 3]]


def test_a_new_isin_in_bz_under_a_symbol_nobody_had_before_it_did(tmp_path):
    # INENEW is in BZ as OLDZ, which no list names, and then takes the symbol of N05
    day = at(EXEC[0], 3)

    def edit(root):
        for d in DAYS:
            rewrite(root / "bhavcopy" / name(d), d, "\nN06,EQ,", "\nOLDZ,BZ," if d < day else "\nN05,BZ,")
            rewrite(root / "bhavcopy" / name(d), d, ",INEN06,", ",INENEW,")
    got = go(tmp_path, {"N05": until(day)}, edit=edit, cessations=[suspension(day)])
    assert (Reason.UNEXPLAINED_ISIN_CHANGE, "N05", day) in {(p.reason, p.symbol, p.on) for p in got.stop}


def test_a_new_isin_in_bz_under_a_symbol_that_a_held_company_takes_later(tmp_path):
    # OLDX has the symbol N05, no list names it, and it goes to BZ as INENEW before the first ranking year; INEN05, N40 until
    # `takes`, is in scope from the first session of that year on, and with it every problem under its symbol
    takes = DAYS[FIRST + 5]

    def edit(root):
        for d in DAYS[FIRST - 3:FIRST + 4]:
            rewrite(root / "bhavcopy" / name(d), d, "\nN05,EQ,", "\nN05,BZ,")
            rewrite(root / "bhavcopy" / name(d), d, ",INEXX,", ",INENEW,")
    got = go(tmp_path, {"OLDX": until(DAYS[FIRST + 4])}, isins={"OLDX": "INEXX"}, edit=edit, changes=changed(("N40", "N05", takes)),
             renames=[("\nN05,", "\nN40,", lambda d: d < takes), ("\nOLDX,", "\nN05,", lambda d: True)])
    assert (Reason.UNEXPLAINED_ISIN_CHANGE, "INEXX", DAYS[FIRST]) in {(p.reason, p.security, p.on) for p in got.stop}


def test_a_new_isin_in_bz_under_the_symbols_of_two_companies_is_a_problem_of_both(tmp_path):
    first, then = at(EXEC[0], 2), at(EXEC[0], 6)

    def edit(root):
        for d, s in ((first, "N05"), (then, "N06")):
            rewrite(root / "bhavcopy" / name(d), d, f"\n{s},EQ,", f"\n{s},BZ,")
            rewrite(root / "bhavcopy" / name(d), d, f",INE{s},", ",INENEW,")
    got = go(tmp_path, edit=edit)
    assert {(p.security, p.on) for p in got.stop if p.reason is Reason.UNEXPLAINED_ISIN_CHANGE} == {("INEN05", first), ("INEN06", then)}


# ------------------------------------------------------------ 2: rows under a later symbol

C = at(B_TAKES, 10)


def listed(**companies):
    """N10 is Alpha on the April list; `companies` gives the later lists' names of symbols, None for a line about another symbol."""
    def edit(root):
        for f in (root / "lists").iterdir():
            with zipfile.ZipFile(f) as z:
                inner = z.namelist()[0]
                text = z.read(inner).decode()
            for s, company in ({"N10": "Alpha Ltd."} if "Apr" in f.name else companies).items():
                text = text.replace(f",{s},{s} Company Ltd.,", f",{s},{company}," if company else ",Z900,Zed Ltd.,")
            with zipfile.ZipFile(f, "w") as z:
                z.writestr(inner, text)
    return edit


def renamed(tmp, rows=(), **terms):
    """N10 is Alpha (INEA) until it becomes AN. Beta (INEB), N20 until then, takes N10 some days later and becomes NQ on C."""
    return go(tmp, {"AN": flat(), "NQ": flat(), "N20": {}, "N10": {}, **terms.pop("series", {})}, isins={"AN": "INEA", "NQ": "INEB"},
              edit=listed(N10="Beta Ltd.", N20="Beta Ltd."), rows=rows,
              changes=changed(("N10", "AN", A_LEAVES), ("N20", "N10", B_TAKES), ("N10", "NQ", C)),
              renames=[("\nNQ,", "\nN20,", lambda d: d < B_TAKES), ("\nNQ,", "\nN10,", lambda d: d < C),
                       ("\nAN,", "\nN10,", lambda d: d < A_LEAVES)], **terms)


ALPHA_PAYS = {"AN": move(EX, 100.0, 80.0)}


def test_a_typed_record_under_a_later_symbol_stops(tmp_path):
    # Alpha's dividend of 20 on EX, when it was N10, filed under NQ, the symbol N10 has become. Without an ISIN it may be Beta's.
    got = renamed(tmp_path, series=ALPHA_PAYS, actions=[dividend(symbol="NQ")])
    assert {p.security for p in got.stop if p.reason is Reason.UNMATCHED_SYMBOL} == {"INEA", "INEB"}


def test_with_its_isin_it_is_the_company_s_that_paid(tmp_path):
    got = renamed(tmp_path, series=ALPHA_PAYS, actions=[dividend(symbol="NQ", isin="INEA")])
    assert got.returns == FLAT and not got.loaded.actions.get("INEB")


def test_a_row_under_a_later_symbol_goes_by_the_company_name(tmp_path):
    got = renamed(tmp_path, [("NQ", DIV, EX, "Alpha Ltd.")], series=ALPHA_PAYS)
    assert got.returns == FLAT and not got.loaded.actions.get("INEB")
    got = renamed(tmp_path / "b", [("NQ", DIV, EX, "Beta Ltd.")], series={"NQ": move(EX, 100.0, 80.0)})
    assert got.returns == FLAT and not got.loaded.actions.get("INEA")
    got = renamed(tmp_path / "c", [("NQ", DIV, EX, "Gamma Ltd.")], series=ALPHA_PAYS)
    assert Reason.UNMATCHED_SYMBOL in got.reasons


def test_a_row_dated_on_a_closed_day_goes_by_the_company_name_too(tmp_path):
    monday = next(d for d in DAYS if d > EX and d.weekday() == 0 and d - timedelta(3) in I)
    got = renamed(tmp_path, [("NQ", DIV, monday - timedelta(1), "Alpha Ltd.")], series={"AN": move(monday, 100.0, 80.0)})
    assert got.returns == FLAT and not got.loaded.actions.get("INEB")


def test_a_typed_record_that_quotes_a_row_the_name_settles(tmp_path):
    row = "Dividend - Rs 19 Per Share"  # the record corrects the row
    got = renamed(tmp_path, [("NQ", row, EX, "Alpha Ltd.")], series=ALPHA_PAYS, actions=[dividend(symbol="NQ", row=row)])
    assert got.returns == FLAT and not got.loaded.actions.get("INEB")


def test_a_cessation_record_under_a_later_symbol_stops(tmp_path):
    # Alpha ends on STOP; its cash of 100 is filed under NQ
    paid = {"security": "NQ", "kind": "cash", "source": "s", "effective": iso(STOP), "cash_per_share": 100.0, "cash_date": iso(STOP),
            "terms_dated": iso(at(STOP, -9))}
    got = renamed(tmp_path, series={"AN": until(STOP)}, cessations=[paid, suspension(s="AN", isin="INEA")])
    assert Reason.UNMATCHED_SYMBOL in got.reasons
    got = renamed(tmp_path / "b", series={"AN": until(STOP)}, cessations=[{**paid, "isin": "INEA"}, suspension(s="AN", isin="INEA")])
    assert got.returns == FLAT


def test_a_row_by_name_of_a_company_that_had_stopped_while_another_had_the_earlier_symbol(tmp_path):
    # Alpha stopped for good 2 sessions before the row. On its day a company no list names traded as N10, now NQ: no single match
    last, takes = at(EXEC[0], 1), at(EXEC[0], 2)
    got = go(tmp_path, {"N10": until(takes), "NQ": since(takes)}, isins={"N10": "INEA", "NQ": "INEB"}, edit=listed(N10=None),
             changes=changed(("N10", "NQ", C)), renames=[("\nNQ,", "\nN10,", lambda d: d < C)],
             isin_links=[link("INEA", "INEB", takes, continuing=False)],
             rows=[("NQ", DIV, EX, "Alpha Ltd.")], cessations=[suspension(at(last, 1), "N10", isin="INEA")])
    assert not got.loaded.actions.get("INEA") and not got.loaded.actions.get("INEB")
    assert {p.security for p in got.stop if p.reason is Reason.UNMATCHED_SYMBOL and p.symbol == "NQ"} == {"INEA", "INEB"}


def test_every_company_that_ever_had_an_earlier_symbol():
    trades = {"I0": [(0, "N10"), (5, None)], "I1": [(0, "N20"), (6, "N10"), (9, "NQ"), (12, None)],
              "I2": [(10, "N20"), (12, None)], "I3": [(0, "XX"), (12, None)]}
    chain = [("N20", "N10", 6), ("N10", "NQ", 9)]
    assert holders("NQ", trades, *chain) == {"I0", "I1", "I2"} == holders("N10", trades, *chain)
    assert holders("N20", trades, *chain) == {"I1", "I2"}
    assert holders("NQ", trades, ("N20", "N10", 6)) == {"I1"}  # no change on file leads to NQ


def test_a_record_of_the_company_that_moved_on_needs_its_isin_too(tmp_path):
    # AN was N10, a symbol that Beta took later: "ever had" has no dates
    assert Reason.UNMATCHED_SYMBOL in renamed(tmp_path, series=ALPHA_PAYS, actions=[dividend(symbol="AN")]).reasons
    assert renamed(tmp_path / "b", series=ALPHA_PAYS, actions=[dividend(symbol="AN", isin="INEA")]).returns == FLAT


def test_symbols_that_were_exchanged():
    trades = {"I0": [(0, "P"), (6, "Q"), (12, None)], "I1": [(0, "Q"), (6, "P"), (12, None)]}
    assert holders("P", trades, ("P", "Q", 6), ("Q", "P", 6)) == {"I0", "I1"}


# ------------------------------------------------------------ 6: cancelled without consideration, with cash

def gone(**kw):
    return {"security": "N05", "kind": "cancelled", "source": "s", "effective": iso(STOP), **kw}


@pytest.mark.parametrize("cash, stops", [(30.0, True), (0.01, True), (0, False), (None, False)])
def test_a_cancellation_that_states_cash_stops(tmp_path, cash, stops):
    more = {} if cash is None else {"cash_per_share": cash}
    got = go(tmp_path, {"N05": until(STOP)}, cessations=[gone(**more), suspension()])
    found = [(p.symbol, p.security) for p in got.stop if p.reason is Reason.CONFLICTING_EVIDENCE]
    if stops:
        assert found == [("N05", "INEN05")]
    else:
        assert not found and got.returns == [0, -1, 0, 0, 0]


def test_a_cancellation_with_cash_of_a_company_on_no_list_is_listed(tmp_path):
    got = go(tmp_path, {"XX": until(STOP)}, cessations=[gone(security="XX", cash_per_share=30.0)])
    assert got.returns == FLAT and [p.symbol for p in got.listed if p.reason is Reason.CONFLICTING_EVIDENCE] == ["XX"]
