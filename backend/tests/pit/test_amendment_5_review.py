"""Amendment 5, decisions added on review (9-14). Every number is worked by hand. Synthetic data only."""
import json
from dataclasses import replace
from datetime import date

import pytest

from experiments.pit import actions as ac
from experiments.pit import audit, loader, reader
from experiments.pit.aborts import Reason
from experiments.pit.actions import Kind

from .archive_helpers import NAMES, WINDOW, closes, export, universe_file, write_archive
from .reading_cases import ADDED
from .test_amendment_5 import expected, loaded, of, problems, render
from .test_holding_rules import act
from .test_runner import phase_one, repo  # noqa: F401  (fixture)

DAY = date(2013, 6, 3)


@pytest.mark.parametrize("purpose", list(ADDED))
def test_added_readings(purpose):
    assert render(reader.read_purpose(purpose)) == expected(ADDED[purpose])


@pytest.mark.parametrize("original,corrected", [
    ("Dividend - Rs 5 50 Per Share", "Dividend - Rs 5.50 Per Share"),
    ("Dividend - Rs 6..2..5 Per Share", "Dividend - Rs 6.25 Per Share"),
    ("Dividend - Rs 62..50 Per Share", "Dividend - Rs 62.05 Per Share"),
    ("Dividend - Rs 9 Per Share", "Dividend - Rs Per Share"),
])
def test_only_the_named_repairs_pass_the_table_check(tmp_path, original, corrected):
    path = tmp_path / "t.csv"
    path.write_text(f"purpose,corrected\n{original},{corrected}\n")
    with pytest.raises(ValueError):
        reader.load_table(path)


# 9: face value ------------------------------------------------------------------------------------
RETRIEVED = date(2026, 12, 21)


def split(on, old, new):
    return (on, f"Face Value Split From Rs {old} To Rs {new}")


@pytest.mark.parametrize("column,history,value", [
    ("10", [], 10),                                                                  # no later split
    ("1", [split(date(2015, 1, 5), 10, 5), split(date(2019, 1, 7), 5, 1)], 10),      # two later splits
    ("2", [split(date(2024, 3, 4), 10, 2)], 10),                                     # a split after 2023
    ("5", [split(date(2012, 1, 2), 10, 5)], 5),                                      # a split before d
    ("2", [split(date(2027, 1, 4), 2, 1)], 2),                                       # after the retrieval date
    ("10", [split(date(2015, 1, 5), 1, 10)], 1),                                     # a consolidation
], ids=["none", "chain of two", "after 2023", "before", "after retrieval", "consolidation"])
def test_face_value_on_a_date(column, history, value):
    assert ac.face_value_on(DAY, column, history, RETRIEVED) == (value, None)


@pytest.mark.parametrize("column,history", [
    ("5", [split(date(2015, 1, 5), 10, 2)]),                                   # chain ends elsewhere
    ("1", [split(date(2015, 1, 5), 10, 5), split(date(2019, 1, 7), 2, 1)]),    # links do not join
    ("2", [split(DAY, 10, 2)]),                                                # split on d itself
    ("2", [split(date(2015, 1, 5), 10, 2), split(date(2015, 1, 5), 10, 5)]),   # two splits on one date
    ("10", [(date(2015, 1, 5), "Capital Reduction")]),
    ("10", [(date(2015, 1, 5), "Open Offer")]),                                # unreadable
    ("10", [(date(2015, 1, 5), "Face Value Split")]),                          # no values
    ("10", [(DAY, "Capital Reduction Rs 10 To Rs 5")]),
    ("-", []),
], ids=["end", "link", "same day", "two", "reduction", "unreadable", "no values", "reduction on d", "blank"])
def test_face_value_needing_a_document(column, history):
    value, why = ac.face_value_on(DAY, column, history, RETRIEVED)
    assert value is None and why


def row_of(symbol, purpose, on, face="10", company=None):
    return {"symbol": symbol, "company": company or f"{symbol} Ltd", "purpose": purpose, "ex_date": on,
            "face_value": face}


def test_the_split_chain_follows_a_rename_and_the_company_name():
    from experiments.pit import identity as idn
    changes = idn.SymbolChanges(idn.read_symbol_changes("NAME,OLD,NEW,DATE\nx,OLD,NEW,01-JAN-2020\n"))
    early = row_of("OLD", "Dividend - 50%", DAY, "2", "Acme Ltd")
    renamed = row_of("NEW", "Face Value Split From Rs 10 To Rs 5", date(2021, 1, 4), "2", "Other Ltd")
    by_name = row_of("ZZZ", "Face Value Split From Rs 5 To Rs 2", date(2022, 1, 3), "2", "Acme Limited")
    history = ac.RowHistory([early, renamed, by_name], changes).of(early)
    assert ac.face_value_on(DAY, "2", history, RETRIEVED) == (10, None)


def later(purpose, on):
    return ("N00", purpose, on)


def test_a_percentage_dividend_and_a_premium_right_take_the_derived_face_value(tmp_path):
    rows = [("N00", "Dividend - 40%", DAY), ("N00", "Rights 1:4 @ Premium Rs 50 Per Share", date(2013, 7, 1)),
            later("Face Value Split From Rs 20 To Rs 10", date(2016, 1, 4))]
    got = loader.load(write_archive(tmp_path / "a", export_rows=rows), universe_file(tmp_path, NAMES), WINDOW)
    # the export column says 10 (export time); before the 2016 split the face value was 20
    dividend, rights = of(got)
    assert (dividend.face_value, rights.face_value, rights.premium) == (20, 20, 50)
    assert ac.factor(dividend, 100) == (pytest.approx(1 - 8 / 100), 1.0)       # 40% of 20
    assert ac.factor(rights, 100)[0] == pytest.approx((4 * 100 + 70) / 5 / 100)  # S = 20 + 50
    assert [x["face_value"] for x in got.face_values] == [20, 20] and problems(got) == []


@pytest.mark.parametrize("retrieved", [None, "2024-06-30"], ids=["not recorded", "not covered"])
def test_without_a_covered_retrieval_date_there_is_no_face_value(tmp_path, retrieved):
    root = write_archive(tmp_path / "a", export_rows=[("N00", "Dividend - 40%", DAY)])
    manifest = json.loads((root / "MANIFEST.json").read_text())
    entry = next(e for e in manifest["files"] if e["path"].startswith("actions/"))
    entry.pop("retrieved") if retrieved is None else entry.update(retrieved=retrieved)
    (root / "MANIFEST.json").write_text(json.dumps(manifest))
    dividend, = of(loader.load(root, universe_file(tmp_path, NAMES), WINDOW))
    assert dividend.face_value is None


@pytest.mark.parametrize("par,face", [("10", 10), ("5", None)])
def test_a_stated_par_value_must_match_the_derived_face_value(tmp_path, par, face):
    rights, = of(loaded(tmp_path, [f"Rights 2:3@ Par Rs {par} Per Share"]))
    assert (rights.premium, rights.face_value) == (0, face)


# 10: dividends with no stated type -----------------------------------------------------------------
def total(got):
    return ac.combine(of(got), 100)[0]


@pytest.mark.parametrize("rows,amount", [
    (["Dividend - Rs 5 Per Share / Special Dividend - Rs 3 Per Share"], 8),
    (["Dividend - Rs 5 Per Share And Dividend Rs 5 Per Share"], 10),                 # same row: two payments
    (["Dividend - Rs 5 Per Share", "Special Dividend - Rs 3 Per Share"], 8),
    (["Dividend - Rs 5 Per Share", "Dividend - Rs 3 Per Share"], 8),
    (["Interim Dividend - Rs 5 Per Share", "Interim Dividend - Rs 5 Per Share (Purpose Revised)"], 5),
    (["Dividend - Rs 5 Per Share", "Dividend"], 5),                                  # no amount: ignored
    (["Interim Dividend - Rs 5 Per Share", "Interim Dividend"], 5),
], ids=["row", "row alike", "rows", "rows untyped", "typed repeat", "no amount", "no amount typed"])
def test_dividends_on_one_date(tmp_path, rows, amount):
    got = loaded(tmp_path, rows)
    assert problems(got) == [] and total(got) == pytest.approx(1 - amount / 100)


@pytest.mark.parametrize("rows", [
    ["Dividend - Rs 5 Per Share", "Special Dividend - Rs 5 Per Share"],
    ["Dividend - Rs 5 Per Share", "Dividend - Rs 5 Per Share (Purpose Revised)"],
], ids=["untyped and special", "two untyped"])
def test_the_same_amount_in_two_rows_with_one_untyped_needs_a_document(tmp_path, rows):
    assert [p.reason for p in problems(loaded(tmp_path, rows))] == [Reason.UNRESOLVED_RECORDS]


def test_an_ignored_row_is_logged_and_another_type_is_not_ignored(tmp_path):
    got = loaded(tmp_path / "x", ["Interim Dividend - Rs 5 Per Share", "Interim Dividend"])
    assert [x["row"] for x in got.ignored_no_amount] == ["Interim Dividend"]
    other = loaded(tmp_path / "y", ["Interim Dividend - Rs 5 Per Share", "Special Dividend"])
    assert other.ignored_no_amount == [] and len(of(other)) == 2


def test_two_different_amounts_of_one_stated_type_still_abort(tmp_path, repo):  # noqa: F811
    rows = [("N00", f"Interim Dividend - Rs {n} Per Share", DAY) for n in (1, 2)]
    got = phase_one(tmp_path, repo, export_rows=rows)
    assert "UNRESOLVED_RECORDS" in {p["reason"] for p in got["problems"]}


def test_two_rows_each_meeting_and_nothing_else_give_no_record_to_clash(tmp_path):
    rows = [("N00", "Annual General Meeting", DAY), ("N00", "Annual General Meeting", date(2013, 7, 1))]
    got = loader.load(write_archive(tmp_path / "a", export_rows=rows), universe_file(tmp_path, NAMES), WINDOW)
    assert len(of(got)) == 2  # kept as before: A3 §11 reads them literally


# 11: same-day dividend with a share event ---------------------------------------------------------
BONUS = act(Kind.BONUS, 1, a=1, b=1, from_text=True)  # f = g = 0.5


def dividend(amount, **kw):
    return act(Kind.DIVIDEND, 1, amount=amount, from_text=True, **kw)


def test_the_dividend_is_per_pre_event_share_and_applied_first():
    # pre = 0.99 x 0.5 = 0.495; post = 0.5 - 0.01 = 0.49; 0.005 / 0.49 = 1.02%
    assert ac.same_day_bases([dividend(1), BONUS], 100) == pytest.approx((0.495, 0.49))
    assert ac.combine([dividend(1), BONUS], 100) == (pytest.approx(0.495), 0.5)


@pytest.mark.parametrize("amount", [3, 50, 60], ids=["over 2%", "post basis is zero", "post basis below zero"])
def test_bases_more_than_2_percent_apart_need_a_document(amount):
    # 3: pre 0.485, post 0.47: 3.2% apart
    with pytest.raises(ac.PitError) as e:
        ac.combine([dividend(amount), BONUS], 100)
    assert e.value.problem.reason == Reason.SAME_DAY_BASIS and "pre" in e.value.problem.detail


def test_the_2_percent_is_of_the_smaller_factor():
    # consolidation 2 into 1: g = 2. pre = (1 - d/100) x 2, post = 2 - d/100: apart by d/100, over the smaller
    consolidation = act(Kind.SPLIT, 1, old_shares=2, new_shares=1)
    assert ac.combine([dividend(3.8), consolidation], 100)[0] == pytest.approx(1.924)  # 0.038/1.924 = 1.98%
    with pytest.raises(ac.PitError):  # 3.9: 0.039 is 2.03% of the smaller (1.922) and 1.99% of the larger
        ac.combine([dividend(3.9), consolidation], 100)


def test_two_dividends_are_summed_before_the_share_event():
    group = [dividend(0.5, component="interim"), dividend(0.5, component="special"), BONUS]
    assert ac.combine(group, 100) == (pytest.approx(0.495), 0.5)


@pytest.mark.parametrize("group,reason", [
    ([dividend(1), BONUS, act(Kind.SPLIT, 1, old_shares=1, new_shares=2)], Reason.SAME_DAY_ORDER),
    ([BONUS, act(Kind.SPLIT, 1, old_shares=1, new_shares=2)], Reason.SAME_DAY_ORDER),
    ([dividend(1), act(Kind.RIGHTS, 1, a=1, b=2, issue_price=10)], Reason.SAME_DAY_ORDER),
    ([dividend(1, basis="pre"), BONUS], Reason.SAME_DAY_BASIS),  # a half-documented basis is not "no order"
], ids=["two share events", "bonus and split", "rights", "basis without announcement"])
def test_what_decision_11_does_not_cover_still_aborts(group, reason):
    with pytest.raises(ac.PitError) as e:
        ac.combine(group, 100)
    assert e.value.problem.reason == reason


def test_phase_one_lists_both_values(tmp_path, repo):  # noqa: F811
    series = closes()
    p = series["N00"][date(2013, 5, 31)]
    series["N00"] = {d: (v * 0.5 * (1 - 0.1 / p) if d >= DAY else v) for d, v in series["N00"].items()}
    got = phase_one(tmp_path, repo, series=series,
                    export_rows=[("N00", "Bonus 1:1", DAY), ("N00", "Dividend - Rs 0.10 Per Share", DAY)])
    assert got["status"] == "pass", got["problems"]
    case, = got["same_day_bases"]
    assert (case["symbol"], case["pre"], case["post"]) == (
        "N00", pytest.approx(0.5 * (1 - 0.1 / p)), pytest.approx(0.5 - 0.1 / p))


# audit --------------------------------------------------------------------------------------------
def test_audit_applies_the_added_decisions(tmp_path):
    rows = [("N00", "Dividend - Rs 1 Per Share / Special Dividend - Rs 2 Per Share", date(2013, 6, 3)),
            ("N00", "Bonus 1:1", date(2014, 6, 3)), ("N00", "Dividend - Rs 1 Per Share", date(2014, 6, 3)),
            ("N00", "Dividend - 40%", date(2015, 6, 3)),
            ("N00", "Interim Dividend - Rs 7 Per Share", date(2016, 6, 3)),
            ("N00", "Interim Dividend - Rs 7 Per Share", date(2016, 7, 1)),
            ("N01", "Interim Dividend", date(2013, 6, 3)), ("N02", "Interim Dividend", date(2023, 6, 5))]
    write_archive(tmp_path / "a")
    (tmp_path / "nse.csv").write_text(export(rows))
    (tmp_path / "MANIFEST.json").write_text(json.dumps({"files": {"nse.csv": {
        "url": "x?from_date=01-01-2013&to_date=31-12-2026&csv=true", "retrieved_utc": "2026-12-21T00:00:00+00:00"}}}))
    lists = sorted((tmp_path / "a" / "lists").iterdir())[:1]
    got = audit.audit([tmp_path / "nse.csv"], lists, manifest=tmp_path / "MANIFEST.json", excluded=["N01"])
    assert got["groups"] == {"readable": 2, "table": 0, "needs document": 4, "decided in phase 1": 2, "unreadable": 0}
    assert [(r["symbol"], r["ex_date"], r.get("tag")) for r in got["needs document"]] == [
        ("N00", "2016-06-03", None), ("N00", "2016-07-01", None),
        ("N01", "2013-06-03", "never eligible: excluded name"), ("N02", "2023-06-05", "after 31 March 2023")]
    assert "within 60 days" in got["needs document"][0]["reason"]
    assert "N01" in audit.render(got) and "Interim Dividend - Rs 7 Per Share" in audit.render(got)
    without = audit.audit([tmp_path / "nse.csv"], lists)  # no manifest: no retrieval date, no face value
    assert "2015-06-03" in [r["ex_date"] for r in without["needs document"]]


def test_a_gap_between_exports_is_not_coverage():
    a, b = (date(2013, 1, 1), date(2013, 12, 31)), (date(2015, 1, 1), date(2015, 12, 31))
    assert not ac.covers([a, b], date(2013, 6, 1), date(2015, 6, 1))
    assert ac.covers([a, (date(2014, 1, 1), date(2014, 12, 31)), b], date(2013, 6, 1), date(2015, 6, 1))


def test_two_splits_on_one_date_need_a_document_even_if_both_end_at_the_column():
    history = [split(date(2015, 1, 5), 10, 2), split(date(2015, 1, 5), 5, 2)]
    assert ac.face_value_on(DAY, "2", history, RETRIEVED) == (None, "two different splits on one date")


def test_an_untyped_dividend_does_not_hide_two_amounts_of_one_type(tmp_path, repo):  # noqa: F811
    rows = [("N00", p, DAY) for p in ("Dividend - Rs 0.05 Per Share", "Interim Dividend - Rs 0.10 Per Share",
                                      "Interim Dividend - Rs 0.20 Per Share")]
    got = phase_one(tmp_path, repo, export_rows=rows)
    assert got["status"] == "fail", got["problems"]


def test_the_record_lists_face_values_and_ignored_rows(tmp_path, repo):  # noqa: F811
    rows = [("N00", "Dividend - 1%", DAY), ("N00", "Dividend", DAY)]
    got = phase_one(tmp_path, repo, export_rows=rows)
    assert [x["face_value"] for x in got["face_values"]] == [10]
    assert [x["row"] for x in got["ignored_no_amount"]] == ["Dividend"]


def test_audit_follows_a_rename_and_reports_clashes_and_face_values(tmp_path):
    rows = [("WAS", "Dividend - Rs 5 Per Share", DAY), ("WAS", "Special Dividend - Rs 5 Per Share", DAY),
            ("WAS", "Dividend - 40%", date(2015, 6, 3))]
    write_archive(tmp_path / "a")
    (tmp_path / "nse.csv").write_text(export(rows))
    (tmp_path / "changes.csv").write_text("NAME,OLD,NEW,DATE\nx,WAS,N00,01-JAN-2020\n")
    lists = sorted((tmp_path / "a" / "lists").iterdir())[:1]
    got = audit.audit([tmp_path / "nse.csv"], lists, symbolchange=tmp_path / "changes.csv")
    assert got["rows"] == 3 and got["groups"]["needs document"] == 3
    assert [r["reason"] for r in got["needs document"]].count(
        "the same amount in two rows, one without a stated type") == 2
    assert [(x["symbol"], x["face_value"]) for x in got["face_values"]] == [("WAS", None)]


@pytest.mark.parametrize("amount", [100, 150], ids=["pre basis is zero", "pre basis below zero"])
def test_a_dividend_at_or_above_the_price_with_a_consolidation_needs_a_document(amount):
    consolidation = act(Kind.SPLIT, 1, old_shares=2, new_shares=1)  # g = 2: post stays above zero
    with pytest.raises(ac.PitError) as e:
        ac.combine([dividend(amount), consolidation], 100)
    assert e.value.problem.reason == Reason.SAME_DAY_BASIS


def test_an_identical_untyped_row_twice_needs_a_document(tmp_path):
    got = loaded(tmp_path, ["Dividend - Rs 5 Per Share"] * 2)
    assert [p.reason for p in problems(got)] == [Reason.UNRESOLVED_RECORDS]


def test_an_identical_typed_row_twice_counts_once(tmp_path):
    got = loaded(tmp_path, ["Interim Dividend - Rs 5 Per Share"] * 2)
    assert problems(got) == [] and total(got) == pytest.approx(0.95)


def test_the_same_row_in_two_export_files_is_one_row(tmp_path):
    root = write_archive(tmp_path / "a", export_rows=[("N00", "Dividend - Rs 5 Per Share", DAY)])
    manifest = json.loads((root / "MANIFEST.json").read_text())
    entry = next(e for e in manifest["files"] if e["path"].startswith("actions/"))
    (root / "actions" / "again.csv").write_bytes((root / entry["path"]).read_bytes())
    manifest["files"].append({**entry, "path": "actions/again.csv"})
    (root / "MANIFEST.json").write_text(json.dumps(manifest))
    got = loader.load(root, universe_file(tmp_path, NAMES), WINDOW)
    assert problems(got) == [] and total(got) == pytest.approx(0.95)


@pytest.mark.parametrize("later_row", ["Special Dividend - Rs 3 Per Share", "Dividend - Rs 5 Per Share"])
def test_a_summed_dividend_is_still_compared_payment_by_payment_within_60_days(tmp_path, repo, later_row):  # noqa: F811
    rows = [("N00", "Dividend - Rs 5 Per Share / Special Dividend - Rs 3 Per Share", DAY),
            ("N00", later_row, date(2013, 7, 1))]
    got = phase_one(tmp_path, repo, export_rows=rows)
    assert "MOVED_EX_DATE" in {p["reason"] for p in got["problems"]}, got["problems"]


def summed():
    parts = (act(Kind.DIVIDEND, 1, amount=5), act(Kind.DIVIDEND, 1, amount=1, component="interim"))
    return replace(act(Kind.DIVIDEND, 1, amount=6), parts=parts)


def test_a_summed_dividend_says_what_a_single_one_of_the_same_total_says():
    assert ac._terms(summed()) == ac._terms(act(Kind.DIVIDEND, 1, amount=6))


def test_revising_one_payment_of_a_summed_dividend_is_a_problem_and_keeps_the_day():
    old = summed()
    new = act(Kind.DIVIDEND, 1, amount=3, component="special", announced=date(2013, 5, 1), established_by="circular")
    new = replace(new, ex_date=date(2013, 7, 1), revises=old.ex_date)
    kept, found = ac.moved_ex_dates([old, new])
    assert old in kept and any("one payment of a summed dividend" in p.detail for p in found)


def test_audit_counts_an_identical_untyped_row_twice(tmp_path):
    write_archive(tmp_path / "a")
    (tmp_path / "nse.csv").write_text(export([("N00", "Dividend - Rs 5 Per Share", DAY)] * 2))
    got = audit.audit([tmp_path / "nse.csv"], sorted((tmp_path / "a" / "lists").iterdir())[:1])
    assert got["groups"]["needs document"] == 2
