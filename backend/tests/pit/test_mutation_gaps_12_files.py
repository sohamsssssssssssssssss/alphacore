"""Boundaries of Amendment 12 from the files up that mutants of the changed lines survived. See test_amendment_12_files."""
import json
import zipfile
from datetime import timedelta
from types import SimpleNamespace

import pytest

from experiments.pit import actions as ac
from experiments.pit import audit, runner
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.identity import SymbolChanges
from experiments.pit.inputs import Config

from .archive_helpers import NAMES, bhavcopy, write_archive
from .test_amendment_10_files import EXEC, I, MARK, RANK, STOP, iso, name, rewrite
from .test_amendment_12_files import (AFTER, BAD, CLEARS, DAYS, DIV, EX, FLAT, NOT_PAID, NOTHING, at, changed, flat,
                                      go, handed_on, link, move, plain, quoting, relinked, since, suspension, until)

LAST_LIST = "indices_dataAug2013.zip"


def text_of(path, change):
    with zipfile.ZipFile(path) as z:
        inner = z.namelist()[0]
        text = z.read(inner).decode()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(inner, change(text))


def on_lists(rename):
    """rename(list file) -> [(symbol, the symbol that list has instead)]."""
    def edit(root):
        for f in (root / "lists").iterdir():
            for old, new in rename(f.name):
                text_of(f, lambda text: text.replace(f",{old},{old} Company Ltd.,", f",{new},{new} Company Ltd.,"))
    return edit


# ------------------------------------------------------------ 5: which missing symbol changes are in scope

@pytest.mark.parametrize("k, stops", [(-252, True), (-253, False)])
def test_the_first_day_of_the_ranking_year_under_an_unlinked_name(tmp_path, k, stops):
    got = go(tmp_path, renames=[("\nN05,", "\nZZZ,", lambda d: d >= at(RANK[0], k))],
             edit=None if stops else on_lists(lambda f: [("N05", "ZZZ")]))
    assert (Reason.UNMATCHED_SYMBOL in got.reasons) if stops else (got.returns == FLAT)


@pytest.mark.parametrize("k, stops", [(1, True), (2, False)])
def test_an_unlinked_name_from_the_execution_of_the_last_list_on(tmp_path, k, stops):
    # only the last list has the name, already under its next symbol; the execution is one session after the list
    got = go(tmp_path, renames=[("\nN57,", "\nZZZ,", lambda d: d >= at(RANK[-1], k))],
             edit=on_lists(lambda f: [("N57", "ZZZ" if f == LAST_LIST else "Z900")]))
    assert (got.reasons == {Reason.UNMATCHED_SYMBOL}) if stops else (got.returns == FLAT)


def test_two_missing_renames_of_which_the_first_is_before_the_ranking_year(tmp_path):
    # the lists have N05; it is ZZZ from before the ranking year and YYY within it, both on no file and on no list
    first, then = at(RANK[0], -300 if I[RANK[0]] >= 300 else -270), at(RANK[0], -60)
    got = go(tmp_path, renames=[("\nN05,", "\nZZZ,", lambda d: first <= d < then), ("\nN05,", "\nYYY,", lambda d: d >= then)])
    assert Reason.UNMATCHED_SYMBOL in got.reasons


def test_a_missing_rename_of_a_name_that_only_ever_trades_in_bz(tmp_path):
    # its ISIN is in no chain (A2, 2), but it passes the raw checks on its rows under both names
    day = at(RANK[0], -60)

    def bz(root):
        for d in DAYS:
            rewrite(root / "bhavcopy" / name(d), d, "\nN05,EQ,", "\nN05,BZ," if d < day else "\nZZZ,BZ,")
    assert "trades on as ZZZ" in " ".join(p.detail for p in go(tmp_path, edit=bz).stop)


@pytest.mark.parametrize("order", [("EQ", "BE"), ("BE", "EQ")])
def test_the_raw_check_of_a_missing_rename_uses_the_eq_row(tmp_path, order):
    # EQ turns over 1 lakh a day, far too little to rank the name; BE, which does not count beside it, 10 crore
    day = at(RANK[0], -60)

    def two(root):
        for d in DAYS:
            text_of(root / "bhavcopy" / name(d), lambda text: "\n".join("\n".join({
                "EQ": r.replace(",1000000,", ",1000,"), "BE": r.replace(",EQ,", ",BE,")}[x] for x in order)
                if ",INEN05," in r else r for r in text.splitlines()) + "\n")
    got = go(tmp_path, renames=[("\nN05,", "\nOLDZ,", lambda d: d < day)], edit=two)
    assert got.returns == FLAT and "INEN05" not in got.prepared.walks["point_in_time"].held


def test_a_rename_on_a_friday_filed_for_the_monday(tmp_path):
    friday = next(d for d in DAYS if d > EXEC[1] and d.weekday() == 4)
    rename = dict(renames=[("\nN05,", "\nZZZ,", lambda d: d >= friday)])
    assert Reason.UNMATCHED_SYMBOL in go(tmp_path, **rename, changes=changed(("N05", "ZZZ", at(friday, 1)))).reasons
    assert go(tmp_path / "b", **rename, changes=changed(("N05", "ZZZ", friday))).returns == FLAT


@pytest.mark.parametrize("change, stops", [({}, False), (dict(source=""), True), (dict(kind="reissue"), True)])
def test_a_new_company_that_trades_only_in_bz(tmp_path, change, stops):
    # N05 is cancelled; another company, which a link on file names, has the symbol from then on
    def bz(root):
        for d in (d for d in DAYS if d >= STOP):
            rewrite(root / "bhavcopy" / name(d), d, "\nN05,EQ,", "\nN05,BZ,")
            rewrite(root / "bhavcopy" / name(d), d, ",INEN05,", ",INENEW,")
    got = go(tmp_path, edit=bz, isin_links=[{**link("INEN05", "INENEW", STOP, continuing=False), **change}],
             cessations=[{"security": "N05", "kind": "cancelled", "source": "s", "effective": iso(STOP)}, suspension()])
    assert bool([p for p in got.loaded.problems if p.reason is Reason.UNEXPLAINED_ISIN_CHANGE]) is stops


def test_a_name_that_moves_to_bz_under_its_own_isin(tmp_path):
    def bz(root):
        for d in (d for d in DAYS if d >= STOP):
            rewrite(root / "bhavcopy" / name(d), d, "\nN05,EQ,", "\nN05,BZ,")
    assert go(tmp_path, edit=bz).returns == FLAT


def test_another_name_on_a_saturday_is_no_missing_rename(tmp_path):
    # a weekend session values nothing (A3, 1), and N05 trades as N05 on every other day
    saturday = next(d + timedelta(1) for d in DAYS if d >= at(EXEC[1], 5) and d.weekday() == 4)

    def session(root):
        (root / "bhavcopy" / name(saturday)).write_bytes(bhavcopy(saturday, {"ZZZ" if s == "N05" else s: {saturday: 100.0} for s in NAMES},
                                                                  isins={"ZZZ": "INEN05"}))
        manifest = json.loads((root / "MANIFEST.json").read_text())
        manifest["files"].append({"path": f"bhavcopy/{name(saturday)}", "sha256": ""})
        (root / "MANIFEST.json").write_text(json.dumps(manifest))
    assert go(tmp_path, edit=session).returns == FLAT


def test_a_missing_rename_of_a_listed_name_too_young_to_rank(tmp_path):
    got = go(tmp_path, {"N57": since(at(RANK[-1], -30))}, renames=[("\nN57,", "\nZZZ,", lambda d: d >= at(RANK[-1], -9))])
    assert got.returns == FLAT


def test_a_missing_rename_of_a_company_only_a_record_names(tmp_path):
    paid = {"symbol": "XX", "kind": "dividend", "ex_date": iso(EX), "source": "x", "amount": 1.0}
    got = go(tmp_path, {"XX": flat()}, renames=[("\nXX,", "\nYY,", lambda d: d >= STOP)], actions=[paid])
    assert got.returns == FLAT


ENDS, BACK = at(EXEC[-2], 4), at(EXEC[-1], 3)
UNLISTED_LATE = on_lists(lambda f: [("N57", "Z900")] if f == LAST_LIST else [])  # sold on the last execution


def paid_out(day, s, **kw):
    return {"security": s, "kind": "cash", "source": "s", "effective": iso(day), "cash_per_share": 100.0, "cash_date": iso(day),
            "terms_dated": iso(at(day, -9)), **kw}


def returns_as_zzz(tmp, s, gone, records, **kw):
    """s trades until `gone`, and from BACK as ZZZ, which no file links to it."""
    return go(tmp, {s: {d: 100.0 for d in DAYS if d < gone or d >= BACK}}, cessations=records,
              renames=[(f"\n{s},", "\nZZZ,", lambda d: d >= BACK)], **kw)


def test_a_company_paid_out_that_trades_on_under_an_unlinked_name(tmp_path):
    got = returns_as_zzz(tmp_path, "N05", ENDS, [paid_out(ENDS, "N05"), suspension(ENDS)])
    assert Reason.UNMATCHED_SYMBOL in got.reasons
    # nobody lists or holds XX
    assert returns_as_zzz(tmp_path / "b", "XX", ENDS, [paid_out(ENDS, "XX"), suspension(ENDS, "XX")]).returns == FLAT


@pytest.mark.parametrize("k, stops", [(-1, True), (0, False), (2, False)])
def test_a_sold_name_is_in_scope_only_if_its_record_came_first(tmp_path, k, stops):
    got = returns_as_zzz(tmp_path, "N57", BACK, [paid_out(at(BACK, k), "N57"), suspension(BACK, "N57")], edit=UNLISTED_LATE)
    assert (Reason.UNMATCHED_SYMBOL in got.reasons) if stops else (got.returns == FLAT)


def test_a_sold_name_with_no_record_of_an_end(tmp_path):
    assert returns_as_zzz(tmp_path, "N57", BACK, [suspension(ENDS, "N57")], edit=UNLISTED_LATE).returns == FLAT
    undated = {k: v for k, v in paid_out(ENDS, "N57", suspended=iso(BACK)).items() if k != "effective"}
    assert returns_as_zzz(tmp_path / "b", "N57", BACK, [undated], edit=UNLISTED_LATE).returns == FLAT


# ------------------------------------------------------------ 4: whose a row or record is

def test_the_named_company_s_last_day_of_trading_is_still_its_own(tmp_path):
    """Alpha trades as N10 up to and on `day`, a session on which a company on no list has the symbol too."""
    lookup = SimpleNamespace(last={"A": DAYS[9]}, trading=lambda symbol, on: {"A", "B"})
    row = lambda on: {"symbol": "N10", "ex_date": on, "company": "Alpha Ltd."}
    names = {"A": {ac.name_key("Alpha Ltd.")}}
    assert ac.whose(row(DAYS[9]), {"A", "B"}, names, lookup) == "A"
    assert ac.whose(row(DAYS[10]), {"A", "B"}, names, lookup) is None


@pytest.mark.parametrize("day, stops", [(ac.COVERAGE[0], True), (ac.COVERAGE[1], True), (ac.COVERAGE[0] - timedelta(1), False),
                                        (ac.COVERAGE[1] + timedelta(1), False)])
def test_a_row_of_nobody_on_the_first_and_last_day_of_the_coverage(day, stops):
    class Lookup:
        holders = staticmethod(lambda symbol: {"A", "B"})

        def __call__(self, symbol, on):
            return "A"
    row = {"symbol": "N10", "company": "Gamma Ltd.", "ex_date": day, "purpose": DIV}
    mapped, problems, _ = ac.map_action_rows([row], Lookup(), [], SymbolChanges([]))
    assert {p.security for p in problems} == ({"A", "B"} if stops else set()) and bool(mapped) is not stops


def test_a_split_on_the_last_day_of_the_coverage_that_a_record_places(tmp_path):
    # Beta pays 100% of its face value: 20 until the split of 31 March 2023, whose row names neither holder of N10
    split, row = ac.COVERAGE[1], "Face Value Split From Rs 20 To Rs 10"
    record = {"symbol": "N10", "isin": "INEB", "kind": "split", "ex_date": iso(split), "source": "x", "old_shares": 1, "new_shares": 2, "row": row}
    got = handed_on(tmp_path, [("N10", "Dividend - 100%", EX, "Beta Ltd."), ("N10", row, split, "Gamma Ltd.")], actions=[record])
    assert got.returns == FLAT


def test_a_record_dated_before_the_first_trade_of_the_only_holder(tmp_path):
    first = DAYS[40]
    paid = {"symbol": "N05", "isin": "INEN05", "kind": "dividend", "ex_date": iso(DAYS[30]), "source": "x", "amount": 1.0}
    got = go(tmp_path, {"N05": since(first)}, actions=[paid])
    assert [a.ex_date for a in got.loaded.actions["INEN05"]] == [DAYS[30]]
    assert not [p for p in got.loaded.problems if p.symbol == "N05"]


LATE = at(MARK, 9)


@pytest.mark.parametrize("day, stops", [(DAYS[0], True), (at(LATE, -1), True), (LATE, False)])
def test_a_record_that_states_the_later_company_before_and_on_its_first_day(tmp_path, day, stops):
    paid = {"symbol": "N05", "isin": "INENEW", "kind": "dividend", "ex_date": iso(day), "source": "x", "amount": 1.0}
    got = go(tmp_path, {"N05": {d: 100.0 for d in DAYS if d < STOP or d >= LATE}}, actions=[paid],
             isin_links=[link("INEN05", "INENEW", LATE, continuing=False)], renames=[(",INEN05,", ",INENEW,", lambda d: d >= LATE)])
    early = [p for p in got.loaded.problems if "first trades later" in p.detail]
    assert {p.on for p in early} == ({day} if stops else set()) and bool(got.loaded.actions.get("INENEW")) is not stops


def test_a_row_on_the_last_day_before_another_company_takes_symbol_and_name(tmp_path):
    # INENEW trades as N05, with N05's name, from the session after INEN05's last
    got = go(tmp_path, renames=[(",INEN05,", ",INENEW,", lambda d: d >= STOP)], rows=[("N05", "Dividend - Rs 0.001 Per Share", at(STOP, -1))],
             isin_links=[link("INEN05", "INENEW", STOP, continuing=False)], cessations=[paid_out(STOP, "N05", isin="INEN05")])
    assert [s for s, v in got.loaded.actions.items() if v] == ["INEN05"]


def test_a_record_under_the_symbol_of_an_acquirer_yet_to_list(tmp_path):
    # NEWCO was N07's symbol until `day`, and the acquirer lists under it after the data: the record may mean either
    day = at(EXEC[0], -20)
    record = plain(acquirer="NEWCO", listing_date=iso(AFTER), listing_source="notice", share_date=iso(AFTER))
    paid = {"symbol": "NEWCO", "kind": "dividend", "ex_date": iso(at(day, -5)), "source": "x", "amount": 1.0}
    got = go(tmp_path, {"N05": until(STOP)}, changes=changed(("NEWCO", "N07", day)), renames=[("\nN07,", "\nNEWCO,", lambda d: d < day)],
             cessations=[record, suspension()], actions=[paid])
    assert {p.security for p in got.loaded.problems if p.symbol == "NEWCO" and p.reason is Reason.UNMATCHED_SYMBOL} == {"INEN07", "NEWCO"}


@pytest.mark.parametrize("fault, reason", [(dict(amount=None), Reason.MISSING_TERMS), (dict(source=""), Reason.UNDOCUMENTED_EVENT)])
def test_a_faulty_record_that_states_one_holder_is_a_problem_of_both(tmp_path, fault, reason):
    paid = {"symbol": "N10", "isin": "INEA", "kind": "dividend", "ex_date": iso(EX), "source": "x", "amount": 20.0, **fault}
    found = handed_on(tmp_path, beta=flat(), actions=[paid]).loaded.problems
    assert {(p.security, p.on) for p in found if p.reason is reason} == {("INEA", EX), ("INEB", EX)}


def test_a_later_circular_replaces_a_record_without_its_amount(tmp_path):
    first = {**CLEARS, "row": None, "announced": iso(at(EX, -9)), "established_by": "circular", "amount": None}
    got = go(tmp_path, {"N05": move(EX, 100.0, 80.0)}, actions=[first, {**first, "announced": iso(at(EX, -5)), "amount": 20.0}])
    assert got.returns == FLAT  # A2, 3: the latest official record before the ex-date counts


def test_a_faulty_record_of_a_symbol_nobody_has_is_listed(tmp_path):
    record = {"symbol": "QQ", "kind": NOT_PAID, "ex_date": iso(EX), "source": ""}
    found = go(tmp_path, actions=[record]).loaded.problems
    assert {(p.reason, p.on) for p in found if p.symbol == "QQ"} >= {(Reason.UNDOCUMENTED_EVENT, EX)}


def test_a_record_with_an_isin_nobody_has_is_nobody_s(tmp_path):
    paid = {"symbol": "N05", "isin": "INENOBODY", "kind": "dividend", "ex_date": iso(EX), "source": "x", "amount": 20.0}
    got = go(tmp_path, actions=[paid])
    assert [(p.reason, p.on) for p in got.stop] == [(Reason.UNMATCHED_ACTION_ROW, EX)] and not got.loaded.actions.get("INEN05")


def test_a_blank_part_is_a_schema_error(tmp_path):
    with pytest.raises(PitAbort) as exc:
        go(tmp_path, rows=[("N05", DIV, EX)], actions=[quoting(NOT_PAID, DIV, part=" ")])
    assert {p.reason for p in exc.value.problems} == {Reason.SCHEMA}


def test_a_row_under_a_symbol_the_old_company_never_reached(tmp_path):
    """INEA is N10 until STOP and is paid 100; INEB is N10 from 25 sessions later, and NQ after the data. Both have N10's name."""
    ends = dict(cessations=[paid_out(STOP, "N10", isin="INEA"), suspension(s="N10", isin="INEA")])
    later = at(STOP, 25)
    got = go(tmp_path, {"N10": {d: 100.0 for d in DAYS if d < STOP or d >= later}}, isins={"N10": "INEB"}, changes=changed(("N10", "NQ", AFTER)),
             renames=[(",INEB,", ",INEA,", lambda d: d < later)], isin_links=[link("INEA", "INEB", later, continuing=False)],
             rows=[("NQ", DIV, EX, "N10 Company Ltd.")], **ends)
    assert Reason.UNMATCHED_SYMBOL in got.reasons  # not INEB's alone: it did not trade that day


def test_the_old_company_of_a_listing_is_the_one_whose_isin_the_record_states(tmp_path):
    # N05 (INEN05) is R1 since `first`, and N06 took N05; the new company is to list as R1, and never does in the data
    first, then = at(EXEC[0], -20), at(EXEC[0], -12)
    record = plain(isin="INEN05", acquirer="R1", listing_date=iso(AFTER), listing_source="notice", share_date=iso(AFTER))
    got = go(tmp_path, {"N05": until(STOP)}, changes=changed(("N05", "R1", first), ("N06", "N05", then)), renames=[
        ("\nN05,", "\nR1,", lambda d: d >= first), ("\nN06,", "\nN05,", lambda d: d >= then)],
        cessations=[record, suspension(s="R1", isin="INEN05")])
    assert [c.acquirer for c in got.loaded.cessations["INEN05"] if c.kind == "swap"] == ["R1"]  # not INEN05 itself


def test_the_old_company_of_a_listing_is_the_only_one_of_its_symbol(tmp_path):
    # N05 stops, and then becomes R1 on file; the new company is to list as R1 after the data. No ISIN is needed
    record = plain(acquirer="R1", listing_date=iso(AFTER), listing_source="notice", share_date=iso(AFTER))
    got = go(tmp_path, {"N05": until(STOP)}, changes=changed(("N05", "R1", at(STOP, 3))), cessations=[record, suspension()])
    assert [c.acquirer for c in got.loaded.cessations["INEN05"] if c.kind == "swap"] == ["R1"]


# ------------------------------------------------------------ 6: rows with ex-date "-"

def test_a_record_of_an_undated_row_of_a_symbol_nobody_has(tmp_path):
    got = go(tmp_path, rows=[("QQ", DIV, None)], actions=[{**NOTHING, "symbol": "QQ", "isin": "INEN07"}])
    assert {p.reason for p in got.loaded.problems if p.symbol == "QQ"} == {Reason.UNMATCHED_ACTION_ROW}


def test_a_record_of_an_undated_row_whose_source_is_null(tmp_path):
    assert Reason.UNDOCUMENTED_EVENT in go(tmp_path, rows=[("N05", DIV, None)], actions=[{**NOTHING, "source": None}]).reasons


def test_the_audit_of_an_export_leaves_out_undated_rows(tmp_path):
    root = write_archive(tmp_path / "a", {"N05": flat()}, export_rows=[("N05", DIV, EX)])
    path = root / "actions" / "nse.csv"
    path.write_text(path.read_text() + path.read_text().splitlines()[1].replace(format(EX, "%d-%b-%Y"), "-") + "\n")
    assert audit.audit([path], sorted((root / "lists").iterdir())[:1])["rows"] == 1


def test_an_undated_row_in_the_record_of_the_run(tmp_path):
    got = go(tmp_path, rows=[("QQ", DIV, None), ("QQ", DIV, EX)])
    rows = runner.build_record(got.prepared, Config())["unmatched_action_rows"]["rows"]
    assert {(r["symbol"], r["ex_date"]) for r in rows} == {("QQ", None), ("QQ", iso(EX))}


@pytest.mark.parametrize("start, stops", [(ac.COVERAGE[1], True), (ac.COVERAGE[1] + timedelta(1), False)])
def test_one_record_and_two_undated_rows_of_which_one_is_in_a_later_file(tmp_path, start, stops):
    def later(root):
        (root / "actions" / "late.csv").write_bytes((root / "actions" / "nse.csv").read_bytes())
        manifest = json.loads((root / "MANIFEST.json").read_text())
        manifest["files"].append({"path": "actions/late.csv", "sha256": "", "from": iso(start), "to": "2024-03-31", "retrieved": "2024-03-31"})
        (root / "MANIFEST.json").write_text(json.dumps(manifest))
    got = go(tmp_path, {"N05": move(EX, 100.0, 80.0)}, rows=[("N05", DIV, None)], edit=later, actions=[CLEARS])
    assert (Reason.UNDOCUMENTED_EVENT in got.reasons) if stops else (got.returns == FLAT)


def test_every_part_of_two_equal_undated_rows_needs_two_records(tmp_path):
    row = f"{DIV}/ Bonus 1:4"
    first = {**CLEARS, "row": row, "part": DIV}
    second = {"symbol": "N05", "kind": NOT_PAID, "source": "letter", "row": row, "part": "Bonus 1:4"}
    got = go(tmp_path, {"N05": move(EX, 100.0, 80.0)}, rows=[("N05", row, None)] * 2, actions=[first, first, second])
    assert Reason.UNDOCUMENTED_EVENT in got.reasons  # what became of the second bonus?


def test_a_meeting_left_of_an_undated_row_needs_no_record(tmp_path):
    row = f"Annual General Meeting/{DIV}"
    got = go(tmp_path, {"N05": move(EX, 100.0, 80.0)}, rows=[("N05", row, None)], actions=[{**CLEARS, "row": row, "part": DIV}])
    assert got.returns == FLAT


def test_an_undated_row_under_an_unknown_symbol_with_a_listed_company_s_name(tmp_path):
    # beside it a typed action of an acquirer that never lists in the data, which has nothing to do with the row
    record = plain(security="N08", acquirer="NEWCO", listing_date=iso(AFTER), listing_source="notice", share_date=iso(AFTER))
    paid = {"symbol": "NEWCO", "kind": "dividend", "ex_date": iso(EX), "source": "x", "amount": 1.0}
    got = go(tmp_path, {"N08": until(STOP)}, rows=[("QQ", DIV, None, "N05 Company Ltd."), ("QR", DIV, None, "Z001 Company Ltd.")],
             cessations=[record, suspension(s="N08")], actions=[paid])
    assert undocumented(got) == {"INEN05"} and Reason.UNDOCUMENTED_EVENT in got.reasons  # Z001 is listed and never trades


def test_a_dividend_without_a_date_does_not_clear_an_undated_row(tmp_path):
    record = {k: v for k, v in CLEARS.items() if k != "ex_date"}
    assert Reason.UNDOCUMENTED_EVENT in undocumented_reasons(go(tmp_path, rows=[("N05", DIV, None)], actions=[record]))


def undocumented_reasons(got):
    return {p.reason for p in got.loaded.problems if "row without an ex-date" in p.detail}


def test_undated_rows_of_two_companies_with_two_texts(tmp_path):
    other = "Dividend - Rs 2 Per Share"
    got = handed_on(tmp_path, [("N10", DIV, None, "Beta Ltd."), ("N07", other, None)], beta=flat())
    found = {(p.detail.split(": ")[1], p.security) for p in got.loaded.problems if "row without an ex-date" in p.detail}
    assert found == {(DIV, "INEB"), (other, "INEN07")}


@pytest.mark.parametrize("company", ["Alpha Ltd.", "Gamma Ltd."])  # with Gamma's name the row may be either's
def test_a_record_that_quotes_another_company_s_undated_row_keeps_its_date(tmp_path, company):
    """INEA (Alpha) is N10 until STOP, INEB (Beta) from 25 sessions later. The record of the row states Beta, before it trades."""
    later = at(STOP, 25)

    def lists(root):
        for f in (root / "lists").iterdir():
            company = "Alpha" if f.name[12:15] in ("Apr", "May", "Jun") else "Beta"
            text_of(f, lambda text: text.replace(",N10,N10 Company Ltd.,", f",N10,{company} Ltd.,"))
    got = go(tmp_path, {"N10": {d: 100.0 for d in DAYS if d < STOP or d >= later}}, isins={"N10": "INEB"}, edit=lists,
             renames=[(",INEB,", ",INEA,", lambda d: d < later)], isin_links=[link("INEA", "INEB", later, continuing=False)],
             rows=[("N10", DIV, None, company)], actions=[{**CLEARS, "symbol": "N10", "isin": "INEB"}],
             cessations=[paid_out(STOP, "N10", isin="INEA"), suspension(s="N10", isin="INEA")])
    assert company != "Alpha Ltd." or undocumented(got) == {"INEA"}  # its row by name, so the record does not clear it
    assert {(p.security, p.on) for p in got.loaded.problems if "first trades later" in p.detail} == {("INEA", EX), ("INEB", EX)}
    assert not got.loaded.actions.get("INEB") and got.reasons


@pytest.mark.parametrize("means, left", [("INEA", set()), ("INEB", {"INEA"})])
def test_a_record_for_another_company_does_not_count_for_the_second_of_two_undated_rows(tmp_path, means, left):
    """N10 is Alpha (INEA) until STOP and Beta (INEB) later. Alpha has two equal undated rows, so it needs two records."""
    later = at(STOP, 25)

    def lists(root):
        for f in (root / "lists").iterdir():
            company = "Alpha" if f.name[12:15] in ("Apr", "May", "Jun") else "Beta"
            text_of(f, lambda text: text.replace(",N10,N10 Company Ltd.,", f",N10,{company} Ltd.,"))
    one = {**CLEARS, "symbol": "N10"}
    got = go(tmp_path, {"N10": {d: 100.0 for d in DAYS if d < STOP or d >= later}}, isins={"N10": "INEB"}, edit=lists,
             renames=[(",INEB,", ",INEA,", lambda d: d < later)], isin_links=[link("INEA", "INEB", later, continuing=False)],
             rows=[("N10", DIV, None, "Alpha Ltd.")] * 2,
             actions=[{**one, "ex_date": iso(at(STOP, -40))}, {**one, "isin": means, "ex_date": iso(at(STOP, -40) if means == "INEA" else at(later, 9))}],
             cessations=[paid_out(STOP, "N10", isin="INEA"), suspension(s="N10", isin="INEA")])
    assert undocumented(got) == left


def test_a_row_with_the_name_of_a_stopped_company_while_a_third_one_trades_in_bz(tmp_path):
    """N10 is Alpha until STOP and Beta from 25 sessions later. Between them a company known from BZ rows only has the symbol."""
    later, day = at(STOP, 25), at(STOP, 10)

    def edit(root):
        for f in (root / "lists").iterdir():
            company = "Alpha" if f.name[12:15] in ("Apr", "May", "Jun") else "Beta"
            text_of(f, lambda text: text.replace(",N10,N10 Company Ltd.,", f",N10,{company} Ltd.,"))
        rewrite(root / "bhavcopy" / name(day), day, "\nN10,EQ,", "\nN10,BZ,")
    got = go(tmp_path, {"N10": {d: 100.0 for d in DAYS if d < STOP or d >= later or d == day}}, isins={"N10": "INEB"}, edit=edit,
             renames=[(",INEB,", ",INEA,", lambda d: d < STOP), (",INEB,", ",INEBZ,", lambda d: d == day)],
             isin_links=[link("INEA", "INEB", later, continuing=False)], rows=[("N10", DIV, day, "Alpha Ltd.")],
             cessations=[paid_out(STOP, "N10", isin="INEA"), suspension(s="N10", isin="INEA")])
    assert [a.ex_date for a in got.loaded.actions.get("INEA", ())] == [day]  # the exact company name decides (A12, 4)


def second(isin="INEPREF", series="P1"):
    return {"type": "security", "isin": isin, "series": series, "units": 1.0, "source": "p", "payments": []}


def with_second(tmp, second_rows, trades=True, parts=(("N05", second()),), traded_as="PREFCO", **terms):
    """The holders of N05 get a second security in series P1, which trades as `traded_as`; second_rows: (symbol, series, PURPOSE, ex-date)."""
    def edit(root):
        for d in (d for d in DAYS if d >= STOP and trades):
            text_of(root / "bhavcopy" / name(d), lambda text: text.rstrip("\n") + "\n" + next(
                r for r in text.splitlines() if r.startswith("N07,EQ,")).replace("N07,EQ", f"{traded_as},P1").replace("INEN07", "INEPREF") + "\n")
        with (root / "actions" / "nse.csv").open("a") as f:
            for s, series, purpose, day in second_rows:
                f.write(f'"{s}","Pref Ltd.","{series}","{purpose}","10","{day and format(day, "%d-%b-%Y") or "-"}","-","-","-"\n')
    records = [r for s, part in parts for r in (paid_out(STOP, s, parts=[part]), suspension(STOP, s))]
    return go(tmp, {s: until(STOP) for s, _ in parts}, edit=edit, cessations=records, **terms)


def undocumented(got):
    return {p.security for p in got.loaded.problems if p.reason is Reason.UNDOCUMENTED_EVENT}


@pytest.mark.parametrize("symbol, whose", [("PREFCO", {"INEN05"}), ("OTHER", set())])
def test_an_undated_row_of_a_second_security_that_trades(tmp_path, symbol, whose):
    assert undocumented(with_second(tmp_path, [(symbol, "P1", DIV, None)])) == whose


def test_an_undated_row_of_one_of_two_second_securities(tmp_path):
    parts = (("N05", second("INEP01", "P1")), ("N06", second("INEP02", "P2")))
    assert undocumented(with_second(tmp_path, [("OTHER", "P2", DIV, None)], trades=False, parts=parts)) == {"INEN06"}


# ------------------------------------------------------------ typed actions of a second security

def test_a_typed_dividend_of_a_second_security(tmp_path):
    day = at(STOP, 4)
    record = {"symbol": "PREFCO", "kind": "dividend", "ex_date": iso(day), "source": "x", "amount": 1.0}
    got = with_second(tmp_path, [], actions=[record])
    assert got.loaded.part_dividends["INEPREF", "P1"] == {day: [1.0]}
    assert not [p for p in got.loaded.problems if p.symbol == "PREFCO"]


@pytest.mark.parametrize("both", [False, True])
def test_a_typed_dividend_that_quotes_the_company_s_own_row(tmp_path, both):
    # the second security trades as N05 too; the record quotes a row of the company, and `both` have a row with that text
    row = "Dividend - Rs 19 Per Share"  # which the record corrects to 20
    record = {"symbol": "N05", "kind": "dividend", "ex_date": iso(EX), "source": "x", "amount": 20.0, "row": row}
    got = with_second(tmp_path, [("N05", "P1", row, EX)] * both, traded_as="N05", actions=[record], rows=[("N05", row, EX)])
    assert [a.amount for a in got.loaded.actions["INEN05"]] == [20.0]


def test_a_typed_action_that_may_be_either_security_s_is_shown_on_its_date(tmp_path):
    day = at(STOP, 4)
    record = {"symbol": "N05", "kind": "dividend", "ex_date": iso(day), "source": "x", "amount": 1.0}
    got = with_second(tmp_path, [], traded_as="N05", actions=[record])
    assert {p.on for p in got.loaded.problems if "of a second security" in p.detail} == {day}


# ------------------------------------------------------------ records without an effective date

@pytest.mark.parametrize("kind", ["swap", "reduction"])
def test_a_record_with_only_a_suspension_date_is_no_crash(tmp_path, kind):
    record = {k: v for k, v in plain(kind=kind, suspended=iso(STOP)).items() if k != "effective" and (kind == "swap" or k != "acquirer")}
    got = go(tmp_path, {"N05": until(STOP), "ACQ": flat()}, rows=[("N05", "Dividend - 1%", EX)], cessations=[record, suspension()])
    assert Reason.MISSING_TERMS in got.reasons and Reason.SCHEMA not in got.reasons


# ------------------------------------------------------------ 8: compound rows

def test_no_effect_on_a_meeting_alone_needs_no_part(tmp_path):
    row = "Annual General Meeting"
    assert go(tmp_path, rows=[("N05", row, EX)], actions=[quoting(NOT_PAID, row)]).returns == FLAT


def test_a_record_on_a_compound_row_of_a_second_security_names_its_part(tmp_path):
    # it trades from STOP, and its count may have changed between the terms and then
    row, day = "Dividend - Rs 8 Per Share/ Bonus 1:4", at(STOP, -2)
    record = {"symbol": "PREFCO", "kind": NOT_PAID, "ex_date": iso(day), "source": "x", "row": row}
    got = with_second(tmp_path, [("PREFCO", "P1", row, day)], actions=[record])
    assert day in got.loaded.part_events["INEPREF", "P1"] and Reason.MISSING_TERMS in got.reasons


def test_a_record_that_places_a_compound_row_covers_only_its_own_part(tmp_path):
    # the row's company name fits neither holder of N10; the record states Beta and says the dividend was not paid
    row = "Dividend - Rs 8 Per Share/ Bonus 1:4"
    record = {**quoting(NOT_PAID, row, part="Dividend - Rs 8 Per Share"), "symbol": "N10", "isin": "INEB"}
    assert handed_on(tmp_path, [("N10", row, EX, "Gamma Ltd.")], actions=[record]).returns == FLAT  # the bonus: 100 -> 80


# ------------------------------------------------------------ 12: ISIN changes

SIXTY = next(d for d in DAYS if d >= EX and d + timedelta(60) in DAYS)


def test_a_bonus_exactly_60_days_before_the_change_explains_it(tmp_path):
    got = relinked(tmp_path, {"N05": move(SIXTY, 100.0, 80.0)}, SIXTY + timedelta(60), rows=[("N05", "Bonus 1:4", SIXTY)])
    assert got.returns == FLAT


def test_a_split_row_exactly_60_days_before_the_link_shows_the_face_value(tmp_path):
    price = {d: 100.0 if d < EXEC[0] else 80.0 if d < SIXTY else 40.0 for d in DAYS}
    rows = [("N05", "Dividend - 100%", EXEC[0]), ("N05", "Face Value Split From Rs 20 To Rs 10", SIXTY)]
    got = relinked(tmp_path, {"N05": price}, SIXTY + timedelta(60), kind="face_value", rows=rows)
    assert [x["face_value"] for x in got.loaded.face_values] == [20.0] and Reason.MISSING_TERMS not in got.reasons


def test_a_change_that_is_no_share_count_event(tmp_path):
    assert go(tmp_path, isin_links=[link("INEOLD", "INEN05", EX, "reissue")]).returns == FLAT
    assert Reason.MISSING_ACTION in go(tmp_path / "b", isin_links=[link("INEOLD", "INEN05", EX, "bonus")]).reasons


@pytest.mark.parametrize("before", [False, True])
def test_a_link_on_the_first_day_a_name_trades(tmp_path, before):
    # nothing was held or ranked before it; a row without volume the day before is no trade
    day = at(RANK[0], -252)

    def dead(root):
        d = at(day, -1)
        text_of(root / "bhavcopy" / name(d), lambda text: "\n".join(
            r.replace(",1000000,", ",0,") if r.startswith("N05,") else r for r in text.splitlines()) + "\n")
    got = go(tmp_path, {"N05": since(at(day, -1) if before else day)}, edit=dead if before else None,
             renames=[(",INEN05,", ",INEOLD,", lambda d: d < day)], isin_links=[link("INEOLD", "INEN05", day, "bonus")])
    assert got.returns == FLAT


@pytest.mark.parametrize("change, known", [({}, True), (dict(source=""), False), (dict(kind="reissue"), False),
                                           (dict(old="INEQ1", new="INEQ2"), False), (dict(count_unchanged="letter"), False)])
def test_which_links_put_the_units_of_a_second_security_in_doubt(tmp_path, change, known):
    day = at(STOP, 4)
    got = with_second(tmp_path, [], isin_links=[{**link("INEPREF", "INEPREG", day, "face_value"), **change}])
    assert (day in got.loaded.part_events["INEPREF", "P1"]) is known


FIRST_LIST = "indices_dataApr2013.zip"


@pytest.mark.parametrize("k, stops", [(-253, False), (-252, True)])
def test_an_isin_change_at_the_start_of_the_ranking_year(tmp_path, k, stops):
    got = go(tmp_path, isin_links=[link("INEOLD", "INEN05", at(RANK[0], k), "bonus")])
    assert (got.reasons == {Reason.MISSING_ACTION}) if stops else (got.returns == FLAT)


@pytest.mark.parametrize("k, stops", [(0, True), (1, False)])
def test_an_isin_change_of_a_ranked_name_that_was_never_bought(tmp_path, k, stops):
    # only the first list has N57, which is suspended on the execution day; its ranking looks at the prices up to that day
    got = go(tmp_path, {"N57": {d: 100.0 for d in DAYS if d < EXEC[0] or d >= at(EXEC[0], 30)}}, cessations=[suspension(EXEC[0], "N57")],
             isin_links=[link("INEOLD", "INEN57", at(EXEC[0], k), "bonus")], edit=on_lists(lambda f: [] if f == FIRST_LIST else [("N57", "Z900")]))
    assert not got.prepared.walks["point_in_time"].held.get("INEN57")
    assert (got.reasons == {Reason.MISSING_ACTION}) if stops else (got.returns == FLAT)


@pytest.mark.parametrize("k, stops", [(0, True), (1, False)])
def test_an_isin_change_after_the_sale(tmp_path, k, stops):
    got = go(tmp_path, isin_links=[link("INEOLD", "INEN57", at(EXEC[-1], k), "bonus")], edit=UNLISTED_LATE)
    assert (got.reasons == {Reason.MISSING_ACTION}) if stops else (got.returns == FLAT)


def test_an_isin_change_of_a_held_company_after_the_last_execution(tmp_path):
    assert go(tmp_path, isin_links=[link("INEOLD", "INEN05", at(MARK, -3), "bonus")]).reasons == {Reason.MISSING_ACTION}


@pytest.mark.parametrize("k, stops", [(-252, True), (-253, False)])
def test_an_isin_change_of_an_acquirer_in_the_year_before_its_delivery(tmp_path, k, stops):
    # no list has it, and the terms are written 30 sessions before; the holding counts from the execution before STOP
    got = go(tmp_path, {"N05": until(STOP), "ACQ": flat()}, isin_links=[link("INEOLD", "INEACQ", at(EXEC[1], k), "bonus")],
             cessations=[plain(), suspension()])
    assert (got.reasons == {Reason.MISSING_ACTION}) if stops else (got.returns == FLAT)


@pytest.mark.parametrize("k, stops", [(0, False), (-1, True)])
def test_an_isin_change_on_the_first_day_of_trading(tmp_path, k, stops):
    # nobody can have held the old shares on the exchange if the first trade is under the new ISIN; delivered after the last execution
    day = at(EXEC[-1], 3)
    swapped = plain(effective=iso(day), share_date=iso(day), basis_confirmed="letter")
    got = go(tmp_path, {"N05": until(day), "ACQ": since(at(day, k))}, isin_links=[link("INEOLD", "INEACQ", day, "bonus")],
             cessations=[swapped, suspension(day)])
    assert (got.reasons == {Reason.MISSING_ACTION}) if stops else (got.returns == FLAT)


def test_an_unreadable_row_of_an_acquirer_under_its_old_symbol(tmp_path):
    # no list has ACQ and it is never delivered; it was OLDQ until 3 sessions before a row that still says OLDQ
    day = at(STOP, -20)
    got = go(tmp_path, {"N05": until(STOP), "ACQ": flat()}, rows=[("OLDQ", BAD, at(day, 3))], changes=changed(("OLDQ", "ACQ", day)),
             renames=[("\nACQ,", "\nOLDQ,", lambda d: d < day)], cessations=[plain(share_date=iso(at(MARK, 9))), suspension()])
    assert got.reasons == {Reason.UNREADABLE_PURPOSE}


def test_an_isin_two_others_merge_into(tmp_path):
    links = [link(old, "INEN05", EX, "bonus") for old in ("INEP", "INEQ")]
    assert Reason.MISSING_ACTION in go(tmp_path, isin_links=links).reasons


def test_an_undated_bonus_does_not_explain_an_isin_change(tmp_path):
    record = {"symbol": "N05", "kind": "bonus", "source": "x", "a": 1, "b": 4}
    got = go(tmp_path, actions=[{**record, "ex_date": None}], isin_links=[link("INEOLD", "INEN05", EX, "bonus")])
    assert got.reasons == {Reason.MISSING_ACTION, Reason.UNDOCUMENTED_EVENT}


@pytest.mark.parametrize("kind, k, explains", [("reduction", 0, True), ("reduction", None, False), ("cash", 0, False)])
def test_which_ledger_records_explain_an_isin_change(tmp_path, kind, k, explains):
    record = paid_out(STOP, "N05", kind=kind, **(dict(ratio=1.0, share_date=iso(STOP)) if kind == "reduction" else {}))
    if k is None:
        record = {**{x: v for x, v in record.items() if x != "effective"}, "suspended": iso(STOP)}
    got = go(tmp_path, {"N05": until(STOP)}, cessations=[record, suspension()], isin_links=[link("INEOLD", "INEN05", at(STOP, -5), "capital_reduction")])
    assert got.loaded.link_dates == ({} if explains else {"INEOLD": {at(STOP, -5)}})  # known by its first ISIN


# ------------------------------------------------------------ the face value behind a dividend in per cent

def per_cent(tmp, rows=(), price=None, **terms):
    """N05 pays 100% on EX, of the 10 the export shows unless something later may have changed it."""
    got = go(tmp, {"N05": price or move(EX, 100.0, 90.0)}, rows=[("N05", "Dividend - 100%", EX), *rows], **terms)
    return got, [x["face_value"] for x in got.loaded.face_values]


@pytest.mark.parametrize("change", [dict(source=""), dict(kind="bonus", count_unchanged="letter"), dict(continuing=False)])
def test_links_that_do_not_change_the_face_value(tmp_path, change):
    known = {**link("INEOLD", "INEN05", at(EX, 9), "face_value", count_unchanged="letter"), **change}
    got, face = per_cent(tmp_path, isin_links=[known])
    assert face == [10.0] and got.returns == FLAT


def test_a_split_row_more_than_60_days_before_the_link_does_not_date_it(tmp_path):
    split = next(d for d in DAYS if d >= EX and d + timedelta(61) in DAYS)
    day = split + timedelta(61)
    price = {d: 100.0 if d < EXEC[0] else 80.0 if d < split else 40.0 for d in DAYS}
    got = go(tmp_path, {"N05": price}, rows=[("N05", "Dividend - 100%", EXEC[0]), ("N05", "Face Value Split From Rs 20 To Rs 10", split)],
             isin_links=[link("INEOLD", "INEN05", day, "face_value", count_unchanged="letter")])
    assert [x["face_value"] for x in got.loaded.face_values] == [None] and Reason.MISSING_TERMS in got.reasons


def test_a_typed_bonus_does_not_change_the_face_value(tmp_path):
    ex = at(EX, 9)
    bonus = {"symbol": "N05", "kind": "bonus", "ex_date": iso(ex), "source": "x", "a": 1, "b": 1}
    got, face = per_cent(tmp_path, price={d: 100.0 if d < EX else 90.0 if d < ex else 45.0 for d in DAYS}, actions=[bonus])
    assert face == [10.0] and got.returns == FLAT


def test_a_typed_split_that_quotes_its_row_leaves_the_face_value_known(tmp_path):
    # 100% of 20 on EX, then a split 20 -> 10 that is both a row and a record
    ex, row = at(EX, 9), "Face Value Split From Rs 20 To Rs 10"
    record = {"symbol": "N05", "kind": "split", "ex_date": iso(ex), "source": "x", "old_shares": 10, "new_shares": 20, "row": row}
    got, face = per_cent(tmp_path, [("N05", row, ex)], price={d: 100.0 if d < EX else 80.0 if d < ex else 40.0 for d in DAYS}, actions=[record])
    assert face == [20.0] and got.returns == FLAT


def test_a_typed_split_before_the_dividend_leaves_the_face_value_known(tmp_path):
    ex = at(EX, -9)
    record = {"symbol": "N05", "kind": "split", "ex_date": iso(ex), "source": "x", "old_shares": 10, "new_shares": 20}
    got, face = per_cent(tmp_path, price={d: 100.0 if d < ex else 50.0 if d < EX else 40.0 for d in DAYS}, actions=[record])
    assert face == [10.0] and got.returns == FLAT


def test_a_reduction_without_a_date_leaves_the_face_value_known(tmp_path):
    record = {x: v for x, v in paid_out(STOP, "N05", kind="reduction", ratio=1.0, share_date=iso(STOP)).items() if x != "effective"}
    price = {d: p for d, p in move(EX, 100.0, 90.0).items() if d < STOP}
    _, face = per_cent(tmp_path, price=price, cessations=[{**record, "suspended": iso(STOP)}, suspension()])
    assert face == [10.0]


@pytest.mark.parametrize("kind, known", [("reduction", False), ("cash", True)])
def test_a_ledger_reduction_after_the_dividend_hides_the_face_value(tmp_path, kind, known):
    # the terms are dated before the dividend, the record takes effect after it
    record = paid_out(STOP, "N05", kind=kind, terms_dated=iso(at(EX, -5)), cash_per_share=90.0,
                      **(dict(ratio=1.0, share_date=iso(STOP)) if kind == "reduction" else {}))
    price = {d: p for d, p in move(EX, 100.0, 90.0).items() if d < STOP}
    _, face = per_cent(tmp_path, price=price, cessations=[record, suspension()])
    assert face == [10.0 if known else None]


def test_a_split_row_a_record_gives_to_the_other_company_does_not_hide_the_face_value(tmp_path):
    # Gamma's name fits neither company of N10; the record says that the row is Alpha's, so Beta's face value is known
    on, row = at(EX, 9), "Face Value Split From Rs 20 To Rs 10"
    record = {"symbol": "N10", "isin": "INEA", "kind": NOT_PAID, "ex_date": iso(on), "source": "letter", "row": row}
    got = handed_on(tmp_path, [("N10", "Dividend - 100%", EX, "Beta Ltd."), ("N10", row, on, "Gamma Ltd.")], beta=move(EX, 100.0, 90.0),
                    actions=[record])
    assert [x["face_value"] for x in got.loaded.face_values] == [10.0] and got.returns == FLAT


def test_a_split_after_the_coverage_tells_the_face_value_before_it(tmp_path):
    # 10 is the face value since 2023; on EX it was 20, so 100% is 20
    got, face = per_cent(tmp_path, [("N05", "Face Value Split From Rs 20 To Rs 10", ac.COVERAGE[1] + timedelta(40))],
                         price=move(EX, 100.0, 80.0),
                         spans={"actions/nse.csv": {"to": "2024-06-30", "retrieved": "2024-06-30"}})
    assert face == [20.0] and got.returns == FLAT


def test_a_meeting_of_a_company_nobody_knows_does_not_hide_the_face_value(tmp_path):
    got = handed_on(tmp_path, [("N10", "Dividend - 100%", EX, "Beta Ltd."), ("N10", "Annual General Meeting", at(EX, 9), "Gamma Ltd.")],
                    beta=move(EX, 100.0, 90.0))
    assert got.returns == FLAT


# ------------------------------------------------------------ typed records beside rows

def test_two_records_for_a_dated_and_an_undated_row_of_one_text(tmp_path):
    got = go(tmp_path, {"N05": move(EX, 100.0, 80.0)}, rows=[("N05", DIV, None), ("N05", DIV, EX)], actions=[CLEARS, NOTHING])
    assert got.returns == FLAT


def test_a_record_of_an_undated_row_on_the_day_of_a_meeting(tmp_path):
    got = go(tmp_path, {"N05": move(EX, 100.0, 80.0)}, rows=[("N05", DIV, None), ("N05", "Annual General Meeting", EX)], actions=[CLEARS])
    assert got.returns == FLAT


@pytest.mark.parametrize("row, record", [
    ("Dividend - Rs 8 Per Share/ Bonus 1:4", dict(kind="bonus", a=1, b=4, row="Dividend - Rs 8 Per Share/ Bonus 1:4", part="Bonus 1:4")),
    (DIV, dict(kind="dividend", amount=20.0))])
def test_a_record_that_says_what_the_text_says_is_reported_as_agreeing(tmp_path, row, record):
    typed = {"symbol": "N05", "ex_date": iso(EX), "source": "x", **record}
    (seen,) = go(tmp_path, rows=[("N05", row, EX)], actions=[typed]).loaded.text_overrides
    assert (seen["row"], seen["disagrees"], len(seen["typed"]), len(seen["text"])) == (row, False, 1, 1)


def test_two_rows_of_one_event_with_other_numbers_are_one_bonus(tmp_path):
    got = go(tmp_path, {"N05": move(EX, 100.0, 80.0)}, rows=[("N05", "Bonus 1:4", EX), ("N05", "Bonus 2:8", EX)])
    assert got.returns == FLAT


def test_a_record_of_the_dated_row_of_two_beside_another_dividend(tmp_path):
    # one text dated and undated, and a record for each: 20 on EX. The special dividend beside them is another 5
    row = "Interim Dividend - Rs 20 Per Share"
    got = go(tmp_path, {"N05": move(EX, 100.0, 75.0)}, rows=[("N05", row, None), ("N05", row, EX), ("N05", "Special Dividend - Rs 5 Per Share", EX)],
             actions=[{**CLEARS, "row": row, "component": "interim"}, {**NOTHING, "row": row}])
    assert got.returns == FLAT


def test_an_open_case_reaches_the_company_its_symbol_led_from_on_its_date(tmp_path):
    # INEA is N10 until STOP, INEB from 25 sessions later and NQ after the data; the case under NQ begins while INEA was N10
    later = at(STOP, 25)
    case = {"security": "NQ", "event": "scheme", "missing": "the ratio", "from": iso(EX), "source": "s"}
    got = go(tmp_path, {"N10": {d: 100.0 for d in DAYS if d < STOP or d >= later}}, isins={"N10": "INEB"}, changes=changed(("N10", "NQ", AFTER)),
             renames=[(",INEB,", ",INEA,", lambda d: d < later)], isin_links=[link("INEA", "INEB", later, continuing=False)],
             cessations=[paid_out(STOP, "N10", isin="INEA"), suspension(s="N10", isin="INEA")], open_cases=[case])
    assert set(got.loaded.open_cases) == {"INEA", "INEB"}
