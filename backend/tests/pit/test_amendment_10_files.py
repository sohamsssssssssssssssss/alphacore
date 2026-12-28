"""Amendments 10 and 11 from the files up: loader, CASES, the console and RESULT.md, on a synthetic archive."""
import hashlib
import json
import zipfile
from datetime import timedelta

import pytest

from experiments.pit import loader, report, runner
from experiments.pit.aborts import PitAbort, Reason
from experiments.pit.inputs import Config, OpenCase

from .archive_helpers import DAYS, FILLER, MONTHS, NAMES, WINDOW, bhavcopy, closes, universe_file, write_archive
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


def archive(tmp, cessations=None, series=None, universe=(), rows=(), codes=None, isins=None, **terms):
    base = closes()
    base["N05"] = {d: v for d, v in base["N05"].items() if d < STOP}
    base["NEWCO"] = {d: 120.0 for d in DAYS if d >= LISTED}
    base["PREFCO"] = {d: 9.0 for d in DAYS if d >= PREF}
    base.update(series or {})
    if cessations is None:
        cessations = [swap(parts=PARTS)]
    cessations = [*cessations, {"security": "N05", "kind": "suspension", "source": "notice", "effective": iso(STOP)}]
    root = write_archive(tmp / "a", base, terms={"cessations": cessations, **terms}, export_rows=rows,
                         codes=codes or {"PREFCO": "P1"}, isins=isins or {"PREFCO": "INEPREF"})
    return root, universe_file(tmp, NAMES[:55] + list(universe))


def load(tmp, *args, **kw):
    tmp.mkdir(exist_ok=True)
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


def test_a_symbol_that_traded_before_the_swap_cannot_be_the_new_company(tmp_path):
    """The listing date says the acquirer is new, the files that its symbol is not: which company is meant is not known."""
    got = load(tmp_path, [swap()], {"NEWCO": {d: 120.0 for d in DAYS}})
    assert Reason.CONFLICTING_EVIDENCE in {p.reason for p in prepared(got).gate()[0]}
    got = load(tmp_path / "b", [swap(listing_date="2014-06-02")], {"NEWCO": {d: 70.0 for d in DAYS}})
    assert Reason.CONFLICTING_EVIDENCE in {p.reason for p in prepared(got).gate()[0]}


def reused(tmp_path, records=None, rows=(), **terms):
    """Another company, INEOLD, trades as NEWCO until the acquirer lists under that symbol. No symbol change says so."""
    data = {**closes(), "NEWCO": {d: 50.0 if d < LISTED else 120.0 for d in DAYS}}
    data["N05"] = {d: v for d, v in data["N05"].items() if d < STOP}
    root = write_archive(tmp_path / "a", data, export_rows=rows, terms={"cessations": [
        *(records or [swap()]), {"security": "N05", "kind": "suspension", "source": "notice", "effective": iso(STOP)}], **terms})
    for day in (d for d in DAYS if d < LISTED):
        path = root / "bhavcopy" / name(day)
        rewrite(path, day)
    rehash(root)
    return loader.load(root, universe_file(tmp_path, NAMES[:55]), WINDOW)


def name(day):
    return f"cm{day:%d%b%Y}".upper().replace("CM", "cm") + "bhav.csv.zip"


def rewrite(path, day, old="INENEWCO", new="INEOLD"):
    with zipfile.ZipFile(path) as z:
        text = z.read(z.namelist()[0]).decode().replace(old, new)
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
    assert Reason.UNMATCHED_SYMBOL in {p.reason for p in reused(tmp_path, actions=[split]).problems}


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
    {"kind": "reduction", "parts": PARTS[:1]}, {"kind": "reduction"}, {"parts": [{**PARTS[1], "units": 0}]}, {"listing_source": ""}, {"listing_date": None},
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
        path = root / "bhavcopy" / name(day)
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


# ---------------------------------------------------------------- found by the first review and the mutants

SPLIT_ROW = "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 5/- Per Share"


def gate(loaded):
    return {p.reason for p in prepared(loaded).gate()[0]}


@pytest.mark.parametrize("ahead", [9, 3, 0, -1])
def test_an_export_row_of_the_acquirer_before_its_first_close_is_read(tmp_path, ahead):
    # it first closes two sessions after the listing date; the row falls before, on and after that date
    first = {"NEWCO": {d: 120.0 for d in DAYS if d >= DAYS[I[LISTED] + 2]}}
    got = load(tmp_path, series=first, rows=[("NEWCO", SPLIT_ROW, DAYS[I[LISTED] - ahead])])
    assert gate(got) == {Reason.MISSING_TERMS}
    confirmed = [swap(basis_confirmed="letter")]
    got = load(tmp_path / "b", confirmed, first, rows=[("NEWCO", SPLIT_ROW, DAYS[I[LISTED] - ahead])])
    assert gate(got) == set()


def test_an_unreadable_row_of_the_acquirer_since_the_terms_is_in_scope(tmp_path):
    got = load(tmp_path, rows=[("NEWCO", "Fv Chng Frm 10 To 5 As Per Orders", DAYS[I[LEGAL] - 20])])
    assert Reason.UNREADABLE_PURPOSE in gate(got)


def test_a_confirmed_typed_split_between_listing_and_first_close(tmp_path):
    split = {"symbol": "NEWCO", "kind": "split", "ex_date": iso(DAYS[I[LISTED] + 1]), "source": "x", "old_shares": 1,
             "new_shares": 2}
    first = {"NEWCO": {d: 120.0 for d in DAYS if d >= DAYS[I[LISTED] + 3]}}
    assert gate(load(tmp_path, [swap(basis_confirmed="c")], first, actions=[split])) == set()
    assert gate(load(tmp_path / "b", [swap()], first, actions=[split])) == {Reason.MISSING_TERMS}


def same_symbol(tmp_path, rows=(), record=None, **terms):
    """The new company lists as N05 too, under another ISIN, and a sourced link says the ISIN does not continue."""
    data = {**closes()}
    data["N05"] = {d: (v if d < STOP else 120.0) for d, v in data["N05"].items() if d < STOP or d >= LISTED}
    root = write_archive(tmp_path / "a", data, export_rows=rows, terms={
        "isin_links": [{"old": "INEN05", "new": "INENEW", "effective": iso(LISTED), "kind": "scheme", "continuing": False, "source": "x"}],
        "cessations": [{**(record or swap(acquirer="N05")), "isin": "INEN05"},  # both had the symbol (A12, 4)
                       {"security": "N05", "isin": "INEN05", "kind": "suspension", "source": "notice", "effective": iso(STOP)}], **terms})
    for day in (d for d in DAYS if d >= LISTED):
        rewrite(root / "bhavcopy" / name(day), day, "INEN05,", "INENEW,")
    rehash(root)
    return loader.load(root, universe_file(tmp_path, NAMES[:55]), WINDOW)


def pay(day):
    return {"symbol": "N05", "kind": "dividend", "ex_date": iso(day), "source": "x", "amount": 1.0}


def test_an_acquirer_that_takes_the_old_symbol(tmp_path):
    """Both companies have the symbol: a typed action is the one's whose ISIN it states (A12, 4)."""
    got = same_symbol(tmp_path, actions=[{**pay(DAYS[I[STOP] - 9]), "isin": "INEN05"}])
    assert next(c for c in got.cessations["INEN05"] if c.kind == "swap").acquirer == "INENEW"
    assert [a.ex_date for a in got.actions["INEN05"]] == [DAYS[I[STOP] - 9]] and "INENEW" not in got.actions
    assert "N05" not in {p.symbol for p in got.problems}


def test_rows_of_the_old_company_after_its_last_trade(tmp_path):
    # legal date and swap session coincide here: last trade the session before STOP, swap five sessions later
    late = swap(acquirer="N05", effective=iso(DAYS[I[STOP] + 5]), share_date=iso(DAYS[I[STOP] + 5]))
    row = lambda day: [("N05", "Dividend - Rs 20 Per Share", day)]
    got = same_symbol(tmp_path, row(DAYS[I[STOP] - 2]), late)
    assert [a.amount for a in got.actions["INEN05"]] == [20.0] and not got.actions.get("INENEW")
    assert "N05" not in {p.symbol for p in got.problems}
    for k in (2, 7):  # one name for both, and neither ISIN traded that day (A12, 4)
        (tmp_path / str(k)).mkdir()
        assert Reason.UNMATCHED_SYMBOL in gate(same_symbol(tmp_path / str(k), row(DAYS[I[STOP] + k]), late))


def test_an_open_case_on_the_old_company_after_the_new_one_took_its_symbol(tmp_path):
    got = same_symbol(tmp_path, open_cases=[{**CASE, "security": "N05", "from": iso(DAYS[I[LISTED] + 20])}])
    assert set(got.open_cases) == {"INEN05", "INENEW"} and Reason.OPEN_CASE in gate(got)


def test_the_symbol_conflict_is_found_for_a_renamed_company(tmp_path):
    data = {**closes(), "NEWCO": {d: 50.0 for d in DAYS}}
    old = {d: v for d, v in data.pop("N05").items() if d < STOP}
    change = DAYS[I[RANK[0]] - 9]
    data["AOLD"], data["N05"] = ({d: v for d, v in old.items() if (d < change) is early} for early in (True, False))
    root = write_archive(tmp_path / "a", data, isins={"AOLD": "INEN05"}, changes=f"x,AOLD,N05,{change:%d-%b-%Y}\n",
                         lists={m: [n if n != "N05" or m > (2013, 3) else "AOLD" for n in NAMES] + FILLER for m in MONTHS},
                         terms={"cessations": [
                             swap(), {"security": "N05", "kind": "suspension", "source": "notice", "effective": iso(STOP)}]})
    got = loader.load(root, universe_file(tmp_path, NAMES[:55]), WINDOW)
    assert gate(got) == {Reason.CONFLICTING_EVIDENCE}


@pytest.mark.parametrize("record, row", [("NEWCO", "NEWER"), ("NEWER", "NEWCO"), ("NEWCO", "NEWCO")])
def test_an_acquirer_renamed_after_it_listed(tmp_path, record, row):
    moved = DAYS[I[LISTED] + 8]
    series = {"NEWCO": {d: 120.0 for d in DAYS if LISTED <= d < moved}, "NEWER": {d: 120.0 for d in DAYS if d >= moved}}
    base = {**closes(), **series}
    base["N05"] = {d: v for d, v in base["N05"].items() if d < STOP}
    root = write_archive(tmp_path / "a", base, isins={"NEWER": "INENEWCO"}, changes=f"x,NEWCO,NEWER,{moved:%d-%b-%Y}\n",
                         export_rows=[(row, SPLIT_ROW, DAYS[I[LISTED] - 4])], terms={"cessations": [
                             swap(acquirer=record),
                             {"security": "N05", "kind": "suspension", "source": "notice", "effective": iso(STOP)}]})
    assert gate(loader.load(root, universe_file(tmp_path, NAMES[:55]), WINDOW)) == {Reason.MISSING_TERMS}


def test_a_no_effect_record_names_its_source(tmp_path):
    rows = [("N07", "Dividend - Rs 5 Per Share", STOP), ("N07", "Interim Dividend - Rs 1 Per Share", STOP)]
    idle = {"symbol": "N07", "kind": "no_effect_scheme", "ex_date": iso(STOP), "row": rows[0][1], "source": " "}
    assert Reason.UNDOCUMENTED_EVENT in gate(load(tmp_path, rows=rows, actions=[idle]))


def test_a_listing_date_before_the_swap_session_is_only_information(tmp_path):
    day = DAYS[I[LEGAL] + 5]
    got = load(tmp_path, [swap(listing_date=iso(day), suspended=iso(LEGAL))],
               {"NEWCO": {d: 120.0 for d in DAYS if d >= day}, "N05": {d: v for d, v in closes()["N05"].items() if d < STOP}})
    assert next(c for c in got.cessations["INEN05"] if c.kind == "swap").share_date == STOP
    assert Reason.CONFLICTING_EVIDENCE not in {p.reason for p in got.problems}


def test_an_acquirer_that_lists_while_the_old_shares_are_suspended(tmp_path):
    stop = DAYS[I[STOP] + 9]  # suspended on STOP, the swap takes effect later, the acquirer lists in between
    day = DAYS[I[STOP] + 4]
    record = swap(effective=iso(stop), suspended=iso(STOP), share_date=iso(stop), listing_date=iso(day))
    got = load(tmp_path, [record], {"NEWCO": {d: 120.0 for d in DAYS if d >= day}})
    assert not {p.reason for p in got.problems} & {Reason.CONFLICTING_EVIDENCE, Reason.UNMATCHED_ACTION_ROW}


def test_an_acquirer_that_was_to_take_the_old_symbol_but_never_trades(tmp_path):
    record = swap(acquirer="N05", isin="INEN05")
    stop = {"security": "N05", "isin": "INEN05", "kind": "suspension", "source": "n", "effective": iso(STOP)}
    root, universe = archive(tmp_path, [record, stop], {"NEWCO": {}})
    path = root / "terms" / "cessations.jsonl"
    path.write_text("".join(x + "\n" for x in path.read_text().splitlines()[:2]))  # without the helper's own, which states no ISIN
    rehash(root)
    got = loader.load(root, universe, WINDOW)
    assert next(c for c in got.cessations["INEN05"] if c.kind == "swap").acquirer != "INEN05"
    assert Reason.NO_ACQUIRER_CLOSE in gate(got)


def test_parts_belong_to_a_swap_or_cash_record(tmp_path):
    record = {"security": "N05", "kind": "reduction", "source": "s", "effective": iso(LEGAL), "ratio": 0.5, "parts": PARTS[:1]}
    with pytest.raises(PitAbort) as exc:
        load(tmp_path, [record])
    assert exc.value.problems[0].reason is Reason.SCHEMA


def second_rows(tmp_path, *rows, series=None, records=None, symbol="PREFCO", **terms):
    root, universe = archive(tmp_path, records, series=series or {"PREFCO": {d: 9.0 for d in DAYS if d >= PREF}}, **terms)
    path = root / "actions" / "nse.csv"
    path.write_text(path.read_text() + "".join(
        f'"{symbol}","P Ltd.","{s}","{p}","10","{d:%d-%b-%Y}","-","-","-"\n' for s, p, d in rows))
    rehash(root)
    return loader.load(root, universe, WINDOW)


def test_dividends_of_the_second_security_in_the_official_file(tmp_path):
    unpaid = DAYS[I[PREF] - 1]
    got = second_rows(tmp_path, ("P1", "Dividend - Rs 2 Per Share", unpaid))
    assert got.part_dividends == {("INEPREF", "P1"): {unpaid: [2.0]}} and Reason.MISSING_TERMS in gate(got)
    known = second_rows(tmp_path / "b", ("P1", "Dividend - Rs 0.5 Per Share", PAID))  # PARTS has its payment
    assert gate(known) == set()
    # typed for the second security: a dividend is no share event, and a no-effect record takes the row away
    typed = {"symbol": "PREFCO", "kind": "dividend", "ex_date": iso(unpaid), "source": "x", "amount": 2.0}
    got = second_rows(tmp_path / "c", actions=[typed])
    assert got.part_events == {("INEPREF", "P1"): set()} and got.part_dividends == {("INEPREF", "P1"): {unpaid: [2.0]}}
    idle = {"symbol": "PREFCO", "kind": "no_effect_scheme", "ex_date": iso(unpaid), "source": "x", "row": "Dividend - Rs 2 Per Share"}
    got = second_rows(tmp_path / "d", ("P1", "Dividend - Rs 2 Per Share", unpaid), actions=[idle])
    assert got.part_dividends == {("INEPREF", "P1"): {}} and gate(got) == set()


def test_rows_of_a_second_security_that_never_trades(tmp_path):
    """Nothing links its ISIN to a symbol, so any row of its series may be meant until a typed record quotes it."""
    redeemed = {**PARTS[1], "payments": [{"type": "redemption", "amount": 9.0, "paid": iso(PAID), "source": "s"}]}
    for k, symbol in enumerate(("N05", "NEWCO", "OTHER")):
        got = second_rows(tmp_path / str(k), ("P1", SPLIT_ROW, DAYS[I[PAID] - 5]), series={"PREFCO": {}}, symbol=symbol,
                          records=[swap(parts=[redeemed])])
        assert got.part_events == {("INEPREF", "P1"): {DAYS[I[PAID] - 5]}} and gate(got) == {Reason.MISSING_TERMS}
    idle = {"symbol": "OTHER", "kind": "no_effect_scheme", "ex_date": iso(DAYS[I[PAID] - 5]), "source": "x", "row": SPLIT_ROW}
    got = second_rows(tmp_path / "idle", ("P1", SPLIT_ROW, DAYS[I[PAID] - 5]), series={"PREFCO": {}}, symbol="OTHER",
                      records=[swap(parts=[redeemed])], actions=[idle])
    assert gate(got) == set()


def test_a_capital_reduction_record_of_the_second_security(tmp_path):
    part = {**PARTS[1], "isin": "INEN10", "series": "EQ", "payments": []}
    day = DAYS[I[LEGAL] - 9]
    got = load(tmp_path, [swap(parts=[part]), {"security": "N10", "kind": "reduction", "source": "s", "ratio": 0.5,
                                               "effective": iso(day)}])
    assert got.part_events == {("INEN10", "EQ"): {day}}


def test_an_export_row_under_a_reused_symbol_is_not_guessed(tmp_path):
    got = reused(tmp_path, rows=[("NEWCO", SPLIT_ROW, DAYS[I[LISTED] - 9])])
    assert Reason.UNMATCHED_SYMBOL in {p.reason for p in got.problems}


def test_open_cases_under_a_reused_symbol(tmp_path):
    case = {**CASE, "security": "NEWCO"}
    early = reused(tmp_path, open_cases=[{**case, "from": iso(DAYS[I[LISTED] - 9])}])
    assert set(early.open_cases) == {"INEOLD", "INENEWCO"}  # either may be meant
    (tmp_path / "b").mkdir()
    late = reused(tmp_path / "b", open_cases=[{**case, "from": iso(DAYS[I[LISTED] + 9])}])
    assert set(late.open_cases) == {"INEOLD", "INENEWCO"}  # its author may have looked the symbol up today
    (tmp_path / "c").mkdir()
    assert set(reused(tmp_path / "c", open_cases=[{**case, "from": None}]).open_cases) == {"INEOLD", "INENEWCO"}


def test_the_acquirer_s_symbol_changes_hands_before_a_moved_swap_session(tmp_path):
    # NEWCO changes hands on LISTED; N05 trades to the session before it. The record also says when it was suspended.
    record = {k: v for k, v in swap(suspended=iso(LEGAL)).items() if not k.startswith("listing")}
    data = {**closes(), "NEWCO": {d: 50.0 if d < LISTED else 120.0 for d in DAYS}}
    data["N05"] = {d: v for d, v in data["N05"].items() if d < LISTED}
    root = write_archive(tmp_path / "a", data, terms={"cessations": [
        record, {"security": "N05", "kind": "suspension", "source": "notice", "effective": iso(LISTED)}]})
    for day in (d for d in DAYS if d < LISTED):
        rewrite(root / "bhavcopy" / name(day), day)
    rehash(root)
    got = loader.load(root, universe_file(tmp_path, NAMES[:55]), WINDOW)
    assert Reason.CONFLICTING_EVIDENCE in gate(got)  # no rule says which of the two dates names it


def test_the_acquirer_is_renamed_before_a_moved_swap_session(tmp_path):
    renamed = DAYS[I[LEGAL] + 5]
    data = {**closes(), "ACQN": {d: 50.0 for d in DAYS}}
    data["N05"] = {d: v for d, v in data["N05"].items() if d < STOP}
    record = {k: v for k, v in swap(acquirer="ACQ").items() if not k.startswith("listing")}
    root = write_archive(tmp_path / "a", data, isins={"ACQN": "INEQ1"},
                         changes=f"x,ACQ,ACQN,{renamed:%d-%b-%Y}\n", terms={"cessations": [
        record, {"security": "N05", "kind": "suspension", "source": "notice", "effective": iso(STOP)}]})
    for day in (d for d in DAYS if d < renamed):
        rewrite(root / "bhavcopy" / name(day), day, "ACQN,", "ACQ,")
    rehash(root)
    got = loader.load(root, universe_file(tmp_path, NAMES[:55]), WINDOW)
    assert next(c for c in got.cessations["INEN05"] if c.kind == "swap").acquirer == "INEQ1" and gate(got) == set()


def test_an_acquirer_whose_first_close_comes_a_few_sessions_after_it_lists(tmp_path):
    got = load(tmp_path, [swap()], {"NEWCO": {d: 120.0 for d in DAYS if d >= DAYS[I[LISTED] + 3]}})
    assert next(c for c in got.cessations["INEN05"] if c.kind == "swap").acquirer == "INENEWCO"


@pytest.mark.parametrize("how", ["export", "typed", "its own series"])
def test_a_share_event_of_the_second_security_is_found(tmp_path, how):
    day = DAYS[I[STOP] - 2]
    equity = dict(codes={"NONE": "EQ"}, isins={"PREFCO": "INEPREF"},
                  series={"PREFCO": {d: 9.0 for d in DAYS}})
    eq = [swap(parts=[{**PARTS[1], "series": "EQ", "payments": []}])]
    if how == "export":
        got = load(tmp_path, eq, rows=[("PREFCO", "Bonus 1:1", day)], **equity)
    elif how == "typed":
        got = load(tmp_path, [swap(parts=PARTS)], series={"PREFCO": {d: 9.0 for d in DAYS}}, actions=[
            {"symbol": "PREFCO", "kind": "split", "ex_date": iso(day), "source": "x", "old_shares": 1, "new_shares": 2}])
    else:
        root, universe = archive(tmp_path, series={"PREFCO": {d: 9.0 for d in DAYS}})
        path = root / "actions" / "nse.csv"
        path.write_text(path.read_text() + f'"PREFCO","P Ltd.","P1","{SPLIT_ROW}","10","{day:%d-%b-%Y}","-","-","-"\n'
                        f'"PREFCO","P Ltd.","P1","Dividend - Rs 2 Per Share","10","{DAYS[I[STOP] - 1]:%d-%b-%Y}","-","-","-"\n'
                        f'"PREFCO","P Ltd.","P1","Redemption","10","{DAYS[I[STOP] - 1]:%d-%b-%Y}","-","-","-"\n')
        rehash(root)
        got = loader.load(root, universe, WINDOW)
    # in its own series there is also a redemption the record does not have
    assert list(got.part_events.values()) == [{day} | ({DAYS[I[STOP] - 1]} if how == "its own series" else set())]
    assert Reason.MISSING_TERMS in gate(got)


def test_a_second_security_under_the_symbol_of_a_loaded_company(tmp_path):
    root, universe = archive(tmp_path)
    for day in DAYS:
        if day >= PREF:
            rewrite(root / "bhavcopy" / name(day), day, "PREFCO,", "NEWCO,")
    rehash(root)
    got = loader.load(root, universe, WINDOW)
    assert got.rows["INENEWCO"][PREF].close == 120.0 and got.part_closes["INEPREF", "P1"][PREF] == 9.0
    assert gate(got) == set()
    got = second_rows(tmp_path / "b", ("EQ", SPLIT_ROW, DAYS[I[PREF] + 3]), symbol="N05")
    assert got.part_events == {("INEPREF", "P1"): set()}  # a row of the company's ordinary shares, not of this one


def test_weekend_and_empty_closes_of_a_second_security_do_not_count(tmp_path):
    data = {"PREFCO": {d: 0.0 if d == PREF else 9.0 for d in DAYS if d >= PREF}}
    root, universe = archive(tmp_path, series=data)
    saturday = next(d for d in DAYS if d > EXEC[3] and d.weekday() == 4) + timedelta(1)
    plain = bhavcopy(saturday, {"N01": {saturday: 100.0}, "PREFCO": {saturday: 5.0}}, (), {"PREFCO": "INEPREF"}, {"PREFCO": "P1"})
    (root / "bhavcopy" / name(saturday)).write_bytes(plain)
    manifest = json.loads((root / "MANIFEST.json").read_text())
    manifest["files"].append({"path": f"bhavcopy/{name(saturday)}", "sha256": ""})
    (root / "MANIFEST.json").write_text(json.dumps(manifest))
    rehash(root)
    assert min(loader.load(root, universe, WINDOW).part_closes["INEPREF", "P1"]) == DAYS[I[PREF] + 1]


def test_an_open_case_is_found_by_symbol_where_the_company_rows_have_a_hole(tmp_path):
    got = load(tmp_path, open_cases=[CASE])
    del got.rows["INEN07"][DAYS[I[RANK[-1]] - 3]]  # the raw checks of A2 look at the symbol's rows, not the company's
    for rank in RANK:
        got.members["point_in_time"][rank] = got.members["point_in_time"][rank] - {"INEN07"}
        got.members["frozen_list"][rank] = got.members["frozen_list"][rank] - {"INEN07"}
    found = prepared(got)
    assert Reason.OPEN_CASE in {p.reason for p in found.gate()[0]}
    assert [r[0] for r in found.cases()] == ["N07"]


def test_the_words_of_an_open_case_stay_in_their_cell(tmp_path):
    got = load(tmp_path, open_cases=[{**CASE, "missing": "the date | or\nthe ratio"}])
    assert [r[4] for r in prepared(got).cases()] == ["the date / or the ratio"]


# ---------------------------------------------------------------- found by the third review

@pytest.mark.parametrize("purpose, event", [
    ("Redemption", True), ("Annual General Meeting", False),
    ("Redemption And Final Dividend - Rs 2", True), ("Redemption / Face Value Split From Rs 10 To Rs 5", True),
    ("Interest Payment", True), ("Fv Chng Frm 10 To 5", True), ("Bonus 1:1", True)])
def test_what_a_row_of_a_second_security_says(tmp_path, purpose, event):
    day = DAYS[I[PREF] - 3]
    got = second_rows(tmp_path, ("P1", purpose, day))
    assert got.part_events == {("INEPREF", "P1"): {day} if event else set()}
    assert gate(got) == ({Reason.MISSING_TERMS} if event else set())


def test_a_typed_record_clears_only_the_row_it_quotes(tmp_path):
    day, rows = DAYS[I[PREF] - 3], ("Dividend - Rs 2 Per Share", SPLIT_ROW, "Special Dividend - Rs 3 Per Share")
    idle = {"symbol": "PREFCO", "kind": "no_effect_scheme", "ex_date": iso(day), "source": "x", "row": rows[0]}
    got = second_rows(tmp_path, *[("P1", p, day) for p in rows], actions=[idle])
    assert got.part_events == {("INEPREF", "P1"): {day}} and got.part_dividends == {("INEPREF", "P1"): {day: [3.0]}}


def test_a_row_under_a_later_symbol_of_the_second_security(tmp_path):
    day = DAYS[I[PREF] - 3]
    root, universe = archive(tmp_path)
    (root / "symbolchange.csv").write_text(f"NAME,OLD,NEW,DATE\nx,PREFCO,PREFNEW,{DAYS[-1] + timedelta(90):%d-%b-%Y}\n")
    path = root / "actions" / "nse.csv"
    path.write_text(path.read_text() + f'"PREFNEW","P Ltd.","P1","{SPLIT_ROW}","10","{day:%d-%b-%Y}","-","-","-"\n')
    rehash(root)
    assert gate(loader.load(root, universe, WINDOW)) == {Reason.MISSING_TERMS}


def test_a_typed_record_that_quotes_a_row_of_the_second_security_is_not_the_company_s(tmp_path):
    # both trade as N05; the record quotes the P1 row
    root, universe = archive(tmp_path)
    day = DAYS[I[PREF] - 3]
    for d in (d for d in DAYS if d >= PREF):
        rewrite(root / "bhavcopy" / name(d), d, "PREFCO,", "N05,")
    path = root / "actions" / "nse.csv"
    path.write_text(path.read_text() + f'"N05","P Ltd.","P1","{SPLIT_ROW}","10","{day:%d-%b-%Y}","-","-","-"\n')
    record = {"symbol": "N05", "kind": "split", "ex_date": iso(day), "source": "x", "old_shares": 1, "new_shares": 2,
              "row": SPLIT_ROW}
    (root / "terms" / "actions.jsonl").write_text(json.dumps(record) + "\n")
    rehash(root)
    got = loader.load(root, universe, WINDOW)
    assert not got.actions.get("INEN05") and got.part_events == {("INEPREF", "P1"): {day}}


def test_typed_records_of_a_second_security_that_is_a_loaded_company(tmp_path):
    part = {**PARTS[1], "isin": "INEN10", "series": "EQ", "payments": []}
    day = DAYS[I[LEGAL] - 9]
    typed = [{"symbol": "N10", "kind": "split", "ex_date": iso(day), "source": "x", "old_shares": 1, "new_shares": 2},
             {"symbol": "N10", "kind": "dividend", "ex_date": iso(DAYS[I[day] + 1]), "source": "x", "amount": 2.0}]
    got = load(tmp_path, [swap(parts=[part])], actions=typed)
    assert got.part_events == {("INEN10", "EQ"): {day}} and got.part_dividends == {("INEN10", "EQ"): {DAYS[I[day] + 1]: [2.0]}}
    assert len(got.actions["INEN10"]) == 2  # and they stay the company's own


def test_a_row_of_the_series_under_another_symbol_is_logged(tmp_path):
    got = second_rows(tmp_path, ("P1", SPLIT_ROW, DAYS[I[PREF] - 3]), symbol="OTHER")
    assert [r["symbol"] for r in got.logged_rows if r["series"] == "P1"] == ["OTHER"] and gate(got) == set()


def test_an_open_case_on_an_acquirer_that_never_trades(tmp_path):
    got = load(tmp_path, [swap(listing_date="2014-06-02")], {"NEWCO": {}}, open_cases=[{**CASE, "security": "NEWCO"}])
    assert set(got.open_cases) == {"NEWCO"} and gate(got) == {Reason.OPEN_CASE}


def test_a_redemption_in_the_official_file_needs_its_payment(tmp_path):
    day = DAYS[I[PREF] + 9]
    paid = {**PARTS[1], "payments": [*PARTS[1]["payments"], {"type": "redemption", "amount": 9.0, "paid": iso(day), "source": "s"}]}
    for k, (purpose, event) in enumerate([("Redemption", False), ("Redemption Of Preference Shares", False),
                                          ("Part Redemption Rs 4 Per Share", True)]):
        got = second_rows(tmp_path / str(k), ("P1", purpose, DAYS[I[PREF] - 3]), records=[swap(parts=[paid])])
        assert got.part_events == {("INEPREF", "P1"): {DAYS[I[PREF] - 3]} if event else set()}


# ---------------------------------------------------------------- found by the fourth review

@pytest.mark.parametrize("kind", ["no_effect_scheme", "dividend"])
def test_a_typed_record_of_a_second_security_names_its_source(tmp_path, kind):
    day, row = DAYS[I[PREF] - 3], "Dividend - Rs 2 Per Share"
    record = {"symbol": "PREFCO", "kind": kind, "ex_date": iso(day), "source": " ", "row": row}
    if kind == "dividend":
        record["amount"] = 0.5
    part = {**PARTS[1], "payments": [{**PARTS[1]["payments"][0], "ex_date": iso(day), "paid": iso(day)}]}
    got = second_rows(tmp_path, ("P1", row, day), records=[swap(parts=[part])], actions=[record])
    assert gate(got) == {Reason.MISSING_TERMS}


def test_a_reduction_record_of_an_unlisted_acquirer_whose_symbol_had_another_holder(tmp_path):
    record = {"security": "NEWCO", "kind": "reduction", "source": "s", "ratio": 0.9, "effective": iso(DAYS[I[LISTED] - 9])}
    assert Reason.UNMATCHED_SYMBOL in gate(reused(tmp_path, [swap(), record]))
    got = load(tmp_path / "b", [swap(), record])  # nobody else had the symbol: it is the acquirer's
    assert gate(got) == {Reason.MISSING_TERMS}


def test_an_open_case_on_the_issuer_of_a_second_security(tmp_path):
    part = {**PARTS[1], "series": "EQ", "payments": []}
    got = load(tmp_path, [swap(parts=[part])], codes={"NONE": "EQ"}, isins={"PREFCO": "INEPREF"},
               open_cases=[{**CASE, "security": "PREFCO", "from": iso(DAYS[I[PREF] - 5])}])
    assert gate(got) == {Reason.OPEN_CASE}


def test_a_typed_record_of_a_loaded_company_replaces_the_row_of_its_shares_as_a_part(tmp_path):
    part = {**PARTS[1], "isin": "INEN10", "series": "EQ", "payments": []}
    day, row = DAYS[I[LEGAL] - 9], "Dividend - Rs 2 Per Share"
    idle = {"symbol": "N10", "kind": "no_effect_scheme", "ex_date": iso(day), "source": "x", "row": row}
    got = load(tmp_path, [swap(parts=[part])], rows=[("N10", row, day)], actions=[idle])
    assert got.part_dividends == {("INEN10", "EQ"): {}}
    got = load(tmp_path / "b", [swap(parts=[{**PARTS[1], "isin": "INEN10X"}])], rows=[("N10", row, day)],
               series={"N10": closes()["N10"], "N10X": {}})
    assert got.part_dividends == {("INEN10X", "P1"): {}}


def test_a_row_of_the_ordinary_shares_under_the_symbol_both_use(tmp_path):
    root, universe = archive(tmp_path, rows=[("N05", "Dividend - Rs 2 Per Share", DAYS[I[LEGAL] - 9])])
    for d in (d for d in DAYS if d >= PREF):
        rewrite(root / "bhavcopy" / name(d), d, "PREFCO,", "N05,")
    rehash(root)
    assert loader.load(root, universe, WINDOW).part_dividends == {("INEPREF", "P1"): {}}


# ---------------------------------------------------------------- found by the fifth review

@pytest.mark.parametrize("named, exported", [("BE", "EQ"), ("EQ", "BE"), ("EQ", "BZ")])
def test_rows_of_a_part_in_another_of_the_ordinary_series(tmp_path, named, exported):
    part, day = {**PARTS[1], "series": named, "payments": []}, DAYS[I[PREF] - 3]
    for k, purpose in enumerate(("Dividend - Rs 2 Per Share", SPLIT_ROW)):
        got = second_rows(tmp_path / str(k), (exported, purpose, day), records=[swap(parts=[part])],
                          codes={"PREFCO": named}, isins={"PREFCO": "INEPREF"})
        assert Reason.MISSING_TERMS in gate(got)
    got = second_rows(tmp_path / "p", ("P1", SPLIT_ROW, day), records=[swap(parts=[part])], codes={"PREFCO": named},
                      isins={"PREFCO": "INEPREF"})
    assert got.part_events == {("INEPREF", named): set()}


def test_official_redemption_rows_are_matched_to_the_recorded_one(tmp_path):
    first, paid = DAYS[I[PREF] - 9], DAYS[I[PREF] - 3]
    record = swap(parts=[{**PARTS[1], "payments": [{"type": "redemption", "amount": 9.0, "paid": iso(paid), "source": "s"}]}])
    def of(name, *rows):
        return gate(second_rows(tmp_path / name, *[("P1", p, d) for p, d in rows], records=[record], series={"PREFCO": {}}))
    assert of("one", ("Redemption", first)) == of("same", ("Redemption", paid)) == set()
    assert of("two", ("Redemption", first), ("Redemption Of Preference Shares", paid)) == {Reason.MISSING_TERMS}
    assert of("part", ("Redemption Of Part Preference Shares", first)) == {Reason.MISSING_TERMS}
    assert of("partial", ("Redemption Of Partial Preference Shares", first)) == {Reason.MISSING_TERMS}


def test_a_redemption_row_after_the_recorded_payment(tmp_path):
    day = DAYS[I[PREF] - 9]
    record = swap(parts=[{**PARTS[1], "payments": [{"type": "redemption", "amount": 9.0, "paid": iso(day), "source": "s"}]}])
    got = second_rows(tmp_path, ("P1", "Redemption", DAYS[I[day] + 1]), records=[record], series={"PREFCO": {}})
    assert got.part_events == {("INEPREF", "P1"): {DAYS[I[day] + 1]}}


def test_a_percentage_dividend_of_a_part_uses_the_face_value_of_its_row(tmp_path):
    day = DAYS[I[PREF] - 3]
    got = second_rows(tmp_path, ("P1", "Dividend - 20%", day))  # the helper writes a face value of 10
    assert got.part_dividends == {("INEPREF", "P1"): {day: [2.0]}}


def test_a_split_known_only_from_an_isin_link(tmp_path):
    link = lambda old, new, day: [{"old": old, "new": new, "effective": iso(day), "kind": "split", "source": "x"}]
    waits = DAYS[I[LISTED] - 9]
    assert Reason.MISSING_TERMS in gate(load(tmp_path / "a", [swap()], isin_links=link("INEOLD", "INENEWCO", waits)))
    known = swap(basis_confirmed="letter", terms_dated=iso(DAYS[I[LEGAL] - 5]))
    assert Reason.MISSING_TERMS not in gate(load(tmp_path / "b", [known], isin_links=link("INEOLD", "INENEWCO", waits)))
    before = DAYS[I[PREF] - 3]
    got = second_rows(tmp_path / "c", isin_links=link("INEPOLD", "INEPREF", before))
    assert got.part_events == {("INEPREF", "P1"): {before}} and gate(got) == {Reason.MISSING_TERMS}


def test_the_issuer_of_a_part_by_symbol_or_by_isin(tmp_path):
    root, universe = archive(tmp_path)
    for d in (d for d in DAYS if d >= PREF):
        rewrite(root / "bhavcopy" / name(d), d, "PREFCO,", "NEWCO,")
    rehash(root)
    assert loader.load(root, universe, WINDOW).part_issuers == {("INEPREF", "P1"): {"INENEWCO"}}
    part = {**PARTS[1], "isin": "INE123A04018", "payments": []}
    got = load(tmp_path / "b", [swap(parts=[part])], isins={"NEWCO": "INE123A01014"})
    assert got.part_issuers == {("INE123A04018", "P1"): {"INE123A01014"}}


@pytest.mark.parametrize("field", ["isin", "series"])
def test_a_part_with_a_space_in_its_isin_or_series(tmp_path, field):
    with pytest.raises(PitAbort) as stop:
        load(tmp_path, [swap(parts=[{**PARTS[1], field: PARTS[1][field] + " "}])])
    assert {p.reason for p in stop.value.problems} == {Reason.SCHEMA}


def test_an_unsourced_typed_dividend_of_a_part_with_no_row(tmp_path):
    day = DAYS[I[PREF] - 3]
    record = {"symbol": "PREFCO", "kind": "dividend", "ex_date": iso(day), "source": " ", "amount": 0.5}
    part = {**PARTS[1], "payments": [{**PARTS[1]["payments"][0], "ex_date": iso(day), "paid": iso(day)}]}
    got = second_rows(tmp_path, records=[swap(parts=[part])], actions=[record])
    assert gate(got) == {Reason.MISSING_TERMS}


def test_isin_links_that_say_nothing_about_a_ratio_or_units(tmp_path):
    on = DAYS[I[LISTED] - 9]
    split = {"old": "INEOLD", "new": "INENEWCO", "effective": iso(on), "kind": "split", "source": "x"}
    for k, change in enumerate(({"continuing": False}, {"source": ""}, {"new": "INEN10"})):
        got = load(tmp_path / str(k), [swap()], isin_links=[{**split, **change}])
        assert got.scheme_dates == {} and Reason.MISSING_TERMS not in gate(got)
    for k, pair in enumerate((("INEPREF", "INEPNEW"), ("INEPOLD", "INEPREF"))):
        got = second_rows(tmp_path / f"p{k}", isin_links=[{**split, "old": pair[0], "new": pair[1]}])
        assert got.part_events == {("INEPREF", "P1"): {on}}


def test_the_acquirer_s_symbol_passes_to_a_renamed_company_before_a_moved_swap_session(tmp_path):
    # on the legal date ACQ is P; P becomes ACQN, and then Q takes the symbol
    left, taken = DAYS[I[LEGAL] + 3], DAYS[I[LEGAL] + 7]
    data = {**closes(), "ACQN": {d: 50.0 for d in DAYS}, "ACQ": {d: 90.0 for d in DAYS}}
    data["N05"] = {d: v for d, v in data["N05"].items() if d < STOP}
    changes = "".join(f"x,{a},{b},{d:%d-%b-%Y}\n" for a, b, d in (("ACQ", "ACQN", left), ("QCO", "ACQ", taken)))
    got = {}
    for symbol in ("ACQ", "ACQN"):
        record = {k: v for k, v in swap(acquirer=symbol).items() if not k.startswith("listing")}
        root = write_archive(tmp_path / symbol, data, isins={"ACQN": "INEP1", "ACQ": "INEQ1"}, changes=changes, terms={
            "cessations": [record, {"security": "N05", "kind": "suspension", "source": "notice", "effective": iso(STOP)}]})
        for day in DAYS:
            if day < taken:
                rewrite(root / "bhavcopy" / name(day), day, "ACQ,", "QCO,")
            if day < left:
                rewrite(root / "bhavcopy" / name(day), day, "ACQN,", "ACQ,")
        rehash(root)
        got[symbol] = loader.load(root, universe_file(tmp_path, NAMES[:55]), WINDOW)
    assert gate(got["ACQ"]) == {Reason.CONFLICTING_EVIDENCE}
    assert next(c for c in got["ACQN"].cessations["INEN05"] if c.kind == "swap").acquirer == "INEP1"
    assert gate(got["ACQN"]) == set()


# ---------------------------------------------------------------- found by the final review: one symbol, two companies

def shared(tmp_path, changes, renames=(), *args, rows=(), isins=None, **kw):
    """load() with symbolchange.csv rows [(old, new, date)] and files that use `old` for `new` before that date."""
    root, universe = archive(tmp_path, *args, isins=isins, rows=rows, **kw)
    (root / "symbolchange.csv").write_text("NAME,OLD,NEW,DATE\n" + "".join(
        f"x,{a},{b},{d:%d-%b-%Y}\n" for a, b, d in changes))
    for a, b, until in renames:
        for day in (d for d in DAYS if d < until):
            rewrite(root / "bhavcopy" / name(day), day, f"\n{b},", f"\n{a},")
    rehash(root)
    return loader.load(root, universe, WINDOW)


LATER = DAYS[-1] + timedelta(400)


def test_a_row_under_the_acquirer_s_symbol_that_a_listed_company_takes_later(tmp_path):
    # the export shows N10's dividend under NEWCO, the symbol N10 has at the retrieval date
    changes = [("NEWCO", "NEWQ", LATER), ("N10", "NEWCO", LATER + timedelta(30))]
    row = [("NEWCO", "Dividend - Rs 8 Per Share", DAYS[I[LISTED] - 6])]
    assert Reason.UNMATCHED_SYMBOL in gate(shared(tmp_path / "a", changes, rows=row, cessations=[swap()]))
    assert gate(shared(tmp_path / "b", changes[:1], rows=row, cessations=[swap()])) == set()


@pytest.mark.parametrize("where", [-6, 0, 3])
def test_a_problem_of_an_acquirer_whose_symbol_another_company_gave_up(tmp_path, where):
    given_up, row = DAYS[I[LEGAL] - 15], [("NEWCO", "Fv Chng Frm 10 To 5 As Per Orders", DAYS[I[LISTED] + where])]
    kw = dict(cessations=[swap()], series={"XN": {d: 80.0 for d in DAYS}}, isins={"XN": "INEX1"})
    changes = [("NEWCO", "XN", given_up)]
    # whose row it is comes before what it says: neither company's name is on a list (A12, 4)
    assert Reason.UNMATCHED_SYMBOL in gate(shared(tmp_path / "a", changes, [("NEWCO", "XN", given_up)], rows=row, **kw))
    assert gate(shared(tmp_path / "b", changes, [("NEWCO", "XN", given_up)], **kw)) == set()


def test_an_open_case_under_a_symbol_the_company_takes_after_the_data(tmp_path):
    case = {**CASE, "security": "GONE", "from": iso(DAYS[I[LEGAL]])}
    gone = {"GONE": {d: 50.0 for d in DAYS[:60]}}
    got = shared(tmp_path / "a", [("N10", "GONE", LATER)], series=gone, open_cases=[case])
    assert set(got.open_cases) == {"INEGONE", "INEN10"} and Reason.OPEN_CASE in gate(got)
    twice = [("N10", "MID", LATER), ("MID", "GONE", LATER + timedelta(30))]
    assert "INEN10" in shared(tmp_path / "b", twice, series=gone, open_cases=[case]).open_cases
    assert set(shared(tmp_path / "c", [], series=gone, open_cases=[case]).open_cases) == {"INEGONE"}


@pytest.mark.parametrize("stops", [(3,), (3, 6)])  # beside the one the archive has
def test_a_swap_without_one_suspension_record_under_a_symbol_with_an_earlier_holder(tmp_path, stops):
    first, second = DAYS[13], DAYS[120]
    notices = [{"security": "N05", "kind": "suspension", "source": "n", "effective": iso(DAYS[I[STOP] + k])} for k in stops]
    kw = dict(series={"BN": {d: 80.0 for d in DAYS}}, isins={"N05": "INEA1", "BN": "INEB1"})
    changes = [("N05", "BN", first), ("AOLD", "N05", second)]
    record = {k: v for k, v in swap(acquirer="N10").items() if not k.startswith("listing")}
    got = shared(tmp_path, changes, [("AOLD", "N05", second), ("N05", "BN", first)], cessations=[record, *notices], **kw)
    assert Reason.UNMATCHED_SYMBOL in gate(got)  # the records state no ISIN (A12, 4)
    (tmp_path / "b").mkdir()
    old = {"isin": "INEA1"}
    own = {"security": "N05", "kind": "suspension", "source": "notice", "effective": iso(STOP), **old}
    root, universe = archive(tmp_path / "b", [{**record, **old}, own, *({**n, **old} for n in notices)], **kw)
    path = root / "terms" / "cessations.jsonl"
    path.write_text("".join(x + "\n" for x in path.read_text().splitlines()[:-1]))
    (root / "symbolchange.csv").write_text("NAME,OLD,NEW,DATE\n" + "".join(f"x,{a},{b},{d:%d-%b-%Y}\n" for a, b, d in changes))
    for a, b, until in (("AOLD", "N05", second), ("N05", "BN", first)):
        for day in (d for d in DAYS if d < until):
            rewrite(root / "bhavcopy" / name(day), day, f"\n{b},", f"\n{a},")
    rehash(root)
    assert Reason.CONFLICTING_EVIDENCE in gate(loader.load(root, universe, WINDOW))


def test_a_typed_record_under_a_symbol_of_a_company_and_its_second_security(tmp_path):
    root, universe = archive(tmp_path)
    for d in (d for d in DAYS if d >= PREF):  # the preference shares trade as N10
        rewrite(root / "bhavcopy" / name(d), d, "PREFCO,", "N10,")
    def of(day, **kw):
        record = {"symbol": "N10", "kind": "dividend", "ex_date": iso(day), "source": "x", "amount": 3.0, **kw}
        (root / "terms" / "actions.jsonl").write_text(json.dumps(record) + "\n")
        rehash(root)
        return loader.load(root, universe, WINDOW)
    assert Reason.UNMATCHED_SYMBOL in gate(of(DAYS[I[PREF] + 1]))
    path = root / "actions" / "nse.csv"
    row, day = "Dividend - Rs 3 Per Share", DAYS[I[PREF] + 1]
    path.write_text(path.read_text() + f'"N10","N10 Ltd.","EQ","{row}","10","{day:%d-%b-%Y}","-","-","-"\n')
    assert Reason.UNMATCHED_SYMBOL not in gate(of(day, row=row))  # it quotes the row of the ordinary shares


@pytest.mark.parametrize("split", [None, 2, 3])  # none, just before the first close, and on it
@pytest.mark.parametrize("listed", [None, 0, -3])
def test_an_acquirer_with_no_close_by_the_swap_session_and_no_later_listing_date(tmp_path, listed, split):
    # not A10 2, so no company is matched, split or not: the simulator never has to value such a claim (test_fuzz.py)
    record = swap(listing_date=iso(DAYS[I[STOP] + (listed or 0)]))
    if listed is None:
        record = {k: v for k, v in record.items() if not k.startswith("listing")}
    first = DAYS[I[STOP] + 3]
    got = load(tmp_path, [record], {"NEWCO": {d: 120.0 for d in DAYS if d >= first}},
               rows=[] if split is None else [("NEWCO", SPLIT_ROW, DAYS[I[STOP] + split])])
    assert "acquirer matches no security" in {p.detail for p in prepared(got).gate()[0]}


def test_which_companies_a_row_before_the_listing_can_mean(tmp_path):
    day = DAYS[I[LISTED] - 6]
    def of(name, changes, symbol="NEWCO", **kw):
        return gate(shared(tmp_path / name, changes, rows=[(symbol, "Dividend - Rs 8 Per Share", day)], cessations=[swap()], **kw))
    # N10 takes the acquirer's later name
    later = [("NEWCO", "NEWQ", LATER), ("NEWQ", "NEWZ", LATER + timedelta(9)), ("N10", "NEWQ", LATER + timedelta(30))]
    assert Reason.UNMATCHED_SYMBOL in of("later", later, "NEWQ")
    # XN had the symbol for a while and gave it up before the row: the export uses later symbols, so it is one of the two (A12, 4)
    past = [("XM", "NEWCO", DAYS[40]), ("NEWCO", "XN", DAYS[90])]
    renames = [("NEWCO", "XN", DAYS[90]), ("XM", "NEWCO", DAYS[40])]
    assert of("past", past, renames=renames, series={"XN": {d: 80.0 for d in DAYS}}, isins={"XN": "INEX1"}) == {Reason.UNMATCHED_SYMBOL}


def test_a_typed_record_older_than_the_second_security_is_the_company_s(tmp_path):
    root, universe = archive(tmp_path)
    for d in (d for d in DAYS if d >= PREF):
        rewrite(root / "bhavcopy" / name(d), d, "PREFCO,", "N10,")
    path = root / "terms" / "cessations.jsonl"
    text = path.read_text()
    def doubted(day, more=()):
        record = {"symbol": "N10", "kind": "dividend", "ex_date": iso(day), "source": "x", "amount": 3.0}
        (root / "terms" / "actions.jsonl").write_text(json.dumps(record) + "\n")
        path.write_text(text + "".join(json.dumps(r) + "\n" for r in more))
        rehash(root)
        return (Reason.UNMATCHED_SYMBOL, "N10") in {(p.reason, p.symbol) for p in loader.load(root, universe, WINDOW).problems}
    assert [doubted(DAYS[I[LEGAL] + k]) for k in (-1, 0)] == [False, True]
    # another record brings it in later: the earlier date counts
    other = {**swap(parts=PARTS[1:]), "security": "N20", "effective": iso(STOP), "acquirer": "N11"}
    assert doubted(LEGAL, [{k: v for k, v in other.items() if not k.startswith("listing")}])


# ---------------------------------------------------------------- found by the check of the final fixes

@pytest.mark.parametrize("where, kind, stops", [(1, "split", True), (0, "dividend", True), (None, "split", True),
                                                (None, "dividend", False)])
def test_an_unquoted_typed_record_under_a_symbol_of_a_company_nobody_holds(tmp_path, where, kind, stops):
    # the second security trades as OTHER, an ordinary company on no list, so only the part can be in doubt
    first = DAYS[I[LEGAL] - 20] if where is None else PREF
    day = DAYS[I[LEGAL] - 10] if where is None else DAYS[I[PREF] - where]
    root, universe = archive(tmp_path, [swap(parts=[{**PARTS[1], "payments": []}])], series={
        "OTHER": {d: 70.0 for d in DAYS}, "PREFCO": {d: 9.0 for d in DAYS if d >= first}}, actions=[
        {"symbol": "OTHER", "kind": kind, "ex_date": iso(day), "source": "x",
         **({"old_shares": 1, "new_shares": 2} if kind == "split" else {"amount": 3.0})}])
    for d in (d for d in DAYS if d >= first):
        rewrite(root / "bhavcopy" / name(d), d, "PREFCO,", "OTHER,")
    rehash(root)
    assert (Reason.MISSING_TERMS in gate(loader.load(root, universe, WINDOW))) == stops


def test_an_undated_problem_of_an_acquirer_whose_symbol_had_an_earlier_holder(tmp_path):
    given_up = DAYS[I[LEGAL] - 130]
    bad = {"security": "NEWCO", "kind": "reduction", "source": "s", "effective": iso(DAYS[I[LISTED] + 3]), "cash_date": iso(MARK)}
    late = swap(share_date=iso(DAYS[-3]))
    kw = dict(series={"XN": {d: 80.0 for d in DAYS}}, isins={"XN": "INEX1"})
    names = [("NEWCO", "XN", given_up)]
    assert Reason.MISSING_TERMS in gate(shared(tmp_path / "a", names, names, cessations=[late, bad], **kw))
    assert gate(shared(tmp_path / "b", names, names, cessations=[late], **kw)) == set()


@pytest.mark.parametrize("first, then", [(LATER, LATER), (LATER + timedelta(30), LATER), (LATER, LATER + timedelta(30))])
def test_a_symbol_taken_through_a_chain_of_changes(tmp_path, first, then):
    # N10 becomes M1, which becomes the symbol the document uses; the two changes can have one date, or be out of order
    chain = lambda last: [("N10", "M1", first), ("M1", last, then)]
    case = {**CASE, "security": "GONE", "from": iso(LEGAL)}
    gone = {"GONE": {d: 50.0 for d in DAYS[:60]}}
    assert Reason.OPEN_CASE in gate(shared(tmp_path / "a", chain("GONE"), series=gone, open_cases=[case]))
    row = [("NEWCO", "Dividend - Rs 8 Per Share", DAYS[I[LISTED] - 6])]
    changes = [("NEWCO", "NEWQ", LATER), *chain("NEWCO")]
    assert Reason.UNMATCHED_SYMBOL in gate(shared(tmp_path / "b", changes, rows=row, cessations=[swap()]))


def test_an_undated_problem_of_the_company_of_a_second_security(tmp_path):
    # its symbol had an earlier holder, who would be looked up for a problem without a date
    ren, bad = [("PREFCO", "XN", DAYS[20])], {"security": "PREFCO", "kind": "reduction", "source": "s", "effective": iso(PREF)}
    part = swap(parts=[{**PARTS[1], "series": "BE", "payments": []}])
    kw = dict(series={"XN": {d: 80.0 for d in DAYS}}, isins={"XN": "INEX1", "PREFCO": "INEPREF"}, codes={"PREFCO": "BE"})
    assert Reason.MISSING_TERMS in gate(shared(tmp_path / "a", ren, ren, cessations=[part, bad], **kw))
    assert gate(shared(tmp_path / "b", ren, ren, cessations=[part], **kw)) == set()


@pytest.mark.parametrize("then", [0, 30, -30])  # the second change on the same date, later, or dated before the first
def test_an_undated_problem_under_the_acquirer_s_later_symbol(tmp_path, then):
    ren, bad = [("NEWQ", "WN", DAYS[20])], {"security": "NEWQ", "kind": "reduction", "source": "s", "effective": iso(DAYS[I[LISTED] + 3])}
    changes = [*ren, ("NEWCO", "NEWM", LATER), ("NEWM", "NEWQ", LATER + timedelta(then))]
    kw = dict(series={"WN": {d: 80.0 for d in DAYS}}, isins={"WN": "INEW1"})
    assert Reason.MISSING_TERMS in gate(shared(tmp_path / "a", changes, ren, cessations=[swap(), bad], **kw))
    assert gate(shared(tmp_path / "b", changes, ren, cessations=[swap()], **kw)) == set()


@pytest.mark.parametrize("record, day, stops", [
    ({"kind": "no_effect_scheme", "row": "Dividend - Rs 8 Per Share"}, DAYS[I[PREF] - 1], False),
    ({"kind": "dividend", "amount": 3.0}, LEGAL, True), ({"kind": "dividend", "amount": 3.0}, DAYS[I[LEGAL] - 1], False),
    ({"kind": "split", "old_shares": 1, "new_shares": 2, "row": SPLIT_ROW}, DAYS[I[PREF] - 1], False)])
def test_what_a_typed_record_under_a_shared_symbol_puts_in_doubt(tmp_path, record, day, stops):
    # the last record quotes the company's own row, so it is not about the second security
    root, universe = archive(tmp_path, [swap(parts=[{**PARTS[1], "payments": []}])], series={"OTHER": {d: 70.0 for d in DAYS}},
                             rows=[("OTHER", SPLIT_ROW, day)] if record["kind"] == "split" else [],
                             actions=[{"symbol": "OTHER", "ex_date": iso(day), "source": "x", **record}])
    for d in (d for d in DAYS if d >= PREF):
        rewrite(root / "bhavcopy" / name(d), d, "PREFCO,", "OTHER,")
    rehash(root)
    assert (Reason.MISSING_TERMS in gate(loader.load(root, universe, WINDOW))) == stops


def test_a_typed_split_that_quotes_the_own_row_of_a_second_security_s_company(tmp_path):
    part = swap(parts=[{**PARTS[1], "series": "BE", "payments": []}])
    day = DAYS[I[PREF] - 1]
    split = {"symbol": "PREFCO", "kind": "split", "ex_date": iso(day), "source": "x", "old_shares": 1, "new_shares": 2, "row": SPLIT_ROW}
    got = load(tmp_path, [part], isins={"PREFCO": "INEPREF"}, codes={"PREFCO": "BE"},
               series={"PREFCO": {d: 9.0 for d in DAYS if d >= DAYS[I[LEGAL] - 20] and not LEGAL <= d < PREF}},
               rows=[("PREFCO", SPLIT_ROW, day)], actions=[split])
    assert Reason.MISSING_TERMS in gate(got)


def test_an_undated_problem_of_the_company_that_gave_up_the_acquirer_s_symbol(tmp_path):
    ren = [("NEWCO", "XN", DAYS[I[LEGAL] - 130])]
    bad = {"security": "XN", "kind": "reduction", "source": "s", "effective": iso(DAYS[I[LISTED] + 3])}
    got = shared(tmp_path, ren, ren, cessations=[swap(share_date=iso(DAYS[-3])), bad], series={"XN": {d: 80.0 for d in DAYS}}, isins={"XN": "INEX1"})
    assert gate(got) == {Reason.MISSING_TERMS}  # XN was NEWCO, so the record may be about the acquirer (Amendment 12, answer 2)


def test_an_undated_problem_of_the_acquirer_of_a_plain_swap(tmp_path):
    # no listing date and no second security: a problem belongs to the company it was found on (Amendment 12, 2 and 4)
    ren = [("NEWCO", "XN", DAYS[20])]
    record = {k: v for k, v in swap(effective=iso(STOP), share_date=iso(DAYS[-3])).items() if not k.startswith("listing")}
    bad = {"security": "NEWCO", "kind": "reduction", "source": "s", "effective": iso(DAYS[I[STOP] + 9])}
    got = shared(tmp_path, ren, ren, cessations=[record, bad], isins={"XN": "INEX1"},
                 series={"XN": {d: 80.0 for d in DAYS}, "NEWCO": {d: 120.0 for d in DAYS if d >= DAYS[30]}})
    assert Reason.MISSING_TERMS in gate(got)
