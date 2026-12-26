"""Amendments 10 and 11 from the files up: loader, CASES, the console and RESULT.md, on a synthetic archive."""
import hashlib
import json
import zipfile

import pytest

from experiments.pit import loader, report, runner
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.inputs import Config, OpenCase

from .archive_helpers import DAYS, NAMES, WINDOW, closes, universe_file, write_archive
from .test_runner import checked, declare, repo, run, yahoo  # noqa: F401 (fixtures)

I = {d: i for i, d in enumerate(DAYS)}
RANK = [max(d for d in DAYS if (d.year, d.month) == (2013, m)) for m in range(4, 9)]  # Apr..Aug
EXEC = [DAYS[I[r] + 1] for r in RANK]
MARK = next(d for d in DAYS if (d.year, d.month) == (2013, 10))
LEGAL, STOP = DAYS[I[EXEC[0]] + 3], DAYS[I[EXEC[1]] + 4]   # N05: legal date in month 1, suspended in month 2
LISTED = DAYS[I[EXEC[2]] + 5]                              # its acquirer lists in month 3
PAID, PREF = DAYS[I[EXEC[3]] + 4], DAYS[I[EXEC[4]] + 2]


def iso(d):
    return d.isoformat()


def swap(**kw):
    return {"security": "N05", "kind": "swap", "source": "scheme", "effective": iso(LEGAL), "ratio": 1.0,
            "acquirer": "NEWCO", "share_date": iso(STOP), "terms_dated": "2013-01-10", "listing_date": iso(LISTED),
            "listing_source": "listing circular", **kw}


PARTS = [{"type": "cash", "amount": 2.0, "paid": iso(PAID), "source": "letter"},
         {"type": "security", "units": 3, "isin": "INEPREF", "series": "P1", "source": "scheme", "payments": [
             {"type": "dividend", "amount": 0.5, "paid": iso(PAID), "ex_date": iso(PAID), "source": "letter"}]}]


def archive(tmp, cessations=None, series=None, universe=(), **terms):
    base = closes()
    base["N05"] = {d: v for d, v in base["N05"].items() if d < STOP}
    base["NEWCO"] = {d: 120.0 for d in DAYS if d >= LISTED}
    base["PREFCO"] = {d: 9.0 for d in DAYS if d >= PREF}
    base.update(series or {})
    if cessations is None:
        cessations = [swap(parts=PARTS)]
    cessations = [*cessations, {"security": "N05", "kind": "suspension", "source": "notice", "effective": iso(STOP)}]
    root = write_archive(tmp / "a", base, terms={"cessations": cessations, **terms}, codes={"PREFCO": "P1"},
                         isins={"PREFCO": "INEPREF"})
    return root, universe_file(tmp, NAMES[:55] + list(universe))


def load(tmp, *args, **kw):
    return loader.load(*archive(tmp, *args, **kw), WINDOW)


def prepared(loaded):
    return runner.Prepared(loaded, Config())


def security(loaded, symbol):
    return next(s for s, names in loaded.symbols.items() if symbol in names.values())


def test_the_loader_reads_the_new_fields_and_places_the_swap(tmp_path):
    got = load(tmp_path)
    s = security(got, "N05")
    record = next(c for c in got.cessations[s] if c.kind == "swap")
    assert (record.legal, record.effective) == (LEGAL, STOP)  # the ledger keeps both dates
    assert record.acquirer == security(got, "NEWCO") and record.listing_date == LISTED
    assert [p.type for p in record.parts] == ["cash", "security"] and record.parts[1].payments[0].ex_date == PAID
    assert min(got.part_closes["INEPREF", "P1"]) == PREF and got.part_closes["INEPREF", "P1"][PREF] == 9.0
    assert "PREFCO" not in {x for names in got.symbols.values() for x in names.values()}  # not a price series
    assert prepared(got).gate()[0] == []


def test_an_acquirer_that_lists_between_the_two_dates_needs_no_listing_date(tmp_path):
    record = {k: v for k, v in swap().items() if not k.startswith("listing")}
    listed = {"NEWCO": {d: 120.0 for d in DAYS if d >= DAYS[I[STOP] - 3]}}
    got = load(tmp_path, [record], listed)
    assert next(iter(got.cessations[security(got, "N05")])).acquirer == security(got, "NEWCO")
    assert not [p for p in got.problems if p.reason is Reason.UNMATCHED_ACTION_ROW]


def test_an_acquirer_that_lists_after_the_data_or_never_trades_is_no_file_problem(tmp_path):
    got = load(tmp_path, [swap(listing_date="2014-06-02")], {"NEWCO": {}})
    assert not [p for p in got.problems if p.reason is Reason.UNMATCHED_ACTION_ROW]
    assert prepared(got).gate()[0] == []


def test_an_acquirer_action_dated_before_the_listing_reaches_the_acquirer(tmp_path):
    split = {"symbol": "NEWCO", "kind": "split", "ex_date": iso(DAYS[I[LISTED] - 9]), "source": "x", "old_shares": 1,
             "new_shares": 2}
    got = load(tmp_path, actions=[split])
    assert [a.ex_date for a in got.actions[security(got, "NEWCO")]] == [DAYS[I[LISTED] - 9]]
    assert {p.reason for p in prepared(got).gate()[0]} == {Reason.MISSING_TERMS}


def test_a_listing_date_does_not_move_the_share_date_of_an_acquirer_that_had_traded(tmp_path):
    got = load(tmp_path, [swap()], {"NEWCO": {d: 120.0 for d in DAYS}})
    assert next(c for c in got.cessations[security(got, "N05")] if c.kind == "swap").share_date == STOP


def reused(tmp_path, **terms):
    """Another company, INEOLD, trades as NEWCO until the acquirer lists under that symbol. No symbol change says so."""
    data = {**closes(), "NEWCO": {d: 50.0 if d < LISTED else 120.0 for d in DAYS}}
    data["N05"] = {d: v for d, v in data["N05"].items() if d < STOP}
    root = write_archive(tmp_path / "a", data, terms={"cessations": [
        swap(), {"security": "N05", "kind": "suspension", "source": "notice", "effective": iso(STOP)}], **terms})
    for day in (d for d in DAYS if d < LISTED):
        path = root / "bhavcopy" / f"cm{day:%d}{day:%b}{day:%Y}bhav.csv.zip".replace(f"{day:%b}", f"{day:%b}".upper())
        rewrite(path, day)
    rehash(root)
    return loader.load(root, universe_file(tmp_path, NAMES[:55]), WINDOW)


def rewrite(path, day):
    with zipfile.ZipFile(path) as z:
        text = z.read(z.namelist()[0]).decode().replace("INENEWCO", "INEOLD")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("cm.csv", text)


def rehash(root):
    manifest = json.loads((root / "MANIFEST.json").read_text())
    for entry in manifest["files"]:
        entry["sha256"] = hashlib.sha256((root / entry["path"]).read_bytes()).hexdigest()
    (root / "MANIFEST.json").write_text(json.dumps(manifest))


def test_the_acquirer_is_who_holds_the_symbol_once_listed(tmp_path):
    got = reused(tmp_path)
    record = next(c for c in got.cessations["INEN05"] if c.kind == "swap")
    assert record.acquirer == "INENEWCO" and record.share_date == DAYS[I[LISTED] + 1]


def test_an_action_before_the_listing_under_a_reused_symbol_is_not_guessed(tmp_path):
    split = {"symbol": "NEWCO", "kind": "split", "ex_date": iso(DAYS[I[LISTED] - 9]), "source": "x", "old_shares": 1,
             "new_shares": 2}
    assert Reason.UNMATCHED_ACTION_ROW in {p.reason for p in reused(tmp_path, actions=[split]).problems}


@pytest.mark.parametrize("change", [
    {"parts": [{**PARTS[0], "note": "x"}]}, {"parts": [{**PARTS[1], "face_value": 10}]},
    {"parts": [{**PARTS[1], "payments": [{**PARTS[1]["payments"][0], "gross": 1}]}]},
    {"parts": [{k: v for k, v in PARTS[0].items() if k != "paid"}]}, {"parts": [{**PARTS[0], "amount": None}]},
    {"parts": [{**PARTS[0], "amount": -1}]}, {"parts": [{**PARTS[0], "source": ""}]},
    {"parts": [{**PARTS[0], "type": "bond"}]}, {"parts": [PARTS[0], {**PARTS[0], "source": "again"}]},
    {"parts": [PARTS[1], {**PARTS[1], "units": 1}]}, {"parts": {"type": "cash"}}, {"parts": None},
    {"parts": [{**PARTS[1], "payments": [{"type": "dividend", "amount": 1, "paid": iso(PAID), "source": "s"}]}]},
    {"parts": [{**PARTS[1], "payments": [{"type": "redemption", "amount": 1, "paid": iso(PAID), "source": "s",
                                          "ex_date": iso(PAID)}]}]},
    {"parts": [{**PARTS[1], "payments": PARTS[1]["payments"] * 2}]},
    {"kind": "reduction", "parts": PARTS[:1]}, {"kind": "reduction"}, {"listing_source": ""}, {"listing_date": None},
    {"legal": iso(LEGAL)},
])
def test_an_ill_formed_part_or_listing_is_a_schema_error(tmp_path, change):
    with pytest.raises(PitAbort) as exc:
        got = load(tmp_path, [swap(**change)])
        raise PitAbort([p for p in got.problems if p.reason is Reason.SCHEMA])
    assert exc.value.problems and {p.reason for p in exc.value.problems} == {Reason.SCHEMA}


def test_two_rows_for_one_second_security_abort(tmp_path):
    base = {"PREFTWO": {d: 9.5 for d in DAYS if d >= PREF}}
    data = {**closes(), "N05": {d: v for d, v in closes()["N05"].items() if d < STOP},
            "NEWCO": {d: 120.0 for d in DAYS if d >= LISTED}, "PREFCO": {d: 9.0 for d in DAYS if d >= PREF}, **base}
    root = write_archive(tmp_path / "a", data, terms={"cessations": [swap(parts=PARTS)]},
                         codes={"PREFCO": "P1", "PREFTWO": "P1"}, isins={"PREFCO": "INEPREF", "PREFTWO": "INEPREF"})
    with pytest.raises(PitAbort) as exc:
        loader.load(root, universe_file(tmp_path, NAMES[:55]), WINDOW)
    assert exc.value.problems[0].reason is Reason.DUPLICATE_ROW


CASE = {"security": "N07", "event": "demerger", "missing": "the official ex-date", "from": iso(EXEC[1]), "source": "searched"}


def test_the_open_cases_file_must_exist(tmp_path):
    root, universe = archive(tmp_path)
    manifest = json.loads((root / "MANIFEST.json").read_text())
    manifest["files"] = [f for f in manifest["files"] if f["path"] != "terms/open_cases.jsonl"]
    (root / "MANIFEST.json").write_text(json.dumps(manifest))
    (root / "terms" / "open_cases.jsonl").unlink()
    with pytest.raises(PitAbort) as exc:
        loader.load(root, universe, WINDOW)
    assert exc.value.problems[0].reason is Reason.MISSING_FILE


@pytest.mark.parametrize("change", [{"note": "x"}, {"missing": ""}, {"event": None}, {"source": ""}, {"from": 5},
                                    {"from": "soon"}, {"security": ""}])
def test_an_ill_formed_open_case_is_a_schema_error(tmp_path, change):
    with pytest.raises(PitAbort) as exc:
        load(tmp_path, open_cases=[{**CASE, **change}])
    assert exc.value.problems[0].reason is Reason.SCHEMA


@pytest.mark.parametrize("key", list(CASE))
def test_an_open_case_needs_every_field(tmp_path, key):
    with pytest.raises(PitAbort) as exc:
        load(tmp_path, open_cases=[{k: v for k, v in CASE.items() if k != key}])
    assert exc.value.problems[0].reason is Reason.SCHEMA


def test_an_open_case_reaches_the_company_and_aborts(tmp_path):
    got = load(tmp_path, open_cases=[CASE, {**CASE, "security": "N08", "from": None}])
    assert got.open_cases[security(got, "N07")] == [OpenCase("demerger", "the official ex-date", EXEC[1], "searched")]
    assert got.open_cases[security(got, "N08")][0].since is None
    found = prepared(got)
    assert {(p.reason, p.symbol) for p in found.gate()[0]} == {(Reason.OPEN_CASE, "N07"), (Reason.OPEN_CASE, "N08")}
    rows = found.cases()
    # CASES shows the company, the date, the event and the missing fact
    assert [(r[0], r[1], r[2], r[4]) for r in rows] == [
        ("N07", iso(EXEC[1]), "demerger", "the official ex-date"), ("N08", iso(DAYS[0]), "demerger", "the official ex-date")]


def test_an_early_open_case_on_a_name_that_is_only_ranked_aborts(tmp_path):
    # dated long before any rebalance window; N07 has no opening price at any rebalance, so it is never held
    root, universe = archive(tmp_path, open_cases=[{**CASE, "from": iso(DAYS[0])}])
    for day in EXEC:
        path = root / "bhavcopy" / f"cm{day:%d}{day:%b}{day:%Y}bhav.csv.zip".replace(f"{day:%b}", f"{day:%b}".upper())
        with zipfile.ZipFile(path) as z:
            lines = z.read(z.namelist()[0]).decode().splitlines()
        lines = [",".join([*x.split(",")[:2], "0", *x.split(",")[3:]]) if x.startswith("N07,") else x for x in lines]
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("cm.csv", "\n".join(lines) + "\n")
    rehash(root)
    found = prepared(loader.load(root, universe, WINDOW))
    for walk in found.walks.values():  # leave only what the runner finds by symbol
        assert "INEN07" not in walk.held
    found.scope.intervals = {}
    assert Reason.OPEN_CASE in {p.reason for p in found.gate()[0]}


def test_an_open_case_outside_the_scope_is_listed_nowhere_as_an_abort(tmp_path):
    # N07 stops for good a year before the first rebalance
    short = {"N07": {d: v for d, v in closes()["N07"].items() if d < DAYS[40]}}
    got = load(tmp_path, series=short, open_cases=[CASE])
    assert Reason.OPEN_CASE not in {p.reason for p in prepared(got).gate()[0]}


def test_an_open_case_for_a_company_first_traded_after_its_date(tmp_path):
    got = load(tmp_path, open_cases=[{**CASE, "security": "NEWCO", "from": iso(DAYS[3])}])
    assert security(got, "NEWCO") in got.open_cases
    assert {p.reason for p in prepared(got).gate()[0]} == {Reason.OPEN_CASE}  # its shares are due from N05's claim


def test_an_open_case_for_an_unknown_company_aborts(tmp_path):
    got = load(tmp_path, open_cases=[{**CASE, "security": "NOBODY"}])
    assert Reason.UNMATCHED_ACTION_ROW in {p.reason for p in prepared(got).gate()[0]}


def test_the_run_lists_waiting_claims_and_parts_and_the_check_does_not(tmp_path, repo, capsys):  # noqa: F811
    root, universe = archive(tmp_path)
    record = tmp_path / "check.json"
    got = runner.check(root, universe, record, repo=repo, window=WINDOW)
    assert got["status"] == "pass", got["problems"]
    seen = runner.cases_path(record).read_text() + capsys.readouterr().out
    assert "N05" not in seen and "NEWCO" not in seen
    declare(repo, record)
    out = tmp_path / "out"
    result = runner.run(root, universe, record, out, repo=repo, window=WINDOW, yahoo=yahoo(tmp_path),
                        expected_yahoo_rows=None)
    side = result["arms"]["point_in_time"]["benchmark"]
    first, last = STOP, LISTED
    assert [(x["security"], x["first"], x["last"], x["sessions"]) for x in side["waiting_claims"]] == [
        ("N05", iso(first), iso(last), I[last] - I[first] + 1)]
    # carried at the rebalance of July only: about 1 / 60 of equity
    assert 0.9 / 60 < side["waiting_claims"][0]["largest_share"] < 1.1 / 60
    text = (out / "RESULT.md").read_text()
    waiting = text.split("## Claims on companies not yet listed")[1].split("\n## ")[0]
    assert f"| point_in_time | N05 | {iso(first)} | {iso(last)} |" in waiting
    parts = text.split("## Later cash and second securities")[1].split("\n## ")[0]
    assert "security INEPREF P1" in parts and f"{iso(PAID)} dividend 1.5" in parts  # 3 units x 0.5
    assert f"{iso(PREF)} first close 27" in parts and f"{iso(PAID)} cash 2" in parts
