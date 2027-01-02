"""Amendment 13, point 2, on made-up markets: a cash record and a cancellation of one company. The world is that of test_amendment_10."""
from dataclasses import replace

import pytest

from experiments.pit import simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.inputs import Cessation

from .test_amendment_10 import DOC, E1, E3, MARK, S, W, flat, fuzz, near, returns, suspended, swap, world
from .test_amendment_12 import SIDES, E, both_abort, cancelled, reduction, side  # noqa: F401


def cash(i, amount=100.0):
    return Cessation("A", "cash", "offer letter", effective=S[i], cash_per_share=amount, cash_date=S[i], terms_dated=DOC)


def to_nothing(i):
    return Cessation("A", "reduction", "order", effective=S[i])


def both(paid, gone, end=cancelled):
    dark = min(paid, gone, MARK - 1)
    return world(flat(until=dark), {}, [cash(paid), end(gone), suspended(S[dark])])


@pytest.mark.parametrize("end", [cancelled, to_nothing])
@pytest.mark.parametrize("paid, gone", [
    (W, W + 5),                                     # between two rebalances: worth 0 before this amendment
    (W, E3 + 4), (W, MARK + 4), (W, E3),            # a rebalance or the mark between, or the cancellation on a rebalance
    (W, W), (W + 5, W), (E3 + 4, W),                # one session, and the other order
    (E, E + 4), (E, MARK), (E, MARK + 4), (MARK + 2, MARK + 6), (MARK + 6, MARK + 2), (MARK + 2, MARK + 2)])  # the mark
def test_a_cash_record_and_a_cancellation_stop(end, paid, gone):
    both_abort(both(paid, gone, end), Reason.CONFLICTING_EVIDENCE)


def test_a_cancellation_after_the_data_stops_it_too():
    late = Cessation("A", "cancelled", "s", effective=S[-1].replace(year=S[-1].year + 1))
    both_abort(world(flat(until=W), {}, [cash(W), late, suspended(S[W])]), Reason.CONFLICTING_EVIDENCE)


@pytest.mark.parametrize("paid, gone", [(W, W + 5), (W + 5, W), (W, W)])
def test_the_report_names_everything(paid, gone):
    order = replace(cancelled(gone), source="tribunal order 7")
    m = world(flat(until=W), {}, [cash(paid, 123.45), order, suspended(S[W])])
    m.rows["A"] = {d: replace(r, symbol="ALPHA", isin="INE000A01011") for d, r in m.rows["A"].items()}
    with pytest.raises(PitAbort) as x:
        simulator.simulate(m, SIDES["benchmark"][0])
    found, = x.value.problems
    assert (found.symbol, found.on) == ("A", S[gone])
    for word in ("ALPHA", "INE000A01011", S[paid].isoformat(), S[gone].isoformat(), "123.45", "tribunal order 7"):
        assert word in found.detail, word


def test_the_report_gives_the_name_and_isin_held_not_a_later_one():
    m = both(W, W + 5)
    m.rows["A"] = {d: replace(r, symbol="OLD" if d < S[W - 9] else "HELD", isin="I1" if d < S[W - 9] else "I2") for d, r in m.rows["A"].items()}
    with pytest.raises(PitAbort) as x:
        simulator.simulate(m, SIDES["benchmark"][0])
    assert "HELD" in x.value.problems[0].detail and "I2" in x.value.problems[0].detail and "OLD" not in x.value.problems[0].detail


def test_every_cash_record_and_cancellation_is_named():
    m = world(flat(until=W), {}, [cash(W, 70.0), cash(W + 1, 80.0), replace(cancelled(W + 2), source="one"),
                                  replace(cancelled(W + 3), source="two"), suspended(S[W])])
    with pytest.raises(PitAbort) as x:
        simulator.simulate(m, SIDES["benchmark"][0])
    for word in ("70.0", "80.0", "one", "two", S[W + 1].isoformat(), S[W + 3].isoformat()):
        assert word in x.value.problems[0].detail


def test_a_cash_record_alone_pays_once(side):  # noqa: F811
    assert returns(world(flat(until=W), {}, [cash(W, 120.0), suspended(S[W])]), side) == near(0, 0.2 * side[1], 0)
    assert returns(world(flat(until=W), {}, [cancelled(W), suspended(S[W])]), side) == near(0, -side[1], 0)


def test_a_cancellation_written_into_the_sources_of_the_cash_keeps_the_payment_once(side):  # noqa: F811
    one = replace(cash(W, 120.0), source="offer letter; tribunal order 7")
    assert returns(world(flat(until=W), {}, [one, suspended(S[W])]), side) == near(0, 0.2 * side[1], 0)


def test_the_cash_of_an_own_reduction_is_kept(side):  # noqa: F811
    # A12, 11: 100 becomes 30 in cash and a share that is cancelled five sessions later
    m = world(lambda i: 100.0 if i < W else 70.0 if i == W else None, {}, [reduction(W), cancelled(W + 5), suspended(S[W + 1])])
    assert returns(m, side) == near(0, -0.7 * side[1], 0)


def test_answer_4_is_as_before():
    m = world(flat(until=W), {"ACQ": flat(50.0)}, [swap(S[W], 2.0), cancelled(W + 5), suspended(S[W])])
    with pytest.raises(PitAbort) as x:
        simulator.simulate(m, SIDES["benchmark"][0])
    assert [(p.reason, p.detail, p.on) for p in x.value.problems] == [
        (Reason.CONFLICTING_EVIDENCE, "a swap record and a cancellation", S[W + 5])]


def test_a_company_sold_before_or_never_held_does_not_stop(side):  # noqa: F811
    # dark from before the first rebalance: no side ever buys it
    m = world(flat(until=E1 - 9), {}, [cash(E1 - 9), cancelled(E1 - 3), suspended(S[E1 - 9])])
    assert not fuzz.walk(m)
    simulator.simulate(m, side[0])
    # held, and sold at the second rebalance, before both records
    gone = world(flat(until=W), {}, [cash(W), cancelled(W + 5), suspended(S[W])], unlisted=[fuzz.ENDS[14]])
    assert returns(gone, side) == near(0, 0, 0)


@pytest.mark.parametrize("paid, gone", [(W, W + 5), (W + 5, W), (W, W), (E, MARK + 4)])
def test_the_sensitivity_sells_before_either_record(side, paid, gone):  # noqa: F811
    # as for a swap and a cancellation (A12, answer 4): at the last close, so no record is asked; the main figures stop
    got = simulator.simulate(both(paid, gone), side[0], last_close_exit=True)
    assert got.returns == near(0, 0, 0)
    swapped = world(flat(until=min(paid, gone)), {"ACQ": flat(50.0)},
                    [swap(S[paid], 2.0), cancelled(gone), suspended(S[min(paid, gone)])])
    assert simulator.simulate(swapped, side[0], last_close_exit=True).returns == got.returns


def test_which_row_gives_the_name_and_isin():
    def names(switch, **kw):  # named OLD before session `switch`, NEW from it on; the cash record is effective on W
        m = world(flat(), {}, [cash(W), cancelled(W + 5)])
        m.rows["A"] = {d: replace(r, symbol="OLD" if d < S[switch] else "NEW") for d, r in m.rows["A"].items()}
        return simulator.Data(m).paid_and_cancelled("A").detail.split(",")[0]
    assert (names(W - 1), names(W), names(W + 1)) == ("NEW", "NEW", "OLD")


def test_a_company_without_rows_or_a_record_without_a_date():
    m = world(flat(), {}, [cash(W), cancelled(W + 5)])
    assert "B, ISIN B" in simulator.Data(replace(m, cessations={"B": m.cessations["A"]})).paid_and_cancelled("B").detail
    undated = replace(cash(W), effective=None)
    assert simulator.Data(replace(m, cessations={"A": [undated, cancelled(W)]})).paid_and_cancelled("A") is None
