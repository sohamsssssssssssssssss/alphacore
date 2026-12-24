"""A9 §6: one phase 2 run per declared record, whatever the output directory or worktree."""
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

from experiments.pit import loader, runner

from .test_runner import archive, checked, declare, git, repo, run, yahoo  # noqa: F401 (fixtures)


def reservation(checked):
    record, repo = checked[2], checked[3]
    return repo / ".git" / f"registry17-{hashlib.sha256(record.read_bytes()).hexdigest()}.reserved"


def assert_refused(checked, out, **kw):
    with pytest.raises(runner.Refused) as e:
        run(checked, out, **kw)
    for word in (str(reservation(checked).resolve()), str(out / "RESERVED"), "logged and merged", "no result file"):
        assert word in str(e.value), word


def complete(checked, tmp_path, out):
    assert "arms" in run(checked, out, yahoo=yahoo(tmp_path), expected_yahoo_rows=None)


def test_a_second_output_directory_is_refused(checked, tmp_path):
    complete(checked, tmp_path, tmp_path / "a")
    assert reservation(checked).exists() and (tmp_path / "a" / "RESERVED").exists()
    assert str((tmp_path / "a").resolve()) in reservation(checked).read_text()
    assert_refused(checked, tmp_path / "b")
    assert not (tmp_path / "b").exists()


def test_a_second_worktree_is_refused(checked, tmp_path):
    root, universe, record, repo, got = checked
    second = tmp_path / "second"
    git(repo, "worktree", "add", "-q", "--detach", str(second))
    complete(checked, tmp_path, tmp_path / "a")
    with pytest.raises(runner.Refused, match="registry17-"):
        run((root, universe, record, second, got), tmp_path / "b")
    assert not (tmp_path / "b").exists()


def test_a_reservation_made_during_the_load_leaves_nothing_in_the_output(checked, tmp_path, monkeypatch):
    load = loader.load

    def late(*a):
        reservation(checked).write_text("x")
        return load(*a)

    monkeypatch.setattr(loader, "load", late)
    assert_refused(checked, tmp_path / "b")
    assert list((tmp_path / "b").iterdir()) == []


# each child waits inside the load until both are past the preconditions
CHILD = """
import sys, time
from pathlib import Path
from experiments.pit import loader, runner
from tests.pit.archive_helpers import WINDOW

root, universe, record, repo, yahoo, out, mine, other = map(Path, sys.argv[1:])
load = loader.load

def both(*a):
    mine.touch()
    end = time.time() + 60
    while not other.exists():
        assert time.time() < end, "the other process never arrived"
        time.sleep(0.01)
    return load(*a)

loader.load = both
try:
    runner.run(root, universe, record, out, repo=repo, window=WINDOW, yahoo=yahoo, expected_yahoo_rows=None)
except runner.Refused as exc:
    print(exc)
    sys.exit(2)
"""


def test_two_processes_at_once_give_one_run(checked, tmp_path):
    root, universe, record, repo, _ = checked
    rows, outs = yahoo(tmp_path), [tmp_path / "a", tmp_path / "b"]
    ready = [tmp_path / "ready-a", tmp_path / "ready-b"]
    children = [subprocess.Popen(
        [sys.executable, "-c", CHILD, *map(str, (root, universe, record, repo, rows, outs[i], ready[i],
                                                 ready[1 - i]))],
        cwd=Path(__file__).resolve().parents[2], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for i in (0, 1)]
    ended = [(c.communicate(timeout=120), c.returncode) for c in children]
    assert sorted(code for _, code in ended) == [0, 2], ended
    winner = [code for _, code in ended].index(0)
    assert (outs[winner] / "result.json").exists()
    assert list(outs[1 - winner].iterdir()) == []
    assert "registry17-" in ended[1 - winner][0][0]


def test_an_edited_sealed_record_is_not_a_second_run(checked, tmp_path):
    root, universe, record, repo, _ = checked
    complete(checked, tmp_path, tmp_path / "a")
    record.write_bytes(record.read_bytes() + b"\n")
    (repo / "research" / "momentum" / "pit" / "RUN_DECLARATION.md").write_text(
        f"- sealed_sha256: {hashlib.sha256(record.read_bytes()).hexdigest()}\n")
    git(repo, "add", "research")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "declare again")
    git(repo, "push", "-q", "origin", "HEAD:main")
    with pytest.raises(runner.Refused, match="not one that phase 1 logged"):
        run(checked, tmp_path / "b")
    assert not (tmp_path / "b").exists()
