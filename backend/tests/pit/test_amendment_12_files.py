"""
Amendment 12 from the files up: which company a row, record or problem means, and what a missing link hides.

60 names flat at 100 in the lists; the benchmark holds them all. Returns are in units of one name's weight.
"""
import json
import zipfile
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from experiments.pit import identity as idn
from experiments.pit import loader, runner, simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.inputs import Config

from .archive_helpers import DAYS, NAMES, WINDOW, universe_file, write_archive
from .test_amendment_10_files import EXEC, I, LISTED, MARK, RANK, STOP, iso, name, rehash, rewrite, swap

FREE = Config(top_divisor=1, spread_bps=0, k_impact=0, stt_rate=0)
DIV = "Dividend - Rs 20 Per Share"
BAD = "Fv Chng Frm 10 To 5 As Per Orders"
EX = DAYS[I[EXEC[0]] + 4]
AFTER = date(2014, 3, 3)  # after the data


def at(day, k):
    return DAYS[I[day] + k]


def flat(p=100.0):
    return {d: p for d in DAYS}


def until(day, p=100.0):
    return {d: p for d in DAYS if d < day}


def since(day, p=100.0):
    return {d: p for d in DAYS if d >= day}


def move(day, a, b):
    return {d: a if d < day else b for d in DAYS}


def changed(*changes):
    return "".join(f"x,{a},{b},{d:%d-%b-%Y}\n" for a, b, d in changes)


def go(tmp, series=(), changes="", renames=(), rows=(), names=(), isins=None, edit=None, spans=None, **terms):
    """
    renames: (old text, new text, days) in the price files; names: {symbol: company name} on every list;
    rows: (symbol, PURPOSE, ex-date or None for "-", [company name]).
    """
    tmp.mkdir(exist_ok=True)
    dated = [r for r in rows if r[2]]
    root = write_archive(tmp / "a", {**{s: flat() for s in NAMES}, **dict(series)}, export_rows=dated, changes=changes,
                         isins=isins, terms=terms)
    path = root / "actions" / "nse.csv"
    path.write_text(path.read_text() + "".join(
        f'"{s}","{(company or [s + " Company Ltd."])[0]}","EQ","{p}","10","-","-","-","-"\n' for s, p, d, *company in rows if not d))
    for old, new, when in renames:
        for d in filter(when, DAYS):
            rewrite(root / "bhavcopy" / name(d), d, old, new)
    for f in (root / "lists").iterdir() if names else ():
        with zipfile.ZipFile(f) as z:
            inner = z.namelist()[0]
            text = z.read(inner).decode()
        for s, company in dict(names).items():
            text = text.replace(f",{s},{s} Company Ltd.,", f",{s},{company},")
        with zipfile.ZipFile(f, "w") as z:
            z.writestr(inner, text)
    if edit:
        edit(root)
    rehash(root)
    if spans:
        manifest = json.loads((root / "MANIFEST.json").read_text())
        manifest["files"] = [{**f, **spans.get(f["path"], {})} for f in manifest["files"]]
        (root / "MANIFEST.json").write_text(json.dumps(manifest))
    loaded = loader.load(root, universe_file(tmp, NAMES[:55]), WINDOW)
    prepared = runner.Prepared(loaded, Config())
    stop, listed = prepared.gate()
    out = SimpleNamespace(loaded=loaded, prepared=prepared, reasons={p.reason for p in stop}, stop=stop, listed=listed, returns=None)
    if not stop:
        data = prepared.data["point_in_time"]
        out.returns = [round(x * 60 / 0.995, 6) + 0 for x in simulator.simulate(data.m, FREE, data=data).returns]
    return out


FLAT = [0] * 5


def suspension(day=STOP, s="N05", **kw):
    return {"security": s, "kind": "suspension", "source": "n", "effective": iso(day), **kw}


def plain(**kw):
    return {"security": "N05", "kind": "swap", "source": "s", "effective": iso(STOP), "ratio": 1.0, "acquirer": "ACQ",
            "share_date": iso(STOP), "terms_dated": iso(at(STOP, -30)), **kw}


def link(old, new, day, kind="scheme", **kw):
    return {"old": old, "new": new, "effective": iso(day), "kind": kind, "source": "x", **kw}


# ------------------------------------------------------------ 2 and 3: the acquirer

def test_an_unreadable_acquirer_row_since_the_terms_of_a_plain_swap(tmp_path):
    late = plain(share_date=iso(at(MARK, 9)))  # never delivered, so the acquirer is never held
    got = go(tmp_path, {"N05": until(STOP), "ACQ": flat()}, rows=[("ACQ", BAD, at(STOP, -10))], cessations=[late, suspension()])
    assert got.reasons == {Reason.UNREADABLE_PURPOSE}
    got = go(tmp_path / "b", {"N05": until(STOP), "ACQ": flat()}, rows=[("ACQ", BAD, at(STOP, -31))], cessations=[late, suspension()])
    assert got.returns == FLAT  # older than the terms


def test_the_acquirer_is_who_has_the_symbol_on_the_effective_session(tmp_path):
    # suspended on STOP, effective 12 sessions later; in between ACQ passes from a company worth 60 to one worth 100
    first, then, effective = at(STOP, 3), at(STOP, 6), at(STOP, 12)
    got = go(tmp_path, {"N05": until(STOP), "PN": flat(60.0), "ACQ": flat()}, isins={"PN": "INEP", "ACQ": "INEQ"},
             changes=changed(("ACQ", "PN", first), ("QO", "ACQ", then)),
             renames=[("\nACQ,", "\nQO,", lambda d: d < then), ("\nPN,", "\nACQ,", lambda d: d < first)],
             cessations=[plain(suspended=iso(STOP), effective=iso(effective), share_date=iso(effective)), suspension()])
    assert got.returns == FLAT


# ------------------------------------------------------------ 4, 5, 14: which company a symbol means

A_LEAVES, B_TAKES = at(EXEC[1], -6), at(EXEC[1], 2)


def handed_on(tmp, rows=(), names=(("N10", "Alpha Ltd."), ("N20", "Beta Ltd.")), beta=None, edit=None, **terms):
    """N10 is Alpha (INEA) until it becomes AN; Beta (INEB), N20 until then, takes N10 some days later."""
    return go(tmp, {"AN": flat(), "N10": beta or move(EX, 100.0, 80.0), "N20": {}}, isins={"AN": "INEA", "N10": "INEB"},
              names=names, changes=changed(("N10", "AN", A_LEAVES), ("N20", "N10", B_TAKES)), edit=edit,
              renames=[("\nN10,", "\nN20,", lambda d: d < B_TAKES), ("\nAN,", "\nN10,", lambda d: d < A_LEAVES)], rows=rows, **terms)


def test_a_row_under_a_later_symbol_is_the_company_s_its_name_says(tmp_path):
    got = handed_on(tmp_path, [("N10", DIV, EX, "Beta Ltd.")])
    assert [a.amount for a in got.loaded.actions["INEB"]] == [20.0] and not got.loaded.actions.get("INEA")
    assert got.returns == FLAT


def test_a_row_whose_name_fits_no_holder_aborts(tmp_path):
    got = handed_on(tmp_path, [("N10", DIV, EX, "Gamma Ltd.")])
    assert Reason.UNMATCHED_SYMBOL in got.reasons


def test_a_row_that_says_nothing_needs_no_owner(tmp_path):
    got = handed_on(tmp_path, [("N10", "Annual General Meeting", EX, "Gamma Ltd.")], beta=flat())
    assert got.returns == FLAT and [r["company"] for r in got.loaded.logged_rows] == ["Gamma Ltd."]


def one_list_only(root):
    """Alpha is on no list: N10 is listed only once Beta has it, N20 only before."""
    for f in (root / "lists").iterdir():
        with zipfile.ZipFile(f) as z:
            inner = z.namelist()[0]
            text = z.read(inner).decode()
        gone, stays = ("N10", "N20") if f.name in ("indices_dataApr2013.zip", "indices_dataMay2013.zip") else ("N20", "N10")
        text = text.replace(f",{gone},{gone} Company Ltd.,", ",Z900,Zed Ltd.,").replace(f",{stays},{stays} Company Ltd.,", f",{stays},Beta Ltd.,")
        with zipfile.ZipFile(f, "w") as z:
            z.writestr(inner, text)


@pytest.mark.parametrize("purpose, company, reason", [(BAD, "Beta Ltd.", Reason.UNREADABLE_PURPOSE), (DIV, "Gamma Ltd.", Reason.UNMATCHED_SYMBOL)])
def test_a_problem_is_the_company_s_it_was_found_on(tmp_path, purpose, company, reason):
    got = handed_on(tmp_path, [("N10", purpose, EX, company)], names=(), beta=flat(), edit=one_list_only)
    assert "INEA" not in got.prepared.walks["point_in_time"].held and reason in got.reasons


def dividend(**kw):
    return {"symbol": "N10", "kind": "dividend", "ex_date": iso(EX), "source": "x", "amount": 20.0, **kw}


def test_a_typed_record_states_its_isin_or_quotes_its_row_or_aborts(tmp_path):
    assert Reason.UNMATCHED_SYMBOL in handed_on(tmp_path, actions=[dividend()]).reasons
    got = handed_on(tmp_path / "b", actions=[dividend(isin="INEB")])
    assert got.returns == FLAT and not got.loaded.actions.get("INEA")
    row = "Dividend - Rs 19 Per Share"  # the record corrects the row
    got = handed_on(tmp_path / "c", [("N10", row, EX, "Beta Ltd.")], actions=[dividend(row=row)])
    assert got.returns == FLAT and not got.loaded.actions.get("INEA")


def test_a_typed_record_with_an_isin_settles_the_row_it_quotes(tmp_path):
    row = [("N10", DIV, EX, "Gamma Ltd.")]
    assert handed_on(tmp_path, row, actions=[dividend(row=DIV, isin="INEB")]).returns == FLAT
    # the row is Alpha's by name, the record says Beta: two documents disagree
    row = [("N10", DIV, EX, "Alpha Ltd.")]
    assert Reason.UNMATCHED_SYMBOL in handed_on(tmp_path / "b", row, actions=[dividend(row=DIV, isin="INEB")]).reasons


@pytest.mark.parametrize("terms, reason", [
    (dict(actions=[dividend(symbol="QQ", isin="INEN20", kind="no_effect_scheme", row=DIV, source="")]), Reason.UNDOCUMENTED_EVENT),
    (dict(confirmations=[{"symbol": "QQ", "isin": "INEN20", "ex_date": iso(EX), "flag": "dividend_over_20pct"}]), Reason.MISSING_TERMS),
    (dict(cessations=[{"security": "QQ", "isin": "INEN20", "kind": "reduction", "source": "s", "effective": iso(EX)}]), Reason.MISSING_TERMS),
    (dict(cessations=[{"security": "QQ", "isin": "INEN20", "kind": "cancelled", "source": "", "effective": iso(EX)}]), Reason.MISSING_TERMS)])
def test_a_faulty_record_under_a_reused_symbol_aborts_for_the_company_it_is_about(tmp_path, terms, reason):
    # QQ was another company's on that date, which is on no list; the record is about N20, which becomes QQ and then QZ after the data
    got = go(tmp_path, {"AN": flat()}, changes=changed(("QQ", "AN", A_LEAVES), ("N20", "QQ", AFTER), ("QQ", "QZ", AFTER + timedelta(30))),
             renames=[("\nAN,", "\nQQ,", lambda d: d < A_LEAVES)], **terms)
    assert reason in got.reasons


def test_two_successors_are_a_problem_of_the_company_they_follow():
    links = [idn.IsinLink("INEB", new, DAYS[9], "face_value", "s") for new in ("INEX", "INEY")]
    found = idn.build_chains([(DAYS[0], "N10", "INEB")], idn.SymbolChanges([]), links).problems
    assert [(p.reason, p.security) for p in found] == [(Reason.MULTIPLE_SUCCESSORS, "INEB")]


@pytest.mark.parametrize("isin", ["INENOBODY", "INEN07"])
def test_an_isin_that_never_had_the_symbol_matches_nothing(tmp_path, isin):
    assert Reason.UNMATCHED_ACTION_ROW in handed_on(tmp_path, actions=[dividend(isin=isin)]).reasons


@pytest.mark.parametrize("isin", ["", 5, None])
def test_an_ill_formed_isin_is_a_schema_error(tmp_path, isin):
    with pytest.raises(PitAbort) as exc:
        handed_on(tmp_path, actions=[dividend(isin=isin)])
    assert {p.reason for p in exc.value.problems} == {Reason.SCHEMA}


def test_a_stated_isin_that_never_had_the_symbol_takes_no_row(tmp_path):
    row = [("N10", DIV, EX, "Gamma Ltd.")]
    got = handed_on(tmp_path, row, names=(), beta=flat(), edit=one_list_only, actions=[dividend(row=DIV, isin="INEN07")])
    assert not got.loaded.actions.get("INEN07") and got.reasons >= {Reason.UNMATCHED_SYMBOL, Reason.UNMATCHED_ACTION_ROW}


def test_an_ill_formed_date_beside_an_isin_is_a_schema_error(tmp_path):
    with pytest.raises(PitAbort) as exc:
        handed_on(tmp_path, [("N10", DIV, EX, "Beta Ltd.")], actions=[dividend(row=DIV, isin="INEB", ex_date="soon")])
    assert {p.reason for p in exc.value.problems} == {Reason.SCHEMA}


def test_ledger_records_under_a_reused_symbol_state_their_isin(tmp_path):
    cash = {"security": "N10", "kind": "cash", "source": "s", "effective": iso(STOP), "cash_per_share": 100.0,
            "cash_date": iso(STOP), "terms_dated": iso(at(STOP, -9))}
    records = lambda **kw: [{**cash, **kw}, suspension(s="N10", **kw)]
    ends = lambda tmp, **kw: handed_on(tmp, beta=until(STOP), cessations=records(**kw))
    assert Reason.UNMATCHED_SYMBOL in ends(tmp_path).reasons
    got = ends(tmp_path / "b", isin="INEB")
    assert got.returns == FLAT and set(got.loaded.cessations) == {"INEB"}


def test_reviews_and_confirmations_under_a_reused_symbol_state_their_isin(tmp_path):
    big = move(EX, 100.0, 75.0)  # a dividend of 25 on 100 needs a confirmation
    row = [("N10", "Dividend - Rs 25 Per Share", EX, "Beta Ltd.")]
    note = {"symbol": "N10", "ex_date": iso(EX), "flag": "dividend_over_20pct", "source": "c"}
    assert Reason.UNMATCHED_SYMBOL in handed_on(tmp_path, row, beta=big, confirmations=[note]).reasons
    assert handed_on(tmp_path / "b", row, beta=big, confirmations=[{**note, "isin": "INEB"}]).returns == FLAT
    review = {"symbol": "N10", "date": iso(EX), "result": "no_missing_action", "finding": "no action found",
              "files": [{"name": "a", "sha256": "0" * 64}]}
    jump = move(EX, 100.0, 40.0)
    assert Reason.UNMATCHED_SYMBOL in handed_on(tmp_path / "c", beta=jump, reviews=[review]).reasons
    assert handed_on(tmp_path / "d", beta=jump, reviews=[{**review, "isin": "INEB"}]).returns[0] == pytest.approx(-0.6)


def test_a_percentage_dividend_uses_the_face_value_history_of_its_own_company(tmp_path):
    # both have a face value of 10 today; Alpha's was 20 until a split under N10, Beta's always 10
    split = at(EX, 6)
    rows = [("N10", "Dividend - 100%", EX, "Beta Ltd."), ("N10", "Face Value Split From Rs 20 To Rs 10", split, "Alpha Ltd.")]
    got = go(tmp_path, {"AN": move(split, 100.0, 50.0), "N10": move(EX, 100.0, 90.0), "N20": {}}, isins={"AN": "INEA", "N10": "INEB"},
             names=(("N10", "Alpha Ltd."), ("N20", "Beta Ltd.")), changes=changed(("N10", "AN", A_LEAVES), ("N20", "N10", B_TAKES)),
             renames=[("\nN10,", "\nN20,", lambda d: d < B_TAKES), ("\nAN,", "\nN10,", lambda d: d < A_LEAVES)], rows=rows)
    assert got.returns == FLAT


@pytest.mark.parametrize("row", [None, "Face Value Split From Rs 20 To Rs 10"])
def test_a_percentage_dividend_before_a_split_that_only_a_typed_record_dates(tmp_path, row):
    split = at(EX, 6)
    price = {d: 100.0 if d < EX else 80.0 if d < split else 40.0 for d in DAYS}
    typed = {"symbol": "N05", "kind": "split", "ex_date": iso(split), "source": "x", "old_shares": 1, "new_shares": 2}
    rows = [("N05", "Dividend - 100%", EX)]
    got = go(tmp_path, {"N05": price}, rows=rows + ([("N05", row, None)] if row else []), actions=[{**typed, "row": row} if row else typed])
    assert Reason.MISSING_TERMS in got.reasons  # 100% of 20, not of the 10 the export shows today
    got = go(tmp_path / "b", {"N05": price}, rows=[*rows, ("N05", "Face Value Split From Rs 20 To Rs 10", split)], actions=[typed])
    assert got.returns == FLAT


NEW_FROM = at(STOP, 25)


def test_a_symbol_that_passes_to_a_new_company_with_no_change_on_file(tmp_path):
    """INEA trades as N10 until STOP and is paid 100; INEB trades as N10 from 25 sessions later."""
    def ends(tmp, rows=(), **terms):
        paid = {"security": "N10", "isin": "INEA", "kind": "cash", "source": "s", "effective": iso(STOP), "cash_per_share": 100.0,
                "cash_date": iso(STOP), "terms_dated": iso(at(STOP, -5))}
        return go(tmp, {"N10": {d: 100.0 for d in DAYS if d < STOP or d >= NEW_FROM}}, isins={"N10": "INEB"}, rows=rows,
                  renames=[(",INEB,", ",INEA,", lambda d: d < NEW_FROM)], isin_links=[link("INEA", "INEB", NEW_FROM, continuing=False)],
                  cessations=[paid, suspension(s="N10", isin="INEA")], **terms)

    assert ends(tmp_path).returns == FLAT
    assert Reason.UNMATCHED_SYMBOL in ends(tmp_path / "b", [("N10", DIV, EX, "Newer Ltd.")]).reasons
    # both are "N10 Company Ltd." on the lists: the one that traded that day
    assert ends(tmp_path / "c", [("N10", DIV, EX)]).returns[0] == pytest.approx(0.25)


def test_a_company_with_no_known_name_that_traded_that_day_is_not_ruled_out(tmp_path):
    """Alpha fits by name but had stopped for good; the company trading as N10 that day is on no list."""
    day = at(NEW_FROM, 6)

    def lists(root):
        for f in (root / "lists").iterdir():
            if f.name not in ("indices_dataApr2013.zip", "indices_dataMay2013.zip"):
                with zipfile.ZipFile(f) as z:
                    inner = z.namelist()[0]
                    text = z.read(inner).decode().replace(",N10,N10 Company Ltd.,", ",Z900,Zed Ltd.,")
                with zipfile.ZipFile(f, "w") as z:
                    z.writestr(inner, text)
    got = go(tmp_path, {"N10": {d: 100.0 for d in DAYS if d < STOP or d >= NEW_FROM}}, isins={"N10": "INEB"}, edit=lists,
             rows=[("N10", DIV, day)], renames=[(",INEB,", ",INEA,", lambda d: d < NEW_FROM)],
             isin_links=[link("INEA", "INEB", NEW_FROM, continuing=False)],
             cessations=[{"security": "N10", "isin": "INEA", "kind": "cancelled", "source": "s", "effective": iso(STOP)}])
    assert "INEA" not in got.loaded.actions or not got.loaded.actions["INEA"]
    assert Reason.UNMATCHED_SYMBOL in {p.reason for p in got.stop + got.listed}


def test_a_company_that_takes_a_symbol_after_its_holder_left_it_may_be_meant_by_the_holder_s_next_one(tmp_path):
    # N05 becomes R1, then N06 becomes N05: both had N05, an earlier symbol of R1, so a record under R1 needs its ISIN (answer 2)
    first, then = at(EXEC[0], -20), at(EXEC[0], -12)

    def paid(tmp, **isin):
        return go(tmp, {"N05": until(STOP)}, names={}, changes=changed(("N05", "R1", first), ("N06", "N05", then)), renames=[
            ("\nN05,", "\nR1,", lambda d: d >= first), ("\nN06,", "\nN05,", lambda d: d >= then)], cessations=[
            {"security": "R1", "kind": "cash", "source": "s", "effective": iso(STOP), "cash_per_share": 100.0, "cash_date": iso(STOP),
             "terms_dated": iso(at(STOP, -9)), **isin}, suspension(s="R1", **isin)])
    got = paid(tmp_path, isin="INEN05")
    assert set(got.loaded.cessations) == {"INEN05"} and got.returns == FLAT
    assert Reason.UNMATCHED_SYMBOL in paid(tmp_path / "b").reasons


def test_a_symbol_taken_after_the_data_counts_as_held(tmp_path):
    """The acquirer NEWCO becomes NEWQ after the data and N10 takes NEWCO: a row of N10's under NEWCO."""
    row = [("NEWCO", DIV, at(LISTED, 6), "N10 Company Ltd.")]
    got = go(tmp_path, {"N05": until(STOP), "NEWCO": since(LISTED), "N10": move(at(LISTED, 6), 100.0, 80.0)}, rows=row,
             changes=changed(("NEWCO", "NEWQ", AFTER), ("N10", "NEWCO", AFTER + timedelta(30))),
             cessations=[swap(share_date=iso(LISTED)), suspension()])
    assert got.returns == FLAT and "INENEWCO" not in {s for s, v in got.loaded.actions.items() if v}


# ------------------------------------------------------------ 5: missing links

@pytest.mark.parametrize("day, stops", [(at(MARK, -6), []), (STOP, []), (STOP, [suspension()])])
def test_a_rename_no_file_has_aborts(tmp_path, day, stops):
    got = go(tmp_path, renames=[("\nN05,", "\nZZZ,", lambda d: d >= day)], cessations=stops)
    assert Reason.UNMATCHED_SYMBOL in got.reasons


@pytest.mark.parametrize("off, ok", [(0, True), (3, False), (-3, False)])
def test_a_rename_on_file_with_another_date_aborts(tmp_path, off, ok):
    got = go(tmp_path, renames=[("\nN05,", "\nZZZ,", lambda d: d >= STOP)], changes=changed(("N05", "ZZZ", at(STOP, off))))
    assert (got.returns == FLAT) if ok else (Reason.UNMATCHED_SYMBOL in got.reasons)


def test_a_missing_rename_before_the_name_is_ranked_aborts(tmp_path):
    # OLDZ becomes N05 60 sessions before the first rank date; under N05 alone it has too few closes to be ranked
    day = at(RANK[0], -60)
    renames = [("\nN05,", "\nOLDZ,", lambda d: d < day)]
    assert Reason.UNMATCHED_SYMBOL in go(tmp_path, renames=renames).reasons
    assert go(tmp_path / "b", renames=renames, changes=changed(("OLDZ", "N05", day))).returns == FLAT


def test_a_missing_rename_of_a_name_nobody_holds_or_lists_is_not_in_scope(tmp_path):
    got = go(tmp_path, {"XX": until(STOP), "YY": since(STOP)}, isins={"XX": "INEX", "YY": "INEX"})
    assert got.returns == FLAT


def test_a_dark_spell_across_a_rename_on_file(tmp_path):
    got = go(tmp_path, {"N05": {d: 100.0 for d in DAYS if d < STOP or d >= at(STOP, 9)}}, cessations=[suspension()],
             renames=[("\nN05,", "\nZZZ,", lambda d: d >= STOP)], changes=changed(("N05", "ZZZ", at(STOP, 4))))
    assert got.returns == FLAT


def test_a_new_company_under_the_old_symbol_is_never_a_swap_into_itself(tmp_path):
    day = at(MARK, -4)
    got = go(tmp_path, {"N05": {d: 100.0 for d in DAYS if not day <= d < at(MARK, 3)}},
             renames=[(",INEN05,", ",INENEW,", lambda d: d >= day)], isin_links=[link("INEN05", "INENEW", at(MARK, 3), continuing=False)],
             cessations=[plain(acquirer="N05", isin="INEN05", effective=iso(day), share_date=iso(day)), suspension(day, isin="INEN05")])
    assert Reason.NO_ACQUIRER_CLOSE in got.reasons


def in_bz(root, day=at(MARK, -6)):
    for d in (d for d in DAYS if d >= day):
        rewrite(root / "bhavcopy" / name(d), d, "\nN05,EQ,", "\nN05,BZ,")
        rewrite(root / "bhavcopy" / name(d), d, ",INEN05,", ",INENEW,")


def test_a_new_isin_that_trades_only_in_bz_is_an_isin_change(tmp_path):
    assert Reason.UNEXPLAINED_ISIN_CHANGE in go(tmp_path, edit=in_bz).reasons
    got = go(tmp_path / "b", edit=in_bz, isin_links=[link("INEN05", "INENEW", at(MARK, -6), "face_value", count_unchanged="circular")])
    assert got.returns == FLAT


# ------------------------------------------------------------ 6: rows with ex-date "-"

UNDATED = [("N05", DIV, None)]
CLEARS = {"symbol": "N05", "kind": "dividend", "ex_date": iso(EX), "source": "letter", "amount": 20.0, "row": DIV}
NOTHING = {"symbol": "N05", "kind": "no_effect_scheme", "source": "letter", "row": DIV}


@pytest.mark.parametrize("rows, records, stops", [
    (UNDATED, [], True), ([("N05", BAD, None)], [], True), ([("N05", "Annual General Meeting", None)], [], False),
    (UNDATED, [CLEARS], False), (UNDATED, [NOTHING], False), (UNDATED, [{**NOTHING, "row": "Dividend - Rs 2 Per Share", "ex_date": iso(EX)}], True),
    (UNDATED * 2, [CLEARS], True), (UNDATED * 2, [CLEARS, NOTHING], False),
    (UNDATED + [("N05", DIV, EX)], [CLEARS], True),       # it quotes the dated row
    ([("QQ", DIV, None)], [], False)])
def test_a_row_without_an_ex_date(tmp_path, rows, records, stops):
    pays = any(r is CLEARS for r in records)
    got = go(tmp_path, {"N05": move(EX, 100.0, 80.0) if pays else flat()}, rows=rows, actions=records)
    assert len(got.loaded.logged_rows) == sum(not r[2] for r in rows)
    if stops:
        assert Reason.UNDOCUMENTED_EVENT in got.reasons
    else:
        assert got.returns == FLAT


def test_a_no_effect_record_without_a_source_clears_nothing(tmp_path):
    got = go(tmp_path, rows=UNDATED, actions=[{**NOTHING, "source": ""}])
    assert Reason.UNDOCUMENTED_EVENT in got.reasons


def test_an_undated_row_of_a_name_out_of_scope_or_in_a_later_export(tmp_path):
    got = go(tmp_path, {"XX": flat()}, rows=[("XX", DIV, None)])
    assert got.returns == FLAT and len(got.loaded.logged_rows) == 1

    def second(root):
        (root / "actions" / "late.csv").write_bytes((root / "actions" / "nse.csv").read_bytes())
        (root / "actions" / "nse.csv").write_text((root / "actions" / "nse.csv").read_text().splitlines()[0] + "\n")
        manifest = json.loads((root / "MANIFEST.json").read_text())
        manifest["files"].append({"path": "actions/late.csv", "sha256": "", "from": "2023-04-01", "to": "2024-03-31", "retrieved": "2024-03-31"})
        (root / "MANIFEST.json").write_text(json.dumps(manifest))
    got = go(tmp_path / "b", rows=UNDATED, edit=second)
    assert got.returns == FLAT and len(got.loaded.logged_rows) == 1
    got = go(tmp_path / "c", rows=UNDATED, edit=second, spans={"actions/late.csv": {"from": "2023-03-31"}})
    assert Reason.UNDOCUMENTED_EVENT in got.reasons


def test_an_undated_row_under_a_reused_symbol_reaches_everyone_it_can_mean(tmp_path):
    got = handed_on(tmp_path, [("N10", DIV, None, "Gamma Ltd.")], names=(), beta=flat(), edit=one_list_only)
    assert Reason.UNDOCUMENTED_EVENT in got.reasons


def test_an_undated_row_beside_a_second_security(tmp_path):
    part = {"type": "security", "isin": "INEPREF", "series": "P1", "units": 1.0, "source": "p", "payments": []}
    paid = {"security": "N05", "kind": "cash", "source": "s", "effective": iso(STOP), "cash_per_share": 100.0,
            "cash_date": iso(STOP), "terms_dated": iso(at(STOP, -9)), "parts": [part]}

    def pref(root):
        for d in (d for d in DAYS if d >= STOP):
            path = root / "bhavcopy" / name(d)
            with zipfile.ZipFile(path) as z:
                inner = z.namelist()[0]
                text = z.read(inner).decode()
            row = next(x for x in text.splitlines() if x.startswith("N07,EQ,"))
            with zipfile.ZipFile(path, "w") as z:
                z.writestr(inner, text.rstrip("\n") + "\n" + row.replace("N07,EQ", "PREFCO,P1").replace("INEN07", "INEPREF") + "\n")
    got = handed_on(tmp_path, [("N10", DIV, None, "Beta Ltd.")], beta=flat(), edit=pref, cessations=[paid])
    assert [p.security for p in got.stop + got.listed if p.reason is Reason.UNDOCUMENTED_EVENT] == ["INEB"]


def test_an_undated_compound_row_needs_every_part(tmp_path):
    both = "Dividend - Rs 20 Per Share/ Bonus 1:4"
    row, first = [("N05", both, None)], {**CLEARS, "row": both, "part": DIV}
    second = {"symbol": "N05", "kind": "no_effect_scheme", "source": "letter", "row": both, "part": "Bonus 1:4"}
    paid = {"N05": move(EX, 100.0, 80.0)}
    assert Reason.UNDOCUMENTED_EVENT in go(tmp_path, paid, rows=row, actions=[first]).reasons
    assert go(tmp_path / "b", paid, rows=row, actions=[first, second]).returns == FLAT


# ------------------------------------------------------------ 8: compound rows

BOTH = "Dividend - Rs 8 Per Share/ Bonus 1:4"


def quoting(kind, row=BOTH, **kw):
    return {"symbol": "N05", "kind": kind, "ex_date": iso(EX), "source": "x", "row": row, **kw}


NOT_PAID = "no_effect_scheme"


@pytest.mark.parametrize("record, reason", [
    (quoting(NOT_PAID), Reason.MISSING_TERMS), (quoting("dividend", amount=8.0), Reason.MISSING_TERMS),
    (quoting(NOT_PAID, part="Dividend - Rs 9 Per Share"), Reason.MISSING_TERMS),
    (quoting(NOT_PAID, part="Dividend"), Reason.MISSING_TERMS),            # "- Rs 8 Per Share" is left
    (quoting(NOT_PAID, part="Bonus 1:"), Reason.MISSING_TERMS),            # not bounded: "4" is left
    (quoting(NOT_PAID, part="nd - Rs 8 Per Share"), Reason.MISSING_TERMS),
    (quoting("dividend", amount=8.0, part=BOTH), Reason.MISSING_TERMS), (quoting(NOT_PAID, part=BOTH), Reason.MISSING_TERMS)])
def test_a_record_that_does_not_name_its_part_aborts(tmp_path, record, reason):
    assert reason in go(tmp_path, {"N05": move(EX, 100.0, 80.0)}, rows=[("N05", BOTH, EX)], actions=[record]).reasons


def test_the_parts_nobody_names_still_count(tmp_path):
    part = "Dividend - Rs 8 Per Share"
    got = go(tmp_path, {"N05": move(EX, 100.0, 80.0)}, rows=[("N05", BOTH, EX)], actions=[quoting(NOT_PAID, part=part)])
    assert got.returns == FLAT  # the bonus alone: 100 -> 80
    # and the other way round: a dividend of 20, the bonus withdrawn
    got = go(tmp_path / "b", {"N05": move(EX, 100.0, 80.0)}, rows=[("N05", "Dividend - Rs 20 Per Share/ Bonus 1:4", EX)],
             actions=[quoting(NOT_PAID, "Dividend - Rs 20 Per Share/ Bonus 1:4", part="Bonus 1:4")])
    assert got.returns == FLAT


def test_two_records_for_two_parts(tmp_path):
    records = [quoting("dividend", amount=8.0, part="Dividend - Rs 8 Per Share", basis="pre", order=1, announcement="a"),
               quoting("bonus", a=1, b=4, part="Bonus 1:4", order=2)]
    got = go(tmp_path, {"N05": move(EX, 100.0, 73.6)}, rows=[("N05", BOTH, EX)], actions=records)
    assert got.returns == FLAT  # (100 - 8) x 4/5


def test_a_text_that_cannot_be_read(tmp_path):
    half = {"N05": move(EX, 100.0, 50.0)}
    record = quoting("split", BAD, old_shares=1, new_shares=2)
    assert Reason.MISSING_TERMS in go(tmp_path, half, rows=[("N05", BAD, EX)], actions=[record]).reasons
    assert go(tmp_path / "b", half, rows=[("N05", BAD, EX)], actions=[{**record, "part": BAD}]).returns == FLAT
    more = f"{BAD}/ Something Else"
    got = go(tmp_path / "c", half, rows=[("N05", more, EX)], actions=[{**record, "row": more, "part": BAD}])
    assert Reason.MISSING_TERMS in got.reasons
    more = f"{BOTH}/ {BAD}"  # the part alone reads as two events
    got = go(tmp_path / "d", half, rows=[("N05", more, EX)], actions=[quoting("bonus", more, a=1, b=1, part=BOTH), {**record, "row": more, "part": BAD}])
    assert Reason.MISSING_TERMS in got.reasons


def test_a_meeting_beside_one_event(tmp_path):
    row = "Annual General Meeting/Dividend - Rs 19 Per Share"
    paid = {"N05": move(EX, 100.0, 80.0)}
    got = go(tmp_path, paid, rows=[("N05", row, EX)], actions=[quoting("dividend", row, amount=20.0)])
    assert got.returns == FLAT  # one event: no doubt which
    got = go(tmp_path / "b", paid, rows=[("N05", row, EX)], actions=[quoting(NOT_PAID, row)])
    assert Reason.MISSING_TERMS in got.reasons  # the meeting or the dividend?


def test_a_no_effect_record_on_a_single_event_needs_no_part(tmp_path):
    assert go(tmp_path, rows=[("N05", DIV, EX)], actions=[quoting(NOT_PAID, DIV)]).returns == FLAT


# ------------------------------------------------------------ 12: ISIN changes

def relinked(tmp, series, day=EX, kind="bonus", s="N05", records=(), rows=(), **kw):
    return go(tmp, series, rows=rows, renames=[(f",INE{s},", ",INEOLD,", lambda d: d < day)], actions=list(records),
              isin_links=[link("INEOLD", f"INE{s}", day, kind, **kw)])


def test_a_held_name_whose_isin_changes_with_no_action(tmp_path):
    drop = {"N05": move(EX, 100.0, 80.0)}
    assert Reason.MISSING_ACTION in relinked(tmp_path, drop).reasons
    bonus = {"symbol": "N05", "kind": "bonus", "ex_date": iso(EX), "source": "x", "a": 1, "b": 4}
    assert relinked(tmp_path / "b", drop, records=[bonus]).returns == FLAT
    assert relinked(tmp_path / "c", drop, rows=[("N05", "Bonus 1:4", EX)]).returns == FLAT
    assert relinked(tmp_path / "d", {}, count_unchanged="circular").returns == FLAT


@pytest.mark.parametrize("k, stops", [(41, False), (43, True), (0, False)])
def test_the_action_may_be_60_days_from_the_change(tmp_path, k, stops):
    # 41 sessions before is 57 days here, 43 is 61
    day = at(EXEC[2], 2)
    ex = at(day, -k)
    got = relinked(tmp_path, {"N05": move(ex, 100.0, 80.0)}, day, rows=[("N05", "Bonus 1:4", ex)])
    assert (Reason.MISSING_ACTION in got.reasons) is stops, (day - ex).days


@pytest.mark.parametrize("kind, purpose, stops", [("split", "Rights 1:4 @ Premium Rs 0", True), ("split", DIV, True),
                                                  ("demerger", "Demerger", False)])
def test_what_explains_an_isin_change(tmp_path, kind, purpose, stops):
    got = relinked(tmp_path, {"N05": move(EX, 100.0, 80.0)}, kind=kind, rows=[("N05", purpose, EX)])
    assert (Reason.MISSING_ACTION in got.reasons) is stops


def test_a_link_between_isins_that_are_not_loaded(tmp_path):
    got = go(tmp_path, isin_links=[link("INEP", "INEQ", EX, "bonus"), link("INER", "INEN07", EX, "bonus")])
    assert Reason.MISSING_ACTION in got.reasons


@pytest.mark.parametrize("value", ["", " ", True, 5])
def test_an_ill_formed_count_unchanged_is_a_schema_error(tmp_path, value):
    with pytest.raises(PitAbort) as exc:
        relinked(tmp_path, {}, count_unchanged=value)
    assert {p.reason for p in exc.value.problems} == {Reason.SCHEMA}


@pytest.mark.parametrize("k, confirmed, stops", [(2, "", True), (2, "letter", True), (-5, "", True), (-5, "letter", False)])
def test_an_acquirer_whose_isin_changes_with_no_action(tmp_path, k, confirmed, stops):
    day = at(STOP, k)
    late = plain(share_date=iso(at(MARK, 9) if k < 0 else at(STOP, 30)), basis_confirmed=confirmed)
    got = go(tmp_path, {"N05": until(STOP), "ACQ": flat()}, renames=[(",INEACQ,", ",INEOLD,", lambda d: d < day)],
             isin_links=[link("INEOLD", "INEACQ", day, "split")], cessations=[late, suspension()])
    assert (Reason.MISSING_TERMS in got.reasons) if stops else (got.returns == FLAT)


# ------------------------------------------------------------ 13: a name that keeps trading

@pytest.mark.parametrize("kind", ["cash", "cancelled"])
def test_a_record_on_a_name_that_trades_on_under_a_reused_symbol(tmp_path, kind):
    first, then = DAYS[20], DAYS[120]
    record = {"security": "N05", "isin": "INEN05", "kind": kind, "source": "s", "effective": iso(STOP), "terms_dated": iso(at(STOP, -9))}
    if kind == "cash":
        record.update(cash_per_share=10.0, cash_date=iso(STOP))
    got = go(tmp_path, {"XN": flat()}, isins={"XN": "INEX"}, changes=changed(("N05", "XN", first), ("AO", "N05", then)),
             renames=[("\nN05,", "\nAO,", lambda d: d < then), ("\nXN,", "\nN05,", lambda d: d < first)], cessations=[record])
    assert Reason.CONFLICTING_EVIDENCE in got.reasons


# ------------------------------------------------------------ 16: rows before the acquirer lists

SMALL = "Annual General Meeting/Dividend - Rs 0.001 Per Share"


def same_name(tmp, rows, **kw):
    """The new company lists as N05 too, under INENEW and the same company name."""
    return go(tmp, {"N05": {d: 100.0 for d in DAYS if d < STOP or d >= LISTED}}, rows=rows,
              renames=[(",INEN05,", ",INENEW,", lambda d: d >= LISTED)], isin_links=[link("INEN05", "INENEW", LISTED, continuing=False)],
              cessations=[swap(acquirer="N05", isin="INEN05", effective=iso(STOP), share_date=iso(LISTED)), suspension(isin="INEN05")], **kw)


@pytest.mark.parametrize("day, owner", [(at(STOP, -9), "INEN05"), (at(STOP, 2), None), (at(LISTED, 4), "INENEW")])
def test_whose_a_row_is_when_the_new_company_has_the_old_name(tmp_path, day, owner):
    got = same_name(tmp_path, [("N05", SMALL, day)])
    if owner:
        assert got.reasons == set() and [s for s, v in got.loaded.actions.items() if v] == [owner]
    else:
        assert Reason.UNMATCHED_SYMBOL in got.reasons
    assert same_name(tmp_path / "b", [("N05", "Annual General Meeting", day)]).returns == FLAT


def test_a_row_of_the_old_company_under_the_acquirer_s_symbol(tmp_path):
    got = go(tmp_path, {"N05": until(STOP), "NEWCO": since(LISTED)}, changes=changed(("N05", "NEWCO", LISTED)),
             isin_links=[link("INEN05", "INENEWCO", LISTED, continuing=False)], rows=[("NEWCO", SMALL, at(STOP, -9), "N05 Company Ltd.")],
             cessations=[swap(effective=iso(STOP), share_date=iso(LISTED), isin="INEN05"), suspension(isin="INEN05")])
    assert got.reasons == set() and [s for s, v in got.loaded.actions.items() if v] == ["INEN05"]


# ------------------------------------------------------------ found in review

def test_a_record_for_an_undated_row_does_not_replace_a_dated_row(tmp_path):
    special, final = "Special Dividend - Rs 20 Per Share", "Final Dividend - Rs 5 Per Share"
    rows = [("N05", special, None), ("N05", final, EX)]
    record = {**CLEARS, "row": special, "component": "special"}
    price = {"N05": move(EX, 100.0, 75.0)}
    assert Reason.MISSING_TERMS in go(tmp_path, price, rows=rows, actions=[record]).reasons
    second = {**CLEARS, "row": final, "component": "final", "amount": 5.0}
    both = [{**r, "basis": "pre", "order": i, "announcement": "a"} for i, r in enumerate((record, second), 1)]
    assert go(tmp_path / "b", price, rows=rows, actions=both).returns == FLAT


@pytest.mark.parametrize("fault", [dict(source=""), dict(amount=None), dict(amount=0), dict(ex_date=None)])
def test_a_faulty_action_with_an_isin_is_a_problem_of_every_holder(tmp_path, fault):
    # Alpha (INEA) is on no list and Beta is held; the record may just as well be Beta's
    record = {**dividend(row=DIV, isin="INEA"), **fault}
    got = handed_on(tmp_path, [("N10", DIV, EX, "Gamma Ltd.")], names=(), edit=one_list_only, beta=flat(), actions=[record])
    assert got.reasons


@pytest.mark.parametrize("kind, kw, rows", [
    ("capital_reduction", dict(count_unchanged="circular"), []),
    ("face_value", {}, [("N05", "Bonus 1:1", 40)]),
    ("face_value", dict(count_unchanged="circular"), [("N05", "Dividend - Rs 1 Per Share", 20)])])
def test_a_percentage_dividend_before_a_link_that_changes_the_face_value(tmp_path, kind, kw, rows):
    day = at(EX, 20)
    rows = [("N05", "Dividend - 100%", EX), *((s, p, at(EX, k)) for s, p, k in rows)]
    got = relinked(tmp_path, {"N05": move(EX, 100.0, 90.0)}, day=day, kind=kind, rows=rows, **kw)
    assert Reason.MISSING_TERMS in {p.reason for p in got.stop + got.listed}


@pytest.mark.parametrize("company", ["Beta Ltd.", "Gamma Ltd."])
def test_a_split_after_the_data_under_a_symbol_the_company_took_then(tmp_path, company):
    # N10 was Alpha's until it became AN; N20 (Beta) becomes N10 only in June 2024, just after it split
    rows = [("N10", "Dividend - 100%", EX, "Beta Ltd."), ("N10", "Face Value Split From Rs 20 To Rs 10", date(2024, 3, 4), company)]

    got = go(tmp_path, {"AN": flat(), "N20": move(EX, 100.0, 80.0)}, isins={"AN": "INEA", "N20": "INEB"},
             names=(("N10", "Alpha Ltd."), ("N20", "Beta Ltd.")), changes=changed(("N10", "AN", A_LEAVES), ("N20", "N10", date(2024, 6, 3))),
             renames=[("\nAN,", "\nN10,", lambda d: d < A_LEAVES)], rows=rows,
             spans={"actions/nse.csv": {"to": "2024-06-30", "retrieved": "2024-06-30"}})
    face = [x["face_value"] for x in got.loaded.face_values]
    assert face == [20.0 if company == "Beta Ltd." else None] or Reason.MISSING_TERMS in got.reasons, face


def test_two_parts_with_the_same_terms_are_not_one_payment(tmp_path):
    a, b = "Interim Dividend - Rs 10 Per Share", "Second Interim Dividend - Rs 10 Per Share"
    row = [("N05", f"{a}/{b}", EX)]
    record = {**CLEARS, "row": row[0][1], "component": "interim", "amount": 10.0}
    price = {"N05": move(EX, 100.0, 80.0)}
    for k, records in enumerate(([{**record, "part": a}, {**record, "part": b}], [{**record, "part": a}])):
        got = go(tmp_path / str(k), price, rows=row, actions=records)
        assert got.reasons & {Reason.UNRESOLVED_RECORDS, Reason.MISSING_TERMS} or got.returns == FLAT, got.returns
        assert got.reasons
    whole = {**record, "amount": 20.0, "part": row[0][1]}
    assert go(tmp_path / "w", price, rows=row, actions=[whole]).returns == FLAT


def test_one_record_does_not_clear_two_undated_rows_in_two_files(tmp_path):
    def second(root):
        (root / "actions" / "more.csv").write_bytes((root / "actions" / "nse.csv").read_bytes())
        manifest = json.loads((root / "MANIFEST.json").read_text())
        manifest["files"].append({**next(f for f in manifest["files"] if f["path"] == "actions/nse.csv"), "path": "actions/more.csv"})
        (root / "MANIFEST.json").write_text(json.dumps(manifest))
    price = {"N05": move(EX, 100.0, 80.0)}
    assert Reason.UNDOCUMENTED_EVENT in go(tmp_path, price, rows=UNDATED, edit=second, actions=[CLEARS]).reasons
    assert go(tmp_path / "b", price, rows=UNDATED, edit=second, actions=[CLEARS, CLEARS]).returns == FLAT


@pytest.mark.parametrize("isin", ["INEA", "INEN07"])
@pytest.mark.parametrize("kind", ["dividend", "no_effect_scheme"])
def test_a_record_of_another_company_does_not_clear_an_undated_row(tmp_path, isin, kind):
    record = {**dividend(row=DIV, isin=isin), "kind": kind}
    if kind != "dividend":
        del record["ex_date"], record["amount"]
    got = handed_on(tmp_path, [("N10", DIV, None, "Beta Ltd.")], beta=flat(), actions=[record])
    assert Reason.UNDOCUMENTED_EVENT in got.reasons


def test_a_second_security_whose_isin_changes_with_the_count_unchanged(tmp_path):
    part = {"type": "security", "isin": "INEPREF", "series": "P1", "units": 1.0, "source": "p",
            "payments": [{"type": "redemption", "amount": 20.0, "paid": iso(at(STOP, 9)), "source": "r"}]}
    paid = {"security": "N05", "kind": "cash", "source": "s", "effective": iso(STOP), "cash_per_share": 80.0,
            "cash_date": iso(STOP), "terms_dated": iso(at(STOP, -9)), "parts": [part]}
    for k, (kw, stops) in enumerate((({}, True), (dict(count_unchanged="circular"), False))):
        got = go(tmp_path / str(k), {"N05": until(STOP)}, cessations=[paid, suspension()],
                 isin_links=[link("INEPREF", "INEPREG", at(STOP, 4), "face_value", **kw)])
        assert (Reason.MISSING_TERMS in got.reasons) == stops, got.stop


def test_two_parts_of_one_type_are_no_revision_of_each_other(tmp_path):
    a, b = "Interim Dividend - Rs 5 Per Share", "Second Interim Dividend - Rs 15 Per Share"
    row = [("N05", f"{a}/{b}", EX)]
    first = {**CLEARS, "row": row[0][1], "component": "interim", "amount": 5.0, "part": a, "announced": iso(at(EX, -9)), "established_by": "circular"}
    second = {**first, "part": b, "amount": 15.0, "announced": iso(at(EX, -5))}
    for k, records in enumerate(([first], [first, second])):
        got = go(tmp_path / str(k), {"N05": move(EX, 100.0, 80.0)}, rows=row, actions=records)
        assert got.reasons & {Reason.UNRESOLVED_RECORDS, Reason.MISSING_TERMS}, got.returns


def test_two_parts_that_change_nothing(tmp_path):
    a, b = "Bonus 1:4", "Dividend - Rs 8 Per Share"
    records = [quoting(NOT_PAID, row=f"{a}/{b}", part=x) for x in (a, b)]
    assert go(tmp_path, rows=[("N05", f"{a}/{b}", EX)], actions=records).returns == FLAT


def test_one_company_s_records_do_not_clear_the_undated_row_of_another(tmp_path):
    rows = [("N10", DIV, None, "Alpha Ltd."), ("N10", DIV, None, "Beta Ltd.")]
    record = {"symbol": "N10", "kind": "no_effect_scheme", "source": "letter", "row": DIV}
    for k, (isins, stops) in enumerate(((("INEA", "INEA"), True), (("INEA", "INEB"), False))):
        got = handed_on(tmp_path / str(k), rows, beta=flat(), actions=[{**record, "isin": x} for x in isins])
        assert (Reason.UNDOCUMENTED_EVENT in got.reasons) == stops, got.stop


def test_a_later_row_of_another_company_does_not_date_a_link(tmp_path):
    # Beta is N20 until 2023-06-01 and then N10, long after Alpha left N10; the split of April 2023 under N10 is Beta's
    late = date(2023, 6, 1)
    rows = [("N10", "Dividend - 100%", EX, "Alpha Ltd."), ("N10", "Face Value Split From Rs 20 To Rs 10", date(2023, 4, 20), "Beta Ltd.")]
    got = go(tmp_path, {"N10": move(EX, 100.0, 90.0), "N20": flat()}, isins={"N10": "INEA", "N20": "INEB"},
             names=(("N10", "Alpha Ltd."), ("N20", "Beta Ltd.")), changes=changed(("N20", "N10", late)), rows=rows,
             isin_links=[{**link("INEA", "INEA2", EX, "capital_reduction", count_unchanged="c"), "effective": "2023-03-10"}],
             spans={"actions/nse.csv": {"to": "2024-06-30", "retrieved": "2024-06-30"}})
    assert Reason.MISSING_TERMS in got.reasons, got.loaded.face_values


def test_a_record_that_states_a_company_not_yet_trading_aborts(tmp_path):
    # N05 ends with 10 in cash and is cancelled after the mark; the record of the cash names the company that lists as N05 later
    late = at(MARK, 9)
    records = [{"security": "N05", "kind": "reduction", "source": "s", "effective": iso(STOP), "terms_dated": iso(at(STOP, -5)), "ratio": 1.0,
                "cash_per_share": 10.0, "cash_date": iso(STOP), "share_date": iso(STOP)},
               {"security": "N05", "isin": "INEN05", "kind": "cancelled", "source": "s", "effective": iso(late)}, suspension(isin="INEN05")]
    for k, (isin, stops) in enumerate((("INENEW", True), ("INEN05", False))):
        got = go(tmp_path / str(k), {"N05": {d: 100.0 for d in DAYS if d < STOP or d >= late}}, isin_links=[link("INEN05", "INENEW", late, continuing=False)],
                 renames=[(",INEN05,", ",INENEW,", lambda d: d >= late)], cessations=[{**records[0], "isin": isin}, *records[1:]])
        assert (Reason.UNMATCHED_SYMBOL in got.reasons) == stops, (got.stop, got.returns)
