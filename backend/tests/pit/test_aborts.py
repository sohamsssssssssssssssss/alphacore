from datetime import date

import pytest

from experiments.pit.aborts import PitAbort, Problem, Reason, Scope, gate, render_abort_md

D = date(2015, 1, 5)


def scope():
    s = Scope([])
    s.add(["AAA", "OLDAAA"], date(2015, 1, 1), date(2015, 1, 31))
    return s


def test_in_scope_problem_aborts_and_out_of_scope_is_listed():
    inside = Problem(Reason.DUPLICATE_ROW, "two EQ rows", "AAA", D)
    other = Problem(Reason.DUPLICATE_ROW, "two EQ rows", "ZZZ", D)
    late = Problem(Reason.DUPLICATE_ROW, "two EQ rows", "AAA", date(2016, 1, 5))
    assert gate([other, late], scope()) == [other, late]
    with pytest.raises(PitAbort) as e:
        gate([inside, other], scope())
    assert e.value.problems == [inside] and e.value.listed == [other]


def test_linked_symbol_and_undated_problem_are_in_scope():
    for p in (Problem(Reason.UNEXPLAINED_ISIN_CHANGE, "x", "OLDAAA", D), Problem(Reason.MISSING_TERMS, "x", "AAA")):
        with pytest.raises(PitAbort):
            gate([p], scope())


@pytest.mark.parametrize("reason", [Reason.SCHEMA, Reason.MISSING_FILE, Reason.LOW_COVERAGE, Reason.LIST_MISSING,
                                    Reason.LIST_UNREADABLE, Reason.LIST_SCHEMA, Reason.LIST_ROW_COUNT,
                                    Reason.ACTION_COVERAGE])
def test_file_level_problems_ignore_scope(reason):
    with pytest.raises(PitAbort):
        gate([Problem(reason, "x", "ZZZ", D)], Scope([]))


def test_abort_md_lists_reasons_and_has_no_performance_figures():
    text = render_abort_md([Problem(Reason.DUPLICATE_ROW, "two EQ rows", "AAA", D)],
                           [Problem(Reason.MISSING_TERMS, "no ratio", "ZZZ")])
    for part in ("DUPLICATE_ROW", "AAA", "2015-01-05", "two EQ rows", "Out of scope", "MISSING_TERMS", "ZZZ",
                 "No performance statistic is reported"):
        assert part in text
    for word in ("IR", "Sharpe", "return:", "CI"):
        assert f" {word} " not in text
