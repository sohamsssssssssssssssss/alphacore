"""Review R1 (rules vs code). Synthetic data only. Each test states the rule; a failure is a finding."""
import hashlib
import json
import re
from dataclasses import replace
from datetime import date

import pytest

from experiments.pit import loader, report, runner, simulator
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.identity import read_symbol_changes
from experiments.pit.inputs import Cessation, Config
from experiments.pit.reader import read_purpose

from . import archive_helpers as ah
from .archive_helpers import DAYS, FILLER, NAMES, WINDOW, closes, universe_file, write_archive
from .test_holding_rules import E0, E2, FREE, S, absent, build, step
from .test_runner import archive, checked, repo, run, yahoo  # noqa: F401  (fixtures and helpers)


def phase_one(tmp_path, **kw):
    """Loader, events, walk and scope gate, as `check` runs them. No money."""
    root = write_archive(tmp_path / "a", **kw)
    loaded = loader.load(root, universe_file(tmp_path, NAMES), WINDOW)
    config = Config()
    return runner.build_record(runner.Prepared(loaded, config), config)


def reasons(record):
    return {(p["reason"], p["symbol"]) for p in record["problems"]}


# A2 §1: "insufficient official evidence about an event, its terms or its dates aborts"
def test_a_cash_record_without_a_legal_effective_date_aborts(tmp_path):
    record = Cessation("AAA", "cash", "c", suspended=S[E0 + 5], cash_per_share=100, cash_date=S[E0 + 20])
    with pytest.raises(PitAbort):  # today: ignored as consideration, position written to 0 at the mark
        simulator.simulate(build(absent(E0 + 5), cessations=[record]), FREE)


# A2 §2: "The schema of every file is validated."
def test_an_unknown_cessation_kind_in_the_ledger_file_fails_phase_one(tmp_path):
    record = {"security": "N59", "kind": "merger", "source": "s", "effective": "2013-06-14",
              "cash_per_share": 100, "cash_date": "2013-06-24"}
    assert phase_one(tmp_path, terms={"cessations": [record]})["status"] == "fail"


def test_a_malformed_symbol_change_row_is_rejected():
    with pytest.raises(ValueError, match="short symbol change row"):
        read_symbol_changes("NAME,OLD,NEW,DATE\nAcme,OLDSYM,NEWSYM 01-JAN-2015\n")


# A2 scope: applies "if ... it is on that arm's list at a rebalance after exclusions and passes two raw checks
# ... Both checks use the dated symbols linked by symbolchange.csv, with no adjustment factor or ISIN chain."
def test_a_listed_name_that_cannot_be_mapped_but_passes_the_raw_checks_aborts(tmp_path, monkeypatch):
    plain = ah.bhavcopy

    def with_second_isin(day, series, no_open=(), isins=None):
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(plain(day, series, no_open, isins))) as z:
            text = z.read("cm.csv").decode()
        text += f"DUP,BE,100,100,100,100,100,100,1000000,0,{day:%d-%b-%Y},1,INEDUP2,\n"
        return ah._zip("cm.csv", text)

    monkeypatch.setattr(ah, "bhavcopy", with_second_isin)
    series = {**closes(), "DUP": {d: 100 for d in DAYS}}
    lists = {m: NAMES + FILLER + ["DUP"] for m in ah.MONTHS}
    record = phase_one(tmp_path, series=series, lists=lists)
    listed = [(p["reason"], p["symbol"]) for p in record["out_of_scope"] if p["symbol"] == "DUP"]
    assert record["status"] == "fail", listed[:4]


# A5 §4: "In a per-share dividend, a number without a currency sign is rupees". Here only the rights clause
# says "per share", so the bare 50 is not shown to be rupees.
def test_a_bare_dividend_number_is_not_rupees_because_another_clause_says_per_share():
    assert read_purpose("Dividend 50") is None
    assert read_purpose("Dividend 50 / Rights 1:1 @ Premium Rs 5 Per Share") is None


# A3 §2 (PREVCLOSE cross-check): "Which one matched is logged."
def test_phase_one_logs_which_close_prevclose_matched(tmp_path):
    ex = date(2013, 6, 14)
    series = closes()
    del series["N59"][ex]  # no trade on the ex-date: the next PREVCLOSE is the unadjusted close
    record = phase_one(tmp_path, series=series, export_rows=[("N59", "Dividend - Rs 5 Per Share", ex)])
    assert record["status"] == "pass"
    assert '"raw"' in json.dumps(record)


# A2 §7: "Record notice and effective dates where a change notice exists."
def test_phase_one_records_notice_and_effective_dates(tmp_path):
    notice = {"effective": "2013-05-15", "notice_date": "2013-05-01", "added": [], "removed": [], "source": "n1"}
    assert "2013-05-01" in str(phase_one(tmp_path, terms={"notices": [notice]})["list_changes"])


# A5 §1: "f = OPEN(ex-date) / P also applies to ... a capital reduction with cash on a name that keeps
# trading." A4: export rows match typed records by security, date and type. The official export row for the
# same reduction must not make the case impossible.
CASH_REDUCTION = {"security": "N59", "kind": "reduction", "source": "s", "effective": "2013-06-14",
                  "ratio": 0.8, "cash_per_share": 10, "cash_date": "2013-06-24", "share_date": "2013-06-20"}


def test_a_resumed_cash_reduction_is_not_also_read_as_a_price_action(tmp_path):
    record = cash_reduction_case(tmp_path, trading=False)
    # A5: "A capital reduction with cash on a name that does not keep trading stays under A4 §9."
    bad = {"UNCLEAR_SHARE_COUNT", "CONFLICTING_EVIDENCE"}
    assert record["status"] == "pass" and not bad & {p["reason"] for p in record["problems"]}, record["problems"][:5]


def cash_reduction_case(tmp_path, trading):
    series = closes()
    ex = date(2013, 6, 14)
    if not trading:
        for d in [d for d in DAYS if ex < d <= date(2013, 6, 24)]:
            del series["N59"][d]
    return phase_one(tmp_path, series=series, terms={"cessations": [CASH_REDUCTION]},
                     export_rows=[("N59", "Capital Reduction", ex)])


# A2 §1: "Conflicting or insufficient official evidence about an event, its terms or its dates aborts."
@pytest.mark.parametrize("flip,second", [(False, E0 + 12), (True, E0 + 12), (False, E2 + 3)],
                         ids=["both_due", "both_due_reordered", "second_effective_later"])
def test_two_swap_records_with_different_effective_dates_abort(flip, second):
    terms = dict(security="AAA", kind="swap", ratio=1.0, acquirer="ACQ", share_date=S[E0 + 30])
    records = [Cessation(effective=S[E0 + 5], source="c", **terms), Cessation(effective=S[second], source="d", **terms)]
    market = build(absent(E0 + 5), cessations=records[::-1] if flip else records, others={"ACQ": step(E0 + 8, 200)})
    with pytest.raises(PitAbort):  # today: the first record in the file sets the value
        simulator.simulate(market, FREE)


# A5 §1: "For a scheme row on a name that does not [keep trading], a cash, swap, cancellation or reduction
# record effective within 60 days governs and the row is not read; without one, the delayed-open rule aborts."
def test_a_scheme_row_on_a_name_that_stops_trading_is_not_priced_from_the_ex_date_open(tmp_path):
    series, ex = closes(), date(2013, 6, 14)
    for d in [d for d in DAYS if ex < d <= date(2013, 6, 24)]:
        del series["N59"][d]
    record = phase_one(tmp_path, series=series, export_rows=[("N59", "Scheme Of Arrangement", ex)])
    assert record["status"] == "fail", [x for x in record["demergers"] if x["symbol"] == "N59"]


# A5 §12: "'Anniversary', 'jubilee', 'one-time' and similar dividends count as special."
def test_any_jubilee_dividend_is_special():
    got = read_purpose("Golden Jubilee Dividend Rs 5 Per Share")
    assert got and got[0].component == "special"


# Protocol §2: "Record failed rules and unavailable names."
def test_phase_one_records_which_names_failed_eligibility(tmp_path):
    series = closes()
    del series["N59"][date(2012, 9, 14)]  # one close missing: ineligible through August 2013
    assert "N59" in json.dumps(phase_one(tmp_path, series=series)["arms"])


# Protocol §3: "Record session counts and dropped dates with listed-name and close counts."
def test_phase_one_records_dropped_dates(tmp_path):
    root = write_archive(tmp_path / "a", days=[d for d in DAYS if d != date(2012, 8, 15)])
    holidays = json.dumps({"2012-08-15": "circular"}).encode()
    (root / "terms" / "holidays.json").write_bytes(holidays)
    manifest = json.loads((root / "MANIFEST.json").read_text())
    for entry in manifest["files"]:
        if entry["path"] == "terms/holidays.json":
            entry["sha256"] = hashlib.sha256(holidays).hexdigest()
    (root / "MANIFEST.json").write_text(json.dumps(manifest))
    config = Config()
    record = runner.build_record(runner.Prepared(loader.load(root, universe_file(tmp_path, NAMES), WINDOW), config), config)
    assert record["status"] == "pass"
    assert "2012-08-15" in json.dumps(record)


# Protocol §6: "Report each affected portfolio, name, month or session, required input and available NSE evidence."
def test_an_invested_gate_abort_names_the_portfolio():
    data = simulator.Data(build())
    with pytest.raises(PitAbort) as e:
        report.run_arm(data, replace(FREE, top_divisor=100))  # an empty basket: 0% invested
    assert "basket" in str(e.value).lower()


@pytest.fixture
def finished(checked, tmp_path):
    out = tmp_path / "out"
    return run(checked, out, yahoo=yahoo(tmp_path), expected_yahoo_rows=None), (out / "RESULT.md").read_text()


# Protocol §10: "Read its summary, monthly and rebalance tables into research/momentum/pit/RESULT.md."
def test_result_md_has_the_rebalance_table(finished):
    first = finished[0]["arms"]["point_in_time"]["basket"]["rebalances"][0]
    assert first["execution"] in finished[1]  # the first execution is no period end, so only that table has it


# Protocol §6: "On abort report the gate, date and value"; the sensitivity run (A2 §1) is a reported run.
def test_result_md_says_why_the_sensitivity_run_is_missing(finished):
    result = {**finished[0], "sensitivity": {"label": "hindsight-dependent",
                                             "abort": [{"reason": "NO_ADV", "symbol": "N00", "date": None,
                                                        "detail": "x"}]}}
    assert "NO_ADV" in report.render(result)
