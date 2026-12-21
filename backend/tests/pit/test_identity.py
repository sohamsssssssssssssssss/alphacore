from datetime import date
from pathlib import Path

from experiments.pit import identity as idn
from experiments.pit.aborts import Reason

RAW = Path(__file__).resolve().parents[3] / "data_snapshots" / "pit-universe" / "raw"
D1, D2, D3 = date(2014, 1, 6), date(2015, 1, 6), date(2016, 1, 6)
RENAME = [idn.SymbolChange("TATAMOTORS", "TMPV", date(2025, 10, 24))]


def link(old, new, kind="split", source="circular", continuing=True):
    return idn.IsinLink(old, new, D2, kind, source, continuing)


def reasons(c):
    return [p.reason for p in c.problems]


def test_symbol_change_keeps_one_security():
    ch = [idn.SymbolChange("RDEL", "RNAVAL", date(2017, 9, 18))]
    assert idn.canonical("RDEL", date(2017, 8, 31), ch) == "RNAVAL"
    assert idn.canonical("RDEL", date(2018, 1, 1), ch) == "RDEL"  # reused later: a different dated symbol
    c = idn.build_chains([(D1, "RDEL", "I1"), (date(2017, 10, 3), "RNAVAL", "I1")], ch, [])
    assert c.security_of == {"I1": "I1"} and c.problems == []


def test_documented_isin_change_extends_the_chain():
    c = idn.build_chains([(D1, "A", "I1"), (D2, "A", "I2")], [], [link("I1", "I2")])
    assert c.security_of == {"I1": "I1", "I2": "I1"} and c.problems == []


def test_unexplained_isin_change_is_a_problem():
    for links in ([], [link("I1", "I2", source="")], [link("I1", "I2", kind="dividend")]):
        c = idn.build_chains([(D1, "A", "I1"), (D2, "A", "I2")], [], links)
        assert reasons(c) == [Reason.UNEXPLAINED_ISIN_CHANGE] and c.problems[0].symbol == "A"


def test_new_successor_does_not_inherit():
    c = idn.build_chains([(D1, "A", "I1"), (D2, "A", "I2")], [], [link("I1", "I2", continuing=False)])
    assert c.security_of == {"I1": "I1", "I2": "I2"} and c.problems == []


def test_two_successors_is_a_problem():
    c = idn.build_chains([(D1, "A", "I1"), (D2, "A", "I2"), (D3, "B", "I3")], [], [link("I1", "I2"), link("I1", "I3")])
    assert Reason.MULTIPLE_SUCCESSORS in reasons(c)


def test_two_predecessors_is_left_ambiguous():
    c = idn.build_chains([(D1, "A", "I1"), (D1, "B", "I2"), (D2, "A", "I3")], [], [link("I1", "I3"), link("I2", "I3")])
    assert Reason.AMBIGUOUS_RULE in reasons(c)


def test_exclusion_covers_tmpv_omits_dvr_and_tmcv_inherits_nothing():
    obs = [(D1, "TATAMOTORS", "TM"), (D1, "TATAMTRDVR", "DVR"), (date(2025, 11, 12), "TMCV", "CV"),
           (date(2025, 11, 12), "TMPV", "TM"), (D1, "OK", "OK1")]
    c = idn.build_chains(obs, RENAME, [])
    excl = idn.excluded_securities(obs, c, RENAME, ["TATAMOTORS"])
    assert excl == {"TM"}
    secs = {c.security_of[i] for i in ("TM", "DVR", "CV", "OK1")}
    assert idn.arm_securities(secs, excl, obs, c) == {"CV", "OK1"}


def test_members_map_dated_symbols_and_report_unmatched():
    obs = [(D1, "RDEL", "I1"), (D1, "B", "I2")]
    ch = [idn.SymbolChange("RDEL", "RNAVAL", date(2017, 9, 18))]
    c = idn.build_chains(obs, ch, [])
    got, problems = idn.members(["RNAVAL", "B", "NOPE"], date(2017, 9, 29), obs, c, ch)
    assert got == {"I1", "I2"}
    assert [(p.reason, p.symbol) for p in problems] == [(Reason.UNMATCHED_SYMBOL, "NOPE")]


def test_frozen_list_differences():
    assert idn.frozen_differences(["TMPV", "TMCV", "X"], ["TMCV", "X", "Y"]) == {
        "only_in_frozen_list": ["TMPV"], "only_in_arm": ["Y"]}


def test_saved_symbol_change_file_parses():
    ch = idn.read_symbol_changes((RAW / "symbolchange.csv").read_text(encoding="utf-8-sig"))
    assert len(ch) > 1000 and idn.SymbolChange("TATAMOTORS", "TMPV", date(2025, 10, 24)) in ch
