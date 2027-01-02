"""Amendment 13 from the files up: what the reports show (point 2), ISIN links from the converter (point 3) and DALMIABHA."""
import copy
import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from experiments.pit import loader, runner, simulator
from experiments.pit.aborts import Reason
from experiments.pit.cases import TABLE, render
from experiments.pit.inputs import Config

from . import archive_helpers as ah
from .archive_helpers import DAYS, NAMES
from .test_amendment_10_files import EXEC, I, MARK, STOP, iso
from .test_amendment_12_files import DIV, FLAT, FREE, at, flat, go, plain, suspension, until
from .test_build_terms import bt, isin_link, records, run

# ------------------------------------------------------------ 2: a cash record and a cancellation

PAID = {"security": "N05", "kind": "cash", "source": "offer letter", "effective": iso(STOP), "cash_per_share": 123.45,
        "cash_date": iso(STOP), "terms_dated": iso(at(STOP, -30))}
GONE = {"security": "N05", "kind": "cancelled", "source": "tribunal order 7", "effective": iso(at(STOP, 5))}


def test_the_sealed_record_names_everything_and_cases_only_what_a9_allows(tmp_path):
    got = go(tmp_path, {"N05": until(STOP)}, cessations=[PAID, GONE, suspension()])
    assert got.reasons == {Reason.CONFLICTING_EVIDENCE}
    row, = runner.build_record(got.prepared, Config())["problems"]
    for word in ("N05", "INEN05", iso(STOP), iso(at(STOP, 5)), "123.45", "tribunal order 7"):
        assert word in row["detail"], word
    blind = got.prepared.cases()
    assert [(r[0], r[3:]) for r in blind] == [("N05", TABLE[Reason.CONFLICTING_EVIDENCE])]
    for word in ("123.45", "tribunal order 7", "offer letter", "INEN05", "point_in_time", "frozen_list"):
        assert word not in render(blind), word


@pytest.mark.parametrize("who", ["XX", "N56"])  # on no list at all; on the lists, but it stopped before the first rebalance
def test_a_company_not_held_is_listed_and_does_not_stop(tmp_path, who):
    early = at(EXEC[0], -60)
    got = go(tmp_path, {who: until(early)}, cessations=[
        {**PAID, "security": who, "effective": iso(early), "cash_date": iso(early)},
        {**GONE, "security": who, "effective": iso(at(early, 5))}, suspension(early, who)])
    assert not got.stop and got.returns is not None
    assert [p.symbol for p in got.listed if p.reason is Reason.CONFLICTING_EVIDENCE] == [who]


def test_a_stop_is_not_also_listed(tmp_path):
    got = go(tmp_path, {"N05": until(STOP)}, cessations=[PAID, GONE, suspension()])
    assert len([p for p in got.stop if p.reason is Reason.CONFLICTING_EVIDENCE]) == 1
    assert not [p for p in got.listed if p.reason is Reason.CONFLICTING_EVIDENCE]


# ------------------------------------------------------------ 3: an ISIN change with an unchanged share count

CHANGE = at(EXEC[1], 6)


def linked(tmp, edit=lambda x: None, **kw):
    """N05 trades under a new ISIN from CHANGE; its link comes from the converter."""
    link = isin_link("INEN05000001", "INEN05000002", CHANGE)
    edit(link)
    case = {"id": "L3-N05", "list": 3, "symbol": "N05", "facts": {}, "isin_links": [link]}
    files, left, _ = run([case])
    got = go(tmp, isins={"N05": "INEN05000001"}, isin_links=records(files, "isin_links"),
             renames=[(",INEN05000001,", ",INEN05000002,", lambda d: d >= CHANGE)], **kw)
    return got, left


def test_complete_evidence_clears_the_change_and_the_share_count_held_stays(tmp_path):
    got, left = linked(tmp_path)
    assert not left and not got.stop and got.returns == FLAT
    data = got.prepared.data["point_in_time"]
    books = simulator.simulate(data.m, FREE, data=data).rebalances
    held = {r.day: r.holdings["INEN05000001"] for r in books}
    before, after = (held[d] for d in EXEC[1:3])
    assert before == pytest.approx(after, rel=1e-9) and EXEC[1] < CHANGE < EXEC[2]


def drop(part):
    return lambda x: x["count"].pop(part)


def put(part, value):
    def edit(x):
        fact = x["count"][part]
        fact["quote"] = fact["quote"].replace(str(fact["value"]), str(value))
        fact["value"] = value
    return edit


def public(x):
    x["count"]["cancelled"][0]["holder"].update(quote="Table III - Statement showing shareholding pattern of the Public shareholder ... PARENT LIMITED 400")


@pytest.mark.parametrize("edit", [
    lambda x: x.pop("count"),
    drop("step_before"), drop("step_after"), put("step_after", 999), put("step_before", 999),  # b
    drop("cancelled"), lambda x: x["count"]["cancelled"][0].pop("holder"), lambda x: x["count"].update(cancelled=[]), public,  # c
    drop("before"), drop("after"), put("after", 601), put("after", 599), put("before", 1001),                     # d
], ids=["no evidence", "no count before the step", "no count after the step", "step loses a share", "step gains a share",
        "no cancellations", "no holder", "no cancellation named", "public holder", "no count before", "no count after",
        "one share too many", "one share too few", "one share more before"])
def test_incomplete_evidence_stops(tmp_path, edit):
    got, left = linked(tmp_path, edit)
    assert got.reasons == {Reason.MISSING_ACTION}
    assert "share count not cleared" in left["L3-N05"]


def test_a_link_without_part_a_is_refused_and_the_change_stops(tmp_path):
    with pytest.raises(ValueError, match="L3-N05.*effective"):
        linked(tmp_path, lambda x: x.pop("effective"))
    got = go(tmp_path, isins={"N05": "INEN05000001"}, renames=[(",INEN05000001,", ",INEN05000002,", lambda d: d >= CHANGE)])
    assert Reason.UNEXPLAINED_ISIN_CHANGE in got.reasons


# ------------------------------------------------------------ DALMIABHA: real symbols, ISINs, dates and terms; invented prices

OLD, OCL = "INE439L01019", "INE00R701017"
NEW = "INE00R701025"
LAST, FIRST, HALT, BACK = date(2018, 11, 28), date(2018, 12, 21), date(2019, 1, 7), date(2019, 1, 22)
SPAN = loader.Window(date(2017, 6, 1), date(2019, 6, 28), (2018, 8), (2019, 3))
SESSIONS = [d for d in (SPAN.start + timedelta(i) for i in range((SPAN.end - SPAN.start).days + 1)) if d.weekday() < 5]


# the only row of symbolchange.csv (data_snapshots/pit-universe/raw) about either company
ROW = "Dalmia Bharat Limited,DALMIABEL,DALMIABHA,09-JAN-2013\n"


def dalmia(tmp, monkeypatch, changes=ROW, edit=lambda files: files, old="DALMIABHA"):
    """The converter's own output for DALMIABHA, read by the loader. 100 a share before, two at 50 after."""
    months = list(SPAN.months())
    monkeypatch.setattr(ah, "MONTHS", months)
    cases = [c for c in json.loads((bt.HERE / "cases.json").read_text()) if c["id"] == "L2-DALMIABHA"]
    files, left, _ = run(cases)
    assert not left
    terms = edit({k: records(files, k) for k in ("cessations", "isin_links")})
    series = {**{n: {d: 100.0 for d in SESSIONS} for n in NAMES}, "OLD": {d: 100.0 for d in SESSIONS if d <= LAST},
              "OCLINDIA": {d: 50.0 for d in SESSIONS if FIRST <= d < HALT}, "DALBHARAT": {d: 50.0 for d in SESSIONS if d >= BACK}}
    series = {old if k == "OLD" else k: v for k, v in series.items()} if old != "DALBHARAT" else {
        **{k: v for k, v in series.items() if k != "OLD"}, "DALBHARAT": {**series["OLD"], **series["DALBHARAT"]}}
    lists = {m: NAMES + ah.FILLER + ([old] if m < (2018, 12) else []) for m in months}
    root = ah.write_archive(tmp / "a", series, days=SESSIONS, lists=lists, terms=terms, changes=changes,
                            isins={"DALMIABHA": OLD, "OCLINDIA": OCL, "DALBHARAT": NEW})
    if old == "DALBHARAT":
        from .test_amendment_10_files import name, rehash, rewrite
        for d in SESSIONS:
            if d <= LAST:
                rewrite(root / "bhavcopy" / name(d), d, NEW, OLD)
        rehash(root)
    loaded = loader.load(root, ah.universe_file(tmp, NAMES[:55]), SPAN)
    prepared = runner.Prepared(loaded, Config())
    return SimpleNamespace(loaded=loaded, prepared=prepared, stop=prepared.gate()[0])


def test_the_dalmiabha_link_clears_the_share_count(tmp_path, monkeypatch):
    got = dalmia(tmp_path, monkeypatch)
    assert OCL in got.loaded.rows and NEW not in got.loaded.rows and not got.loaded.link_dates
    assert not {Reason.MISSING_ACTION, Reason.MISSING_TERMS, Reason.UNEXPLAINED_ISIN_CHANGE} & {p.reason for p in got.stop}, got.stop


def test_dalmiabha_still_stops_because_no_file_links_oclindia_to_dalbharat(tmp_path, monkeypatch):
    """
    The swap names DALBHARAT. On its first listing date, 21 December 2018, the acquirer trades as OCLINDIA, and
    symbolchange.csv has no row from OCLINDIA to DALBHARAT. So nobody has the symbol that day, and no close is found.
    """
    got = dalmia(tmp_path, monkeypatch)
    assert [(p.reason, p.symbol, p.on, p.security) for p in got.stop] == [
        (Reason.NO_ACQUIRER_CLOSE, "DALMIABHA", date(2018, 11, 29), OLD)]
    swap, = [c for c in got.loaded.cessations[OLD] if c.kind == "swap"]
    assert (swap.acquirer, swap.legal, swap.listing_date) == ("DALBHARAT", date(2018, 10, 30), FIRST)


def test_the_missing_symbol_link_is_the_only_cause(tmp_path, monkeypatch):
    # an invented row, here only: no such row is in the official file
    got = dalmia(tmp_path, monkeypatch, ROW + "Dalmia Bharat Limited,OCLINDIA,DALBHARAT,22-JAN-2019\n")
    assert not got.stop
    swap, = [c for c in got.loaded.cessations[OLD] if c.kind == "swap"]
    assert swap.acquirer == OCL
    data = got.prepared.data["point_in_time"]
    assert simulator.simulate(data.m, FREE, data=data).returns == pytest.approx([0] * len(list(SPAN.months())), abs=1e-9)


def test_without_the_share_count_evidence_dalmiabha_would_also_stop_on_its_isin(tmp_path, monkeypatch):
    def bare(files):
        del files["isin_links"][0]["count_unchanged"]
        return files
    got = dalmia(tmp_path, monkeypatch, ROW + "Dalmia Bharat Limited,OCLINDIA,DALBHARAT,22-JAN-2019\n", bare)
    assert {p.reason for p in got.stop} == {Reason.MISSING_TERMS, Reason.MISSING_ACTION}


def test_an_old_company_under_dalbharat_stops_too(tmp_path, monkeypatch):
    # the saved NSE documents show it only as DALMIABHA; had it traded as DALBHARAT, its own records would find no company
    got = dalmia(tmp_path, monkeypatch, old="DALBHARAT")
    assert {Reason.UNMATCHED_ACTION_ROW, Reason.UNEXPLAINED_ISIN_CHANGE} <= {p.reason for p in got.stop}
