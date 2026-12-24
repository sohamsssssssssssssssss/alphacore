"""Amendment 9: the blind CASES file and console, the attempts log, and the declaration phase 2 needs."""
import hashlib
import re
from dataclasses import replace
from datetime import date
from functools import partial

import pytest

from experiments.pit import cases, loader, runner, simulator
from experiments.pit.aborts import PitAbort, Problem, Reason
from experiments.pit.inputs import Cessation
from tests.pit.archive_helpers import NAMES, WINDOW, closes, universe_file, write_archive
from tests.pit.market_helpers import S
from tests.pit.test_claim_factors import swap_into
from tests.pit.test_closed_days import reduction_on
from tests.pit.test_holding_rules import E0, E1, E2, FREE, absent, build, cash, note, swap
from tests.pit.test_runner import checked, archive, declare, git, repo, run  # noqa: F401 (fixtures)

# nothing a reader of CASES or of the console may be told
LEAKS = re.compile(r"held|hold|basket|benchmark|\barms?\b|point.in.time|frozen|eligib|overlap|portfolio|claim|"
                   r"count(?!ry)|execution|SENTINEL", re.I)
SENTINEL = "SENTINEL: held by the basket: claim from AAA"

# one synthetic market per way the walk can stop
WALKS = {
    "carry": lambda: build(absent(E0 + 5)),
    "trades-after": lambda: build(absent(E0 + 5, E1 + 5), cessations=[note(E0 + 5), cash(E0 + 9, E2)]),
    "missing-terms": lambda: build(absent(E0 + 5), cessations=[note(E0 + 5), Cessation("AAA", "cash", "c",
                                                                                       effective=S[E0 + 9])]),
    "no-acquirer-close": lambda: build(absent(E0 + 5), cessations=[note(E0 + 5), swap(E0 + 9, E1)],
                                       others={"ACQ": absent(E0 + 8, E0 + 30)}),
    "two-considerations": lambda: build(absent(E0 + 5), cessations=[note(E0 + 5), cash(E0 + 9, E2), cash(E0 + 9, E2, 2)]),
    "bought-on-date": lambda: build(absent(E0 + 1), cessations=[note(E0 + 1), reduction_on(S[E0])]),
    "claim-factor": lambda: swap_into(E1 - 10, dark=(E1 - 8, 10_000), share=len(S) - 1),
}


def walk_rows(m):
    walk = simulator.walk(simulator.Data(m), FREE)
    return walk.problems, cases.rows(m, lambda s, day: s, [], walk.problems)


def test_every_reason_has_one_neutral_sentence_and_document():
    assert set(cases.TABLE) == set(Reason)
    for sentence, document in cases.TABLE.values():
        assert not LEAKS.search(f"{sentence} {document}"), (sentence, document)


@pytest.mark.parametrize("name", WALKS)
def test_cases_of_a_synthetic_run_say_nothing_about_who_held(name):
    m = WALKS[name]()
    problems, rows = walk_rows(m)
    assert problems and rows
    text = cases.render(rows)
    assert not LEAKS.search(text), text
    days = {r[1] for r in rows}
    executions = {day.isoformat() for _, day in simulator.schedule(simulator.Data(m))}
    if name in ("carry", "trades-after", "missing-terms", "two-considerations"):
        assert not days & executions  # the date is the data's, not the execution that met the case


@pytest.mark.parametrize("reason", list(Reason))
def test_the_detail_of_no_problem_reaches_the_file(reason):
    m = build()
    problem = Problem(reason, SENTINEL, "AAA", S[E1])
    for data, walk in (([problem], []), ([], [problem]), ([Problem(reason, SENTINEL)], [])):
        text = cases.render(cases.rows(m, lambda s, day: s, data, walk))
        assert not LEAKS.search(text), text


def test_the_same_case_met_twice_is_one_row_and_rows_are_in_symbol_order():
    m = build(absent(E0 + 5))
    met = [Problem(Reason.CARRY_UNDOCUMENTED, "a", "BBB", S[E1]), Problem(Reason.CARRY_UNDOCUMENTED, "b", "AAA", S[E2]),
           Problem(Reason.CARRY_UNDOCUMENTED, "c", "AAA", S[E1])]
    got = cases.rows(m, lambda s, day: s, [], met)
    assert [(r[0], r[1]) for r in got] == [("AAA", S[E0 + 5].isoformat()), ("BBB", "-")]


# ---------- the runner ----------

def gap(tmp_path):
    """N00 halves with no action: a case the run stops on."""
    series = closes()
    series["N00"] = {d: (p / 2 if d >= date(2013, 6, 14) else p) for d, p in series["N00"].items()}
    return write_archive(tmp_path / "a", series=series), universe_file(tmp_path, NAMES[:55])


def test_two_runs_that_differ_only_in_which_arm_has_the_name_write_the_same_cases(tmp_path, repo, monkeypatch):
    series = closes()
    for name in ("N00", "N58"):  # N58 is listed point in time only, N00 in both
        series[name] = {d: p for d, p in series[name].items() if d < date(2013, 6, 14)}
    root, universe = write_archive(tmp_path / "a", series=series), universe_file(tmp_path, NAMES[:55])
    runner.check(root, universe, tmp_path / "one.json", repo=repo, window=WINDOW)
    load = loader.load

    def swapped(*args):
        d = load(*args)
        other = lambda arms: {"point_in_time": arms["frozen_list"], "frozen_list": arms["point_in_time"]}
        return replace(d, members=other(d.members), listed=other(d.listed), unmatched=other(d.unmatched))

    monkeypatch.setattr(loader, "load", swapped)
    runner.check(root, universe, tmp_path / "two.json", repo=repo, window=WINDOW)
    one, two = ((tmp_path / f"{n}.CASES.md").read_text() for n in ("one", "two"))
    assert one == two and "N58" in one and "N00" in one
    assert not LEAKS.search(one), one


def console(monkeypatch, capsys, root, universe, repo, record):
    monkeypatch.setattr(runner, "UNIVERSE", universe)
    monkeypatch.setattr(runner, "check", partial(runner.check, repo=repo, window=WINDOW))
    code = runner.main(["check", str(root), "--record", str(record)])
    got = capsys.readouterr()
    assert got.err == ""
    return code, got.out


def test_the_console_prints_the_verdict_the_count_the_paths_and_the_hash(tmp_path, repo, monkeypatch, capsys):
    root, universe = gap(tmp_path)
    record, listed = tmp_path / "c.json", tmp_path / "c.CASES.md"
    code, out = console(monkeypatch, capsys, root, universe, repo, record)
    n = sum(line.startswith("| ") for line in listed.read_text().splitlines()) - 1
    sha = hashlib.sha256(record.read_bytes()).hexdigest()
    assert n > 0 and code == 1
    assert out.splitlines() == ["check fail", f"cases: {n}", f"CASES: {listed}", f"sealed record: {record}",
                                f"sealed sha256: {sha}"]


@pytest.mark.parametrize("error", [ValueError(SENTINEL), KeyError(SENTINEL), KeyboardInterrupt(SENTINEL),
                                   PitAbort([Problem(Reason.SCHEMA, SENTINEL)])])
def test_an_uncaught_error_in_phase_one_prints_no_detail_and_is_logged(tmp_path, repo, monkeypatch, capsys, error):
    def boom(*a):
        raise error

    monkeypatch.setattr(runner, "build_record", boom)
    root, universe = gap(tmp_path)
    code, out = console(monkeypatch, capsys, root, universe, repo, tmp_path / "c.json")
    assert code == 1 and out.startswith("check fail\ncases: 1\n") and not LEAKS.search(out.split("CASES:")[0])
    assert "SENTINEL" not in out + (tmp_path / "c.CASES.md").read_text()
    assert "SENTINEL" in (tmp_path / "c.json").read_text()  # the sealed record keeps it
    assert attempts(repo)[-1][-1] == "1"


def attempts(repo):
    text = (repo / "research" / "momentum" / "pit" / "ATTEMPTS.md").read_text()
    return [[c.strip() for c in line.strip("|").split("|")] for line in text.splitlines() if re.match(r"\| \d", line)]


def test_every_attempt_is_appended_and_none_is_overwritten(tmp_path, repo):
    root, universe = gap(tmp_path)
    first = runner.check(root, universe, tmp_path / "1.json", repo=repo, window=WINDOW)
    before = (repo / "research" / "momentum" / "pit" / "ATTEMPTS.md").read_text()
    runner.check(root, universe, tmp_path / "2.json", repo=repo, window=WINDOW)
    assert (repo / "research" / "momentum" / "pit" / "ATTEMPTS.md").read_text().startswith(before)
    one, two = attempts(repo)
    assert [one[0], two[0]] == ["1", "2"]
    assert one[2] == first["code_commit"] and one[3] == first["input_hash"] and one[4] == first["sealed_sha256"]
    with pytest.raises(runner.Refused, match="exists"):
        runner.check(root, universe, tmp_path / "1.json", repo=repo, window=WINDOW)
    assert len(attempts(repo)) == 2


# ---------- phase 2 needs the merged declaration ----------

def refused(checked, tmp_path, why):
    with pytest.raises(runner.Refused, match=why):
        run(checked, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def undeclare(repo):
    git(repo, "rm", "-q", "research/momentum/pit/RUN_DECLARATION.md")
    commit(repo)


def commit(repo, *paths):
    for p in paths:
        git(repo, "add", p)
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "y")
    git(repo, "push", "-q", "origin", "HEAD:main")


def test_phase_two_refuses_without_a_declaration(checked, tmp_path):
    undeclare(checked[3])
    refused(checked, tmp_path, "no run declaration")


def test_the_committed_template_is_refused(checked, tmp_path):
    repo = checked[3]
    template = runner.REPO / "research" / "momentum" / "pit" / "RUN_DECLARATION.md"
    (repo / "research" / "momentum" / "pit" / "RUN_DECLARATION.md").write_text(template.read_text())
    commit(repo, "research")
    refused(checked, tmp_path, "one filled-in sealed_sha256")


def test_phase_two_refuses_a_sealed_record_that_is_not_the_declared_one(checked, tmp_path):
    record = checked[2]
    record.write_text(record.read_text() + "\n")
    refused(checked, tmp_path, "differs from the declared")


@pytest.mark.parametrize("path", ["f", "backend/x.py", "research/MOMENTUM_12_1_PIT_AMENDMENT_9.md"])
def test_phase_two_refuses_if_anything_else_changed_since_the_check(checked, tmp_path, path):
    repo = checked[3]
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text("changed")
    commit(repo, path)
    refused(checked, tmp_path, "changed since the check")


def test_forward_records_and_decisions_may_move_on(checked, tmp_path, monkeypatch):
    repo = checked[3]
    for path in ("research/momentum/forward/day.json", "research/momentum/pit/DECISIONS.md"):
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text("x")
        commit(repo, path)
    monkeypatch.setattr(runner.report, "assemble", lambda *a: {"status": "complete"})
    monkeypatch.setattr(runner.report, "render", lambda r: "x")
    monkeypatch.setattr(runner.report, "yahoo_rows", lambda *a: [])
    assert run(checked, tmp_path / "out") == {"status": "complete"}


def test_a_partial_result_file_stops_a_second_run(checked, tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "RESULT.md").write_text("")
    with pytest.raises(runner.Refused, match="already has"):
        run(checked, tmp_path / "out")


@pytest.mark.parametrize("error", [PitAbort([Problem(Reason.SCHEMA, SENTINEL)]), ValueError(SENTINEL)])
def test_phase_two_refuses_without_printing_detail(checked, tmp_path, monkeypatch, error):
    def boom(*a):
        raise error

    monkeypatch.setattr(loader, "load", boom)
    with pytest.raises(runner.Refused) as e:
        run(checked, tmp_path / "out")
    assert "SENTINEL" not in str(e.value)
