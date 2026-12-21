"""Expected values are worked by hand from the economics in each comment."""
from datetime import date
from pathlib import Path

import pytest

from experiments.pit import actions as ac
from experiments.pit.aborts import Reason
from experiments.pit.actions import Action, Kind

from .helpers import one, row, stops, weekdays

RAW = Path(__file__).resolve().parents[3] / "data_snapshots" / "pit-universe" / "raw" / "corporate-actions"
EX = date(2015, 3, 2)


def act(kind, **kw):
    kw.setdefault("source", "circular")
    kw.setdefault("ex_date", EX)
    return Action(symbol="AAA", kind=kind, **kw)


def near(got, f, g):
    assert got == (pytest.approx(f, rel=1e-12), pytest.approx(g, rel=1e-12))


# ---------- one factor per table row ----------

def test_split_face_value_10_to_2():
    # 1 old share becomes 5: a 1000 share is worth 5 x 200. f = 1/5.
    near(ac.factor(act(Kind.SPLIT, old_shares=1, new_shares=5), 1000), 0.2, 0.2)


def test_consolidation():
    # 5 old become 1: price 20 -> 100. f = 5.
    near(ac.factor(act(Kind.SPLIT, old_shares=5, new_shares=1), 20), 5.0, 5.0)


def test_bonus_1_for_2():
    # 2 shares at 300 = 600 become 3 shares at 200. f = 2/3.
    near(ac.factor(act(Kind.BONUS, a=1, b=2), 300), 2 / 3, 2 / 3)


def test_rights_below_market():
    # 5 shares at 100 (500) plus 3 x 60 paid (180) = 680 over 8 shares = 85. f = 0.85.
    near(ac.factor(act(Kind.RIGHTS, a=3, b=5, issue_price=60), 100), 0.85, 1.0)
    # "@ premium 50" on face value 10 is the same issue price of 60.
    near(ac.factor(act(Kind.RIGHTS, a=3, b=5, premium=50, face_value=10, face_value_source="doc"), 100), 0.85, 1.0)


@pytest.mark.parametrize("price", [100, 120])
def test_rights_at_or_above_market_has_no_factor(price):
    near(ac.factor(act(Kind.RIGHTS, a=3, b=5, issue_price=price), 100), 1.0, 1.0)


def test_cash_dividend():
    # 8 on a 200 share: ex price 192. f = 192/200 = 0.96.
    near(ac.factor(act(Kind.DIVIDEND, amount=8), 200), 0.96, 1.0)
    # 70% of face value 10 = 7; f = 193/200.
    near(ac.factor(act(Kind.DIVIDEND, percent=70, face_value=10, face_value_source="doc"), 200), 0.965, 1.0)
    near(ac.factor(act(Kind.DIVIDEND, amount=8, currency_stated=False, announcement="ann"), 200), 0.96, 1.0)


def test_demerger_uses_ex_open():
    # 500 before, parent opens at 350: 150 distributed. f = 0.7.
    near(ac.factor(act(Kind.DEMERGER), 500, 350), 0.7, 1.0)


def test_capital_reduction_and_face_value_cut():
    # 10 old become 4: price 10 -> 25. f = 2.5.
    near(ac.factor(act(Kind.REDUCTION, old_shares=10, new_shares=4), 10), 2.5, 2.5)
    # Face value 10 -> 4 with the same share count changes nothing.
    near(ac.factor(act(Kind.REDUCTION, old_shares=1, new_shares=1), 10), 1.0, 1.0)


def test_scheme_with_no_effect():
    near(ac.factor(act(Kind.NO_EFFECT), 100), 1.0, 1.0)


# ---------- wealth conservation ----------

# (actions, prior close P, ex price, shares before, value before) ; ex price from the economics, not from f
WEALTH = [
    ("split", [act(Kind.SPLIT, old_shares=1, new_shares=5)], 1000, 200, 100, 100_000),
    ("consolidation", [act(Kind.SPLIT, old_shares=5, new_shares=1)], 20, 100, 100, 2_000),
    ("bonus", [act(Kind.BONUS, a=1, b=2)], 300, 200, 100, 30_000),
    ("rights", [act(Kind.RIGHTS, a=3, b=5, issue_price=60)], 100, 85, 100, 10_000),
    ("dividend", [act(Kind.DIVIDEND, amount=8)], 200, 192, 100, 20_000),
    ("demerger", [act(Kind.DEMERGER)], 500, 350, 70, 35_000),
    ("reduction", [act(Kind.REDUCTION, old_shares=10, new_shares=4)], 10, 25, 100, 1_000),
    ("no_effect", [act(Kind.NO_EFFECT)], 100, 100, 10, 1_000),
    # dividend per pre-bonus share: 2 shares (600) pay 20 cash, 580 over 3 shares
    ("div_pre_bonus", [act(Kind.DIVIDEND, amount=10, basis="pre", announcement="ann"), act(Kind.BONUS, a=1, b=2)],
     300, 580 / 3, 100, 30_000),
    # dividend per post-bonus share: 3 shares pay 30 cash, 570 over 3 shares
    ("div_post_bonus", [act(Kind.DIVIDEND, amount=10, basis="post", announcement="ann"), act(Kind.BONUS, a=1, b=2)],
     300, 190, 100, 30_000),
]


@pytest.mark.parametrize("name,acts,p,ex_price,shares,value", WEALTH, ids=[w[0] for w in WEALTH])
def test_wealth_is_conserved(name, acts, p, ex_price, shares, value):
    f, _ = ac.combine(acts, p, ex_price)
    assert shares / f * ex_price == pytest.approx(value, rel=1e-12)


# ---------- same day ----------

def test_dividend_and_split_both_bases():
    split = act(Kind.SPLIT, old_shares=1, new_shares=5)
    pre = act(Kind.DIVIDEND, amount=50, basis="pre", announcement="ann")    # (1-50/1000) x 0.2 = 0.19
    post = act(Kind.DIVIDEND, amount=10, basis="post", announcement="ann")  # 0.2 x (1-10/200) = 0.19
    near(ac.combine([pre, split], 1000), 0.19, 0.2)
    near(ac.combine([split, post], 1000), 0.19, 0.2)


def test_reduction_then_consolidation_in_documented_order():
    # 4 -> 3 (f=4/3), then 3 -> 1 (f=3): total 4.
    near(ac.combine([act(Kind.SPLIT, old_shares=3, new_shares=1, order=2),
                     act(Kind.REDUCTION, old_shares=4, new_shares=3, order=1)], 10), 4.0, 4.0)


def test_ordered_rights_after_bonus_uses_adjusted_price():
    # bonus 1:2 takes 150 to 100; rights 3 for 5 at 60 then give 85/100. total (2/3) x 0.85.
    near(ac.combine([act(Kind.BONUS, a=1, b=2, order=1), act(Kind.RIGHTS, a=3, b=5, issue_price=60, order=2)], 150),
         2 / 3 * 0.85, 2 / 3)


def test_same_day_aborts():
    div = act(Kind.DIVIDEND, amount=5)
    bonus = act(Kind.BONUS, a=1, b=2)
    one(Reason.SAME_DAY_BASIS, ac.combine, [div, bonus], 100)
    one(Reason.SAME_DAY_BASIS, ac.combine, [act(Kind.DIVIDEND, amount=5, basis="pre"), bonus], 100)
    one(Reason.SAME_DAY_ORDER, ac.combine, [bonus, act(Kind.RIGHTS, a=1, b=2, issue_price=10)], 100)


def test_cases_left_ambiguous():
    two = [act(Kind.DIVIDEND, amount=5), act(Kind.DIVIDEND, amount=10, component="special")]
    one(Reason.AMBIGUOUS_RULE, ac.combine, two, 100)
    one(Reason.AMBIGUOUS_RULE, ac.combine, [act(Kind.DEMERGER, order=1), act(Kind.BONUS, a=1, b=2, order=2)], 100, 60)


# ---------- aborts on terms ----------

@pytest.mark.parametrize("reason,action", [
    (Reason.UNDOCUMENTED_EVENT, act(Kind.DEMERGER, source="")),
    (Reason.UNDOCUMENTED_EVENT, act(Kind.DEMERGER, ex_date=None)),
    (Reason.MISSING_TERMS, act(Kind.SPLIT)),
    (Reason.MISSING_TERMS, act(Kind.BONUS, a=1)),
    (Reason.MISSING_TERMS, act(Kind.RIGHTS, a=1, b=2)),
    (Reason.MISSING_TERMS, act(Kind.RIGHTS, a=1, b=2, premium=50, face_value=10)),
    (Reason.MISSING_TERMS, act(Kind.DIVIDEND, percent=70, face_value=10)),
    (Reason.MISSING_TERMS, act(Kind.DIVIDEND, amount=3, currency_stated=False)),
    (Reason.DIVIDEND_GE_PRICE, act(Kind.DIVIDEND, amount=100)),
    (Reason.MISSING_TERMS, act(Kind.DIVIDEND, amount=-5)),
    (Reason.MISSING_TERMS, act(Kind.DIVIDEND, percent=0, face_value=10, face_value_source="doc")),
    (Reason.MISSING_TERMS, act(Kind.SPLIT, old_shares=0, new_shares=5)),
    (Reason.MISSING_TERMS, act(Kind.BONUS, a=-1, b=2)),
    (Reason.MISSING_TERMS, act(Kind.RIGHTS, a=1, b=2, issue_price=-3)),
    (Reason.MISSING_TERMS, act(Kind.REDUCTION, old_shares=10, new_shares=-1)),
    (Reason.UNCLEAR_SHARE_COUNT, act(Kind.REDUCTION)),
    (Reason.UNSUPPORTED_EVENT, act(Kind.RIGHTS, a=1, b=2, issue_price=5, partly_paid=True)),
    (Reason.UNSUPPORTED_EVENT, act(Kind.DISTRIBUTION_IN_KIND)),
    (Reason.UNSUPPORTED_EVENT, act(Kind.UNCLASSIFIED)),
])
def test_term_aborts(reason, action):
    one(reason, ac.factor, action, 100, 90)


# ---------- records ----------

def test_latest_dated_record_before_ex_date_wins():
    old = act(Kind.DIVIDEND, amount=5, announced=date(2015, 1, 5), established_by="circular")
    new = act(Kind.DIVIDEND, amount=6, announced=date(2015, 2, 5), established_by="bc")
    late = act(Kind.DIVIDEND, amount=7, announced=date(2015, 4, 5), established_by="circular")
    assert ac.resolve_records([late, old, new]) == [new]
    assert ac.resolve_records([old, old]) == [old]


def test_unresolved_records_abort():
    a, b = act(Kind.DIVIDEND, amount=5), act(Kind.DIVIDEND, amount=6)
    one(Reason.UNRESOLVED_RECORDS, ac.resolve_records, [a, b])
    d = date(2015, 2, 5)
    one(Reason.UNRESOLVED_RECORDS, ac.resolve_records, [act(Kind.DIVIDEND, amount=5, announced=d, established_by="bc"),
                                                        act(Kind.DIVIDEND, amount=6, announced=d, established_by="bc")])


# ---------- cross-checks ----------

def test_prevclose_within_half_percent_of_one_or_factor():
    ac.cross_check(100.5, 100, None, 100)
    ac.cross_check(50.25, 100, 0.5, 50)
    ac.cross_check(100, 100, 0.5, 50)


def test_cross_check_aborts():
    one(Reason.UNMATCHED_FACTOR, ac.cross_check, 100.6, 100, None, 100)
    one(Reason.PREVCLOSE_MISMATCH, ac.cross_check, 50.3, 100, 0.5, 50)
    one(Reason.DIRECTION, ac.cross_check, 100, 100, 0.5, 101, share_f=0.5)
    one(Reason.DIRECTION, ac.cross_check, 100, 100, 1.25, 99, share_f=1.25)
    ac.cross_check(100, 100, 0.9, 101, share_f=0.9)  # inside (0.8, 1.25): no direction test


def test_weekend_session_between_is_left_ambiguous():
    one(Reason.AMBIGUOUS_RULE, ac.cross_check, 104, 100, None, 100, weekend_between=True)
    ac.cross_check(100, 100, None, 100, weekend_between=True)


def test_missing_action_check():
    assert ac.missing_action_check(61, 1, 100, True, None) is False
    assert ac.missing_action_check(55, 1, 100, False, None) is False
    assert ac.missing_action_check(55, 1, 100, True, "no_missing_action") is True
    one(Reason.MISSING_ACTION_UNCHECKED, ac.missing_action_check, 55, 1, 100, True, None)
    one(Reason.MISSING_ACTION, ac.missing_action_check, 55, 1, 100, True, "action_missing")


# ---------- delayed demerger open ----------

S = weekdays(date(2015, 3, 2), 10)


def test_open_on_ex_date_and_delayed_within_five_sessions():
    assert ac.demerger_open(S[0], S, {S[0]: row(open=350)}) == (S[0], 350, 0)
    assert ac.demerger_open(S[0], S, {S[5]: row(open=340)}) == (S[5], 340, 5)
    near(ac.factor(act(Kind.DEMERGER), 500, 340), 0.68, 1.0)
    assert 68 / 0.68 * 340 == pytest.approx(68 * 500)  # wealth at the delayed open


def test_no_open_within_five_sessions_aborts():
    one(Reason.NO_OPEN_WITHIN_5, ac.demerger_open, S[0], S, {S[6]: row(open=340)})


def test_close_without_open_before_delayed_open_is_left_ambiguous():
    one(Reason.AMBIGUOUS_RULE, ac.demerger_open, S[0], S, {S[0]: row(open=0), S[1]: row(open=340)})


def test_ex_date_that_is_not_a_session_is_left_ambiguous():
    one(Reason.AMBIGUOUS_RULE, ac.demerger_open, date(2015, 3, 7), S, {})


# ---------- export rows ----------

def test_export_rows_map_or_report():
    text = ('"SYMBOL","COMPANY NAME","SERIES","PURPOSE","FACE VALUE","EX-DATE","RECORD DATE",'
            '"BOOK CLOSURE START DATE","BOOK CLOSURE END DATE"\n'
            '"AAA","A","EQ","Bonus 1:2","10","02-Mar-2015","-","-","-"\n'
            '"ZZZ","Z","EQ","Bonus 1:2","10","02-Mar-2015","-","-","-"\n'
            '"BND","B","N1","Interest","10","02-Mar-2015","-","-","-"\n')
    rows = ac.read_action_export(text)
    assert [(r["symbol"], r["ex_date"]) for r in rows] == [("AAA", EX), ("ZZZ", EX)]
    mapped, problems = ac.map_action_rows(rows, lambda s, d: "I1" if s == "AAA" else None)
    assert [m["security"] for m in mapped] == ["I1"]
    assert [(p.reason, p.symbol) for p in problems] == [(Reason.UNMATCHED_ACTION_ROW, "ZZZ")]


def test_export_schema_and_coverage_abort():
    stops(Reason.SCHEMA, ac.read_action_export, '"SYMBOL","PURPOSE"\n')
    ac.check_action_coverage(range(2012, 2024))
    stops(Reason.ACTION_COVERAGE, ac.check_action_coverage, range(2013, 2024))


def test_every_saved_export_parses():
    files = sorted(RAW.glob("nse-*.csv"))
    assert len(files) >= 11
    for path in files:
        assert ac.read_action_export(path.read_text(encoding="utf-8-sig")), path.name
