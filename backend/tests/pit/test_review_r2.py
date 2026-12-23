"""Review R2 (look-ahead and data handling): one failing test per confirmed defect. Synthetic data only."""
import hashlib
import io
import json
import zipfile
from datetime import date

import pytest

from experiments.pit import loader, runner

from .archive_helpers import DAYS, FILLER, MONTHS, NAMES, WINDOW, bhavcopy, closes, universe_file, write_archive
from .test_runner import repo  # noqa: F401  (fixture)

FIRST_RANK = date(2013, 4, 30)
LATER_RENAME = "X,N00,N59,02-DEC-2013\n"  # after every rank date and after the terminal mark


def check(tmp_path, repo, **kw):  # noqa: F811
    root = write_archive(tmp_path / "a", **kw)
    return runner.check(root, universe_file(tmp_path, NAMES[:55]), tmp_path / "c.json", repo=repo, window=WINDOW)


def reused_symbol():
    """N59 is one company until 29 Nov; N00 takes over that symbol on 2 Dec."""
    series = closes()
    for name in ("N00", "N59"):
        series[name] = {d: p for d, p in series[name].items() if d <= date(2013, 11, 29)}
    return series


def test_a_later_symbol_change_does_not_alter_earlier_membership(tmp_path):
    """
    Protocol §2: "Apply effective-dated NSE symbol changes to match the same security in membership,
    exclusions and bars." A2 §12: "appending a later corporate action changes no earlier eligibility decision".
    """
    members = []
    for n, changes in enumerate(("", LATER_RENAME)):
        root = write_archive(tmp_path / f"a{n}", series=reused_symbol(), changes=changes)
        loaded = loader.load(root, universe_file(tmp_path, NAMES[:55]), window=WINDOW)
        # point-in-time only: the frozen list holds today's symbols, so after a takeover its names mean other holders
        members.append(loaded.members["point_in_time"][FIRST_RANK])
    assert {"INEN00", "INEN59"} <= members[0]  # control
    assert members[1] == members[0]


def test_a_later_rename_does_not_put_an_unlisted_company_in_an_earlier_list(tmp_path):
    """
    Protocol §2: "official monthly Nifty 500 list as of each rebalance month-end"; symbol changes are
    "effective-dated". April lists N59, whose last trade is 29 April; N00 is on no list and takes the symbol
    in December. "N59" on 30 April then resolves to N00, with no UNMATCHED_SYMBOL.
    """
    series = closes()
    series["N59"] = {d: p for d, p in series["N59"].items() if d <= date(2013, 4, 29)}
    series["N00"] = {d: p for d, p in series["N00"].items() if d <= date(2013, 11, 29)}
    base = [n for n in NAMES + FILLER if n not in ("N00", "N59")]
    lists = {m: base + (["N59"] if m == (2013, 4) else []) for m in MONTHS}
    got = []
    for n, changes in enumerate(("", LATER_RENAME)):
        root = write_archive(tmp_path / f"a{n}", series=series, lists=lists, changes=changes)
        loaded = loader.load(root, universe_file(tmp_path, NAMES[1:55]), window=WINDOW)
        got.append(loaded.members["point_in_time"][FIRST_RANK] & {"INEN00", "INEN59"})
    assert got[0] == {"INEN59"}  # control
    assert got[1] == got[0]


@pytest.mark.parametrize("evidence", [{}, {"announced": "2013-06-10", "established_by": "circular"}],
                         ids=["no announcement", "announced after the old ex-date"])
def test_an_unevidenced_revision_aborts(tmp_path, repo, evidence):  # noqa: F811
    """
    A3, reading of §11: "A revision counts only if it was announced before both ex-dates; a record that claims
    to revise another without that evidence aborts." A5 §15 keeps §11 between a typed record and an export
    row. Here the 3 June export dividend is dropped instead, by a record that may be dated after it.
    """
    typed = {"symbol": "N00", "kind": "dividend", "component": "interim", "amount": 1, "source": "c",
             "ex_date": "2013-07-01", "revises": "2013-06-03", **evidence}
    rows = [("N00", "Interim Dividend - Rs 1 Per Share", date(2013, 6, 3))]
    root = write_archive(tmp_path / "a", export_rows=rows, terms={"actions": [typed]})
    universe = universe_file(tmp_path, NAMES[:55])
    ex_dates = [a.ex_date for a in loader.load(root, universe, window=WINDOW).actions["INEN00"]]
    got = runner.check(root, universe, tmp_path / "c.json", repo=repo, window=WINDOW)
    assert got["status"] == "fail", f"check passed; N00's dividend ex-dates are {ex_dates}"


def test_two_successors_of_a_held_name_abort(tmp_path, repo):  # noqa: F811
    """
    A2 §6: "One historical security maps to at most one successor." A2 scope: "The abort covers problems on
    any date whose data that security's calculations use." The problem is dated at the old ISIN's first
    observation, which is before every scope span, so it is only listed.
    """
    link = {"old": "INEN00", "effective": "2013-06-03", "kind": "split", "source": "c"}
    got = check(tmp_path, repo, terms={"isin_links": [{**link, "new": "INEX1"}, {**link, "new": "INEX2"}]})
    assert "MULTIPLE_SUCCESSORS" in {p["reason"] for p in got["problems"] + got["out_of_scope"]}  # control
    assert got["status"] == "fail"


def test_two_bhavcopy_files_for_one_date_abort(tmp_path, repo):  # noqa: F811
    """
    A2 §2: "Two rows in the same series on one date: abort." A second file for a date (another folder, or a
    re-download) holds a second row for every name; the later path silently replaces the earlier one.
    """
    root = write_archive(tmp_path / "a")
    day = DAYS[300]
    path = f"bhavcopy/redownload/cm{day.strftime('%d%b%Y').upper()}bhav.csv.zip"
    with zipfile.ZipFile(io.BytesIO(bhavcopy(day, closes()))) as z:  # same closes, different volume
        text = z.read("cm.csv").decode().replace(",1000000,", ",1,")
    (root / path).parent.mkdir()
    with zipfile.ZipFile(root / path, "w") as z:
        z.writestr("cm.csv", text)
    manifest = json.loads((root / "MANIFEST.json").read_text())
    manifest["files"].append({"path": path, "sha256": hashlib.sha256((root / path).read_bytes()).hexdigest()})
    (root / "MANIFEST.json").write_text(json.dumps(manifest))
    got = runner.check(root, universe_file(tmp_path, NAMES[:55]), tmp_path / "c.json", repo=repo, window=WINDOW)
    assert got["status"] == "fail" and {"DUPLICATE_ROW", "SCHEMA"} & {p["reason"] for p in got["problems"]}


def test_a_row_under_a_reused_symbol_goes_to_the_holder_with_its_company_name(tmp_path, repo):  # noqa: F811
    rows = [("N59", "Interim Dividend - Rs 1 Per Share", date(2013, 6, 3))]
    got = check(tmp_path, repo, series=reused_symbol(), changes=LATER_RENAME, export_rows=rows)
    assert not {"UNMATCHED_SYMBOL", "UNMATCHED_ACTION_ROW"} & {p["reason"] for p in got["problems"]}


def test_an_export_row_whose_symbol_has_had_two_holders_aborts(tmp_path, repo):  # noqa: F811
    """
    A3 §10: an export row that names a listed security and cannot be matched aborts. The export uses later
    symbols for earlier events, so a row under a taken-over symbol may belong to either holder.
    """
    rows = [("N59", "Interim Dividend - Rs 1 Per Share", date(2013, 6, 3), "Neither Company Ltd.")]
    got = check(tmp_path, repo, series=reused_symbol(), changes=LATER_RENAME, export_rows=rows)
    assert "UNMATCHED_SYMBOL" in {p["reason"] for p in got["problems"]}
