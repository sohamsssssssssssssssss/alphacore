"""Amendment 9 §1: CASES can show that a name was eligible, never that the momentum basket held or ranked it."""
from datetime import date

from experiments.pit import loader, runner, simulator
from experiments.pit.inputs import Config
from tests.pit.archive_helpers import DAYS, NAMES, WINDOW, closes, universe_file, write_archive
from tests.pit.test_runner import NOTE, event, repo  # noqa: F401  (repo is a fixture)

GONE = date(2013, 6, 14)


def inputs(tmp_path, order):
    """Sixty names whose drifts rank in `order`; N00 goes dark with no source, N05 swaps into a dark N06."""
    drift = closes()
    series = {n: drift[order(i)] for i, n in enumerate(NAMES)}
    series["N00"] = {d: p for d, p in series["N00"].items() if d < GONE}
    series["N05"] = {d: p for d, p in series["N05"].items() if d < GONE}
    series["N06"] = {d: p for d, p in series["N06"].items() if not GONE <= d < date(2013, 7, 15)}
    terms = {"cessations": [{**NOTE, "suspended": GONE.isoformat()},
                            event("swap", "2013-06-20", ratio=1, acquirer="N06", share_date="2013-08-01")]}
    tmp_path.mkdir()
    return write_archive(tmp_path / "a", series=series, terms=terms), universe_file(tmp_path, NAMES[:55])


def names_held(root, universe):
    prepared = runner.Prepared(loader.load(root, universe, WINDOW), Config())
    eligible, basket = {}, {}
    for arm, data in prepared.data.items():
        for rank, _ in simulator.schedule(data):
            everyone, ordered = data.eligible(rank)
            eligible[arm, rank], basket[arm, rank] = everyone, frozenset(ordered[:len(ordered) // 5])
    return eligible, basket


def test_cases_do_not_depend_on_the_signal(tmp_path, repo):
    got = {}
    for label, order in (("up", lambda i: NAMES[i]), ("down", lambda i: NAMES[len(NAMES) - 1 - i])):
        root, universe = inputs(tmp_path / label, order)
        runner.check(root, universe, tmp_path / f"{label}.json", repo=repo, window=WINDOW)
        got[label] = names_held(root, universe), (tmp_path / f"{label}.CASES.md").read_text()
    (eligible, basket), listed = got["up"]
    (other_eligible, other_basket), other_listed = got["down"]
    assert eligible == other_eligible and all(eligible.values())
    assert all(basket[k] != other_basket[k] for k in basket)
    assert listed == other_listed and "| N00 |" in listed and "| N05 |" in listed, listed
    assert "Nothing more is said" not in listed and "Amendment 9 §1" in listed, listed
