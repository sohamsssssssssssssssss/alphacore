"""Two-phase runner on a synthetic archive: phase 1 prints no performance, phase 2 refuses unless clean."""
import hashlib
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "report"))

from experiments.pit import loader, report, runner
from experiments.pit.aborts import PitAbort, Reason

from .archive_helpers import DAYS, NAMES, WINDOW, closes, universe_file, write_archive


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    root = tmp_path_factory.mktemp("arch")
    return write_archive(root / "a"), universe_file(root, NAMES[:55] + ["NEWCO"])


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """A clean clone whose HEAD is origin/main."""
    origin, clone = tmp_path / "origin", tmp_path / "clone"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True, capture_output=True)
    (clone / "f").write_text("x")
    for args in (["add", "f"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"],
                 ["push", "-q", "origin", "HEAD:main"]):
        git(clone, *args)
    return clone


@pytest.fixture
def checked(archive, repo, tmp_path):
    root, universe = archive
    record = tmp_path / "check.json"
    got = runner.check(root, universe, record, repo=repo, window=WINDOW)
    declare(repo, record)
    return root, universe, record, repo, got


def declare(repo, record):
    """Merge a run declaration for this sealed record, with the attempts log, as Amendment 9 §4 does."""
    folder = repo / "research" / "momentum" / "pit"
    folder.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256(record.read_bytes()).hexdigest() if record.exists() else "0" * 64
    (folder / "RUN_DECLARATION.md").write_text(f"- sealed_sha256: {sha}\n")
    git(repo, "add", "research")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "declare", "--allow-empty")
    git(repo, "push", "-q", "origin", "HEAD:main")


def run(checked, out, **kw):
    root, universe, record, repo, _ = checked
    return runner.run(root, universe, record, out, repo=repo, window=WINDOW, **kw)


def yahoo(tmp_path):
    rows = [{"rebalance_date": f"{2013 + (i + 4) // 12}-{(i + 4) % 12 + 1:02d}-28", "basket_net": 0.01 * (i % 3),
             "benchmark_net": 0.005, "active": 0.0} for i in range(107)]
    path = tmp_path / "yahoo.json"
    path.write_text(json.dumps({"monthly": rows}))
    return path


def test_check_passes_and_reports_no_performance(checked):
    got = checked[4]
    assert got["status"] == "pass" and got["problems"] == []
    assert got["arms"]["point_in_time"]["eligible_counts"]["2013-04-30"] == 60
    assert got["arms"]["frozen_list"]["eligible_counts"]["2013-04-30"] == 55
    assert got["frozen_list_not_traded"] == ["NEWCO"]
    assert {"reason": "UNMATCHED_SYMBOL", "symbol": "Z000"}.items() <= got["out_of_scope"][0].items()
    text = json.dumps(got).lower()
    for word in ('"ir"', "return", "equity", "ci_lower", "close\"", "price\""):
        assert word not in text, word


def test_run_writes_result_for_both_arms(checked, tmp_path):
    out = tmp_path / "out"
    result = run(checked, out, yahoo=yahoo(tmp_path), expected_yahoo_rows=None)
    assert result["arms"]["point_in_time"]["statistics"]["n"] == 5
    assert result["arms"]["frozen_list"]["statistics"]["n"] == 5
    assert result["ir_difference_frozen_minus_point_in_time"] is not None
    assert result["sensitivity"]["label"] == "hindsight-dependent"
    # by hand: 60 of the 500 listed symbols ever trade; the frozen file has 55 of them plus NEWCO, which never does
    assert result["membership_overlap"] == [
        {"rank_date": d, "point_in_time": 60, "frozen_list": 55, "both": 55}
        for d in ("2013-04-30", "2013-05-31", "2013-06-28", "2013-07-31", "2013-08-30")]
    assert len(result["arms"]["point_in_time"]["statistics"]["autocorrelation"]) == 12
    primary = result["arms"]["point_in_time"]
    assert primary["start_skips"] == [] and primary["basket"]["adv_fallbacks"] == []
    assert primary["basket"]["dropped_targets"] == []
    assert result["frozen_list_differences"]["point_in_time"]["only_in_frozen_list"] == ["NEWCO"]
    assert result["exclusions"] == [] and result["prior_close_ages"] == []
    text = (out / "RESULT.md").read_text()
    from check_report import BANNED
    assert not BANNED.search(text)
    for heading in ("## Calendar", "## Inputs used by exception", "## Universe differences", "## Stopped names"):
        assert heading in text, heading
    assert "Post hoc robustness check, not new out-of-sample evidence." in text
    assert "historical context only, not comparable" in text and not (out / "ABORT.md").exists()


@pytest.mark.parametrize("why,break_it", [
    ("no passing check record", lambda root, record, repo: record.write_text(json.dumps({"status": "fail"}))),
    ("no passing check record", lambda root, record, repo: record.unlink()),
    ("input hashes differ", lambda root, record, repo: record.write_text(
        json.dumps({**json.loads(record.read_text()), "input_hash": "0" * 64}))),
    ("code commit differs", lambda root, record, repo: record.write_text(
        json.dumps({**json.loads(record.read_text()), "code_commit": "0" * 40}))),
    ("tree is not clean", lambda root, record, repo: (repo / "stray").write_text("x")),
    ("HEAD is not origin/main", lambda root, record, repo: git(
        repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "y", "--allow-empty")),
])
def test_phase_two_refusals(checked, tmp_path, why, break_it):
    root, _, record, repo, _ = checked
    break_it(root, record, repo)
    if why in ("input hashes differ", "code commit differs"):
        declare(repo, record)  # so that the later check is the one that refuses
    with pytest.raises(runner.Refused, match=why):
        run(checked, tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("name", ["result.json", "ABORT.md"])
def test_phase_two_runs_once(checked, tmp_path, name):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / name).write_text("x")
    with pytest.raises(runner.Refused, match="already has"):
        run(checked, tmp_path / "out")


def test_abort_in_phase_two_writes_abort_md_without_figures(checked, tmp_path, monkeypatch):
    from experiments.pit import simulator
    monkeypatch.setattr(simulator, "GATE_INVESTED", (0.999, 1.0))  # the 0.5% cash target now fails the gate
    result = run(checked, tmp_path / "out")
    assert result["status"] == "abort"
    text = (tmp_path / "out" / "ABORT.md").read_text()
    assert "INVESTED_GATE" in text and "No performance statistic is reported" in text
    assert not (tmp_path / "out" / "result.json").exists() and " IR " not in text


# ---------- loader aborts ----------

def stops(reason, root, universe):
    with pytest.raises(PitAbort) as e:
        loader.load(root, universe, window=WINDOW)
    assert reason in {p.reason for p in e.value.problems}


def test_changed_missing_and_unlisted_files_abort(tmp_path):
    root = write_archive(tmp_path / "a")
    universe = universe_file(tmp_path, NAMES)
    (root / "symbolchange.csv").write_bytes(b"NAME,OLD,NEW,DATE\n\n")
    stops(Reason.CHECKSUM, root, universe)
    root = write_archive(tmp_path / "b")
    (root / "terms" / "extra.jsonl").write_text("")
    stops(Reason.CHECKSUM, root, universe)
    root = write_archive(tmp_path / "c")
    next((root / "bhavcopy").iterdir()).unlink()
    stops(Reason.MISSING_FILE, root, universe)


def test_export_row_without_terms_is_never_silently_dropped(tmp_path, repo):
    root = write_archive(tmp_path / "a", export_rows=[("N00", "Interim Dividend", date(2013, 6, 3))])
    got = runner.check(root, universe_file(tmp_path, NAMES), tmp_path / "c.json", repo=repo, window=WINDOW)
    assert got["status"] == "fail" and [p["reason"] for p in got["problems"]] == ["MISSING_TERMS"]
    terms = {"actions": [{"symbol": "N00", "kind": "dividend", "amount": 0.1, "component": "interim", "ex_date": "2013-06-03", "source": "c"}]}
    root = write_archive(tmp_path / "b", export_rows=[("N00", "Interim Dividend", date(2013, 6, 3))], terms=terms)
    got = runner.check(root, universe_file(tmp_path, NAMES), tmp_path / "d.json", repo=repo, window=WINDOW)
    assert got["status"] == "pass"


def test_revision_warning_is_listed_not_aborted(tmp_path, repo):
    def dividend(day, amount):
        return {"symbol": "N00", "kind": "dividend", "ex_date": day, "amount": amount, "source": "c",
                "component": "interim"}
    series = closes()
    terms = {"actions": [dividend("2013-06-03", 0.1), dividend("2013-07-01", 0.2)]}
    root = write_archive(tmp_path / "a", series=series, terms=terms)
    got = runner.check(root, universe_file(tmp_path, NAMES), tmp_path / "c.json", repo=repo, window=WINDOW)
    assert got["status"] == "pass"
    assert got["revision_warnings"] == [{"symbol": "N00", "kind": "dividend", "ex_dates": ["2013-06-03", "2013-07-01"]}]


def test_index_lookup_matches_the_data_layer():
    import random
    from experiments.pit import identity as idn
    days = DAYS[:60]
    for seed in range(100):
        rng = random.Random(seed)
        changes = [idn.SymbolChange(rng.choice("ABCD"), rng.choice("ABCD"), rng.choice(days)) for _ in range(3)]
        changes = [c for c in changes if c.old != c.new][:1]
        obs = sorted({(rng.choice(days), rng.choice("ABCD"), rng.choice(["I1", "I2", "I3"])) for _ in range(15)})
        chains = idn.build_chains(obs, changes, [])
        lookup = loader.SymbolIndex(obs, chains, idn.SymbolChanges(changes))
        for symbol in "ABCD":
            for on in days[::7]:
                assert lookup(symbol, on) == idn.security_for(symbol, on, obs, chains, changes), (seed, symbol, on)


def test_yahoo_row_reads_the_registered_window():
    """Real file: only the row count and dates are asserted, never a number."""
    rows = report.yahoo_rows(report.YAHOO, expected=107)
    assert (len(rows), rows[0]["rebalance_date"], rows[-1]["rebalance_date"]) == (107, "2013-05-31", "2022-03-31")


def test_missing_list_bad_manifest_and_missing_mark_abort(tmp_path):
    universe = universe_file(tmp_path, NAMES)
    root = write_archive(tmp_path / "a")
    manifest = json.loads((root / "MANIFEST.json").read_text())
    june = next(e for e in manifest["files"] if e["path"] == "lists/indices_dataJun2013.zip")
    (root / june["path"]).unlink()
    manifest["files"].remove(june)
    (root / "MANIFEST.json").write_text(json.dumps(manifest))
    stops(Reason.LIST_MISSING, root, universe)
    (root / "MANIFEST.json").write_text("not json")
    stops(Reason.SCHEMA, root, universe)
    stops(Reason.MISSING_FILE, write_archive(tmp_path / "b", days=[d for d in DAYS if d < date(2013, 10, 1)]), universe)


def test_bad_typed_records_abort(tmp_path, repo):
    universe = universe_file(tmp_path, NAMES)
    stops(Reason.SCHEMA, write_archive(tmp_path / "a", terms={"actions": [
        {"symbol": "N00", "kind": "dividend", "ex_date": "2013-06-03", "source": "c", "surprise": 1}]}), universe)
    for n, (terms, reason) in enumerate([
            ({"cessations": [{"security": "N00", "kind": "cancelled", "source": "", "effective": "2013-06-03"}]},
             "MISSING_TERMS"),
            ({"actions": [{"symbol": "GHOST", "kind": "dividend", "ex_date": "2013-06-03", "amount": 1,
                           "source": "c"}]}, "UNMATCHED_ACTION_ROW")]):
        root = write_archive(tmp_path / f"t{n}", terms=terms)
        got = runner.check(root, universe, tmp_path / f"c{n}.json", repo=repo, window=WINDOW)
        assert got["status"] == "fail" and reason in {p["reason"] for p in got["problems"]}, (reason, got["problems"])


def test_statistics_use_the_registered_bootstrap():
    from engines.backtest_metrics import stationary_bootstrap_sharpe_ci
    basket = [((i * 37) % 11 - 4) / 100 for i in range(107)]
    want = stationary_bootstrap_sharpe_ci(basket, n_bootstrap=2000, confidence=0.95, mean_block_length=3,
                                          periods_per_year=12, seed=2026, risk_free=0.0)
    got = report.statistics(basket, [0.0] * 107)
    assert (got["n"], got["ci_lower"], got["ci_upper"]) == (107, want["ci_lower"], want["ci_upper"])


@pytest.mark.parametrize("lower,label", [(-0.1, "No evidence of an edge"), (0.0, "No evidence of an edge"),
                                         (1e-18, "Candidate (post hoc robustness)")])
def test_verdict_is_decided_on_the_unrounded_lower_endpoint(lower, label):
    outcome, wording = report.verdict({"ci_lower": lower, "ci_upper": 0.9})
    assert outcome == label and wording[0] == report.POST_HOC
    assert (report.FALSIFIED in wording) == (label == "No evidence of an edge")


# ---------- every input abort fires in phase 1 ----------

def stopped(symbol, start, stop=date(2099, 1, 1)):
    series = closes()
    series[symbol] = {d: p for d, p in series[symbol].items() if not start <= d < stop}
    return series


def event(kind, effective, **kw):
    return {"security": "N05", "kind": kind, "source": "c", "effective": effective, **kw}


def phase_one(tmp_path, repo, **kw):
    tmp_path.mkdir(exist_ok=True)
    root = write_archive(tmp_path / "a", **kw)
    return runner.check(root, universe_file(tmp_path, NAMES), tmp_path / "c.json", repo=repo, window=WINDOW)


NOTE = {"security": "N05", "kind": "suspension", "source": "c", "suspended": "2013-09-16"}


@pytest.mark.parametrize("detail,kw", [
    ("trades after its consideration", dict(
        series=stopped("N05", date(2013, 5, 10), date(2013, 6, 20)), terms={"cessations": [
            {**NOTE, "suspended": "2013-05-10"},
            event("cash", "2013-05-20", cash_per_share=50, cash_date="2013-05-28")]})),
    ("two different considerations", dict(series=stopped("N05", date(2013, 9, 16)), terms={"cessations": [
        NOTE, event("cash", "2013-10-10", cash_per_share=50, cash_date="2013-11-01"),
        event("cash", "2013-10-10", cash_per_share=60, cash_date="2013-11-01")]})),
    ("insufficient", dict(series=stopped("N05", date(2013, 9, 16)), terms={"cessations": [
        NOTE, event("cash", "2013-10-10", cash_per_share=50)]})),
    ("no valid close on", dict(
        series={**stopped("N05", date(2013, 9, 16)), "N06": stopped("N06", date(2013, 10, 10), date(2013, 10, 21))["N06"]},
        terms={"cessations": [NOTE, event("swap", "2013-10-10", ratio=1, acquirer="N06", share_date="2013-11-01")]})),
])
def test_input_aborts_fire_in_phase_one(tmp_path, repo, detail, kw):
    got = phase_one(tmp_path, repo, **kw)
    assert got["status"] == "fail" and any(detail in p["detail"] for p in got["problems"]), got["problems"][:4]


def test_two_export_rows_on_one_date_need_two_typed_records(tmp_path, repo):
    day = date(2013, 6, 3)
    rows = [("N00", "Interim Dividend", day), ("N00", "Special Dividend", day)]
    one = {"symbol": "N00", "kind": "dividend", "ex_date": "2013-06-03", "amount": 0.1, "component": "interim",
           "source": "c"}
    got = phase_one(tmp_path, repo, export_rows=rows, terms={"actions": [one]})
    assert got["status"] == "fail" and "MISSING_TERMS" in {p["reason"] for p in got["problems"]}
    got = phase_one(tmp_path / "b", repo, export_rows=rows, terms={"actions": [one, {**one, "component": "special"}]})
    assert got["status"] == "pass", got["problems"]


def test_an_unexplained_gap_in_a_held_name_fails_phase_one(tmp_path, repo):
    series = closes()
    series["N00"] = {d: (p / 2 if d >= date(2013, 6, 14) else p) for d, p in series["N00"].items()}
    got = phase_one(tmp_path, repo, series=series)
    assert got["status"] == "fail" and "MISSING_ACTION_UNCHECKED" in {p["reason"] for p in got["problems"]}


def test_a_ledger_reduction_without_a_stated_ratio_is_missing_terms(tmp_path, repo):
    got = phase_one(tmp_path, repo, terms={"cessations": [event("reduction", "2013-06-03")]})
    assert got["status"] == "fail" and "MISSING_TERMS" in {p["reason"] for p in got["problems"]}


@pytest.mark.parametrize("path,payload", [
    ("bhavcopy/cm03JUN2013bhav.csv.zip", b"not a zip"),
    ("lists/indices_dataJun2013.zip", b"not a zip"),
    ("actions/nse.csv", b"\xff\xfe nonsense"),
    ("symbolchange.csv", b"\xff\xfe"),
    ("terms/notices.jsonl", b'{"nope": 1}\n'),
    ("terms/reviews.jsonl", b'{"nope": 1}\n'),
])
def test_a_malformed_file_gives_a_fail_record_not_a_traceback(tmp_path, repo, path, payload):
    import hashlib
    root = write_archive(tmp_path / "a")
    manifest = json.loads((root / "MANIFEST.json").read_text())
    (root / path).write_bytes(payload)
    next(e for e in manifest["files"] if e["path"] == path)["sha256"] = hashlib.sha256(payload).hexdigest()
    (root / "MANIFEST.json").write_text(json.dumps(manifest))
    got = runner.check(root, universe_file(tmp_path, NAMES), tmp_path / "c.json", repo=repo, window=WINDOW)
    assert got["status"] == "fail" and got["problems"]
