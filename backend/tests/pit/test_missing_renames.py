"""Amendment 12, point 5: three ways a symbol change no file has went unseen, so a held name was worth 0 or was not ranked."""
import zipfile

import pytest

from experiments.pit.aborts import Reason

from .test_amendment_10_files import EXEC, MARK, RANK, name
from .test_amendment_12_files import DAYS, FLAT, at, changed, go, suspension

DAY = at(MARK, -6)


def edited(change):
    """change(day, the row of N05 on it) -> the text that takes its place, or None."""
    def edit(root):
        for d in DAYS:
            path = root / "bhavcopy" / name(d)
            with zipfile.ZipFile(path) as z:
                text = z.read("cm.csv").decode()
            row = next(r for r in text.splitlines() if ",INEN05," in r)
            if new := change(d, row):
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("cm.csv", text.replace(row, new))
    return edit


def both_names_on(day, series="EQ"):
    def change(d, row):
        new = row.replace("N05,EQ,", f"ZZZ,{series},")
        return None if d < day else f"{row}\n{new}" if d == day else new
    return edited(change)


@pytest.mark.parametrize("series", ["EQ", "BE"])
@pytest.mark.parametrize("stops", [[], [suspension(at(DAY, 1))]])
def test_a_day_under_both_names_does_not_hide_a_missing_rename(tmp_path, series, stops):
    # the company still trades at 100 as ZZZ; without the abort N05 is worth 0
    got = go(tmp_path, edit=both_names_on(DAY, series), cessations=stops)
    assert Reason.UNMATCHED_SYMBOL in got.reasons and got.returns is None


@pytest.mark.parametrize("k, stops", [(0, False), (1, True)])
def test_a_day_under_both_names_with_the_rename_on_file(tmp_path, k, stops):
    got = go(tmp_path, edit=both_names_on(DAY), changes=changed(("N05", "ZZZ", at(DAY, k))))
    assert (Reason.UNMATCHED_SYMBOL in got.reasons) is stops  # filed from a day later: it traded as ZZZ before that


@pytest.mark.parametrize("order", ["{0}\n{1}", "{1}\n{0}"])
def test_one_day_under_an_unlinked_second_name_aborts_in_either_order_of_the_rows(tmp_path, order):
    got = go(tmp_path, edit=edited(lambda d, row: order.format(row, row.replace("N05,EQ,", "ZZZ,BE,")) if d == DAY else None))
    assert Reason.UNMATCHED_SYMBOL in got.reasons


def test_a_rename_made_twice_and_filed_once_aborts(tmp_path):
    first, back, again = at(EXEC[0], 3), at(EXEC[1], 3), DAY
    filed = changed(("N05", "ZZZ", first), ("ZZZ", "N05", back))
    got = go(tmp_path, renames=[("\nN05,", "\nZZZ,", lambda d: first <= d < back or d >= again)], changes=filed)
    assert Reason.UNMATCHED_SYMBOL in got.reasons
    got = go(tmp_path / "b", renames=[("\nN05,", "\nZZZ,", lambda d: first <= d < back)], changes=filed)
    assert got.returns == FLAT


def test_a_row_without_volume_beside_a_trade_does_not_hide_a_missing_rename(tmp_path):
    # one day of the ranking year has an EQ row without volume and a trade in BE: the name is ranked on the BE row
    renamed, thin = at(RANK[0], -60), at(RANK[0], -20)
    ways = dict(renames=[("\nN05,", "\nOLDZ,", lambda d: d < renamed)], edit=edited(
        lambda d, row: row.replace(",1000000,", ",0,") + "\n" + row.replace(",EQ,", ",BE,") if d == thin else None))
    assert Reason.UNMATCHED_SYMBOL in go(tmp_path, **ways).reasons
    got = go(tmp_path / "b", **ways, changes=changed(("OLDZ", "N05", renamed)))
    assert got.returns == FLAT and "INEN05" in got.prepared.walks["point_in_time"].held
