"""
Two-phase runner for registry #17.

  python -m experiments.pit.runner check ARCHIVE --record PATH    loads, runs every input abort, completes the
                                                                  case ledger; prints no price performance
  python -m experiments.pit.runner run ARCHIVE --record PATH      only after a passing check of the same inputs
                                                                  and code, at origin/main with a clean tree
"""
from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import asdict
from datetime import date
from pathlib import Path

from . import actions as ac
from . import loader, reader, report, simulator
from .aborts import PitAbort, Problem, Reason, Scope, render_abort_md
from .identity import untagged
from .inputs import Config, Market
from .loader import Window
from .views import passes_raw_checks

REPO = Path(__file__).resolve().parents[3]
UNIVERSE = REPO / "data_snapshots" / "nse500-2026-11" / "universe.txt"
OUT = REPO / "research" / "momentum" / "pit"
ARMS = ("point_in_time", "frozen_list")
ARM_GATES = (Reason.TOO_FEW_ELIGIBLE, Reason.NEVER_STARTS, Reason.INVESTED_GATE)
RESERVATION = "RESERVED"  # written before any performance is computed, and never removed by the code
PRICE_DETAIL = (Reason.PREVCLOSE_MISMATCH, Reason.UNMATCHED_FACTOR, Reason.DIRECTION, Reason.DIVIDEND_GE_PRICE)


class Refused(RuntimeError):
    pass


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _create(path, text):
    with path.open("x") as f:  # exclusive: an existing file is never overwritten
        f.write(text)


def _reserved(out):
    return Refused(f"{out / RESERVATION} exists: a phase 2 run was started here. If it left no result it may have "
                   "crashed after computing performance; do not remove the file without the owner's decision")


class Prepared:
    """Loaded inputs with events, markets, walks and the scope gate applied. No money, no return."""

    def __init__(self, loaded, config):
        self.loaded = loaded
        self.problems = list(loaded.problems)
        self.demergers, self.events, self.data, self.walks, self.arm_aborts, self.flagged = [], {}, {}, {}, {}, []
        self.walk_problems = []  # about held names by construction, so never filtered by scope
        self.priors, self.idle, self.bases, self.twice, self.matches = [], [], [], [], []
        base = Market(loaded.sessions, loaded.rows, loaded.actions, {}, loaded.terminal, loaded.cessations,
                      loaded.weekend, loaded.reviews, loaded.confirmed)
        for security in sorted(loaded.rows):
            got = simulator.security_events(base, security)
            self.events[security] = got.events
            self.problems += [self._named(p) for p in got.problems]
            self.demergers += got.demergers
            self.idle += got.idle
            self.bases += got.bases
            self.twice += got.twice
            self.matches += got.prevclose_matches
        held = {}
        for arm in ARMS:
            market = Market(loaded.sessions, loaded.rows, loaded.actions, loaded.members[arm], loaded.terminal,
                            loaded.cessations, loaded.weekend, loaded.reviews, loaded.confirmed,
                            loaded.scheme_dates)
            self.data[arm] = simulator.Data(market, self.events)
            try:
                self.walks[arm] = simulator.walk(self.data[arm], config)
            except PitAbort as exc:
                self.arm_aborts[arm] = exc.problems
                continue
            self.walk_problems += [self._named(p) for p in self.walks[arm].problems]
            for security, spans in self.walks[arm].held.items():
                held.setdefault(security, []).extend(spans)
        for security, spans in sorted(held.items()):  # A2 §3: the 40% review applies to held names only
            got = simulator.security_events(
                base, security, held=lambda day, spans=spans: any(a < day <= b for a, b in spans))
            assert got.events == self.events[security], security
            self.problems += [self._named(p) for p in got.problems]
            self.priors += got.priors
            self.flagged += [(loaded.symbol(security, d), d.isoformat()) for d in got.flagged]
        self.scope = self._scope(held)
        primary = self.arm_aborts.get("point_in_time")
        if primary:
            self.problems += primary
        self.problems = list(dict.fromkeys(self.problems))

    def _named(self, problem):
        """Problems raised against a security id are re-labelled with its symbol on that date."""
        if problem.symbol not in self.loaded.symbols:
            return problem
        return Problem(problem.reason, problem.detail, self.loaded.symbol(problem.symbol, problem.on), problem.on)

    def _scope(self, held):
        d, scope = self.loaded, Scope(self.loaded.changes, self.loaded.sessions)
        index = {day: i for i, day in enumerate(d.sessions)}
        for arm in ARMS:
            for rank, names in d.listed[arm].items():
                i = index[rank]
                for key, security in names.items():
                    rows = d.raw.get(key)
                    if rows and passes_raw_checks(rows, d.sessions, rank):
                        scope.add({key, d.symbol(security, rank)}, d.sessions[max(0, i - 252)],
                                  d.sessions[min(i + 1, len(d.sessions) - 1)])
        for arm in ARMS:  # a listed name nothing was matched to is in scope on the raw checks alone
            for rank, keys in d.unmatched[arm].items():
                i = index[rank]
                for key in keys:
                    rows = d.raw.get(key)
                    if rows and passes_raw_checks(rows, d.sessions, rank):
                        scope.add({untagged(key)}, d.sessions[max(0, i - 252)],
                                  d.sessions[min(i + 1, len(d.sessions) - 1)])
        for security, spans in held.items():
            for start, end in spans:
                last = end if end != d.terminal else d.sessions[-1]
                scope.add({d.symbol(security, start)}, d.sessions[max(0, index[start] - 252)], last)
        for walk in self.walks.values():  # an acquirer may be on no list and not yet, or never, held
            for security, start, end in walk.claims:
                scope.add({d.symbol(security, start)}, start, end)
        return scope

    def gate(self):
        """(aborting, listed)."""
        stop, listed = [], []
        from .aborts import gate
        try:
            listed = gate(self.problems, self.scope)
        except PitAbort as exc:
            stop, listed = exc.problems, exc.listed
        return list(dict.fromkeys(stop + self.walk_problems)), listed


def _row(p):
    detail = "see the input files (price omitted)" if p.reason in PRICE_DETAIL else p.detail
    return {"reason": p.reason.value, "symbol": p.symbol, "date": p.on and p.on.isoformat(), "detail": detail}


def build_record(prepared, config):
    """Everything phase 1 reports. No price, return or IR."""
    d, stop_listed = prepared.loaded, prepared.gate()
    stop, listed = stop_listed
    arms = {}
    for arm in ARMS:
        data = prepared.data[arm]
        counts = {rank.isoformat(): len(data.eligible(rank)[0]) for rank, _ in simulator.schedule(data)}
        walk = prepared.walks.get(arm)
        arms[arm] = {"eligible_counts": counts,
                     "failed_rules": {r.isoformat(): data.failed_rules(r) for r, _ in simulator.schedule(data)},
                     "abort": [_row(p) for p in prepared.arm_aborts.get(arm, [])],
                     "cases": [{**c, "symbol": d.symbol(c["security"])} for c in walk.cases] if walk else []}
    overlap = []
    for rank in sorted(d.members["point_in_time"]):
        a, b = d.members["point_in_time"][rank], d.members["frozen_list"][rank]
        overlap.append({"rank_date": rank.isoformat(), "point_in_time": len(a), "frozen_list": len(b),
                        "both": len(a & b)})
    held = {arm: set(w.held) for arm, w in prepared.walks.items()}
    eligible = {arm: set().union(*(prepared.data[arm].eligible(r)[0] for r, _ in simulator.schedule(prepared.data[arm])))
                for arm in ARMS}
    demergers = [{"symbol": d.symbol(x["symbol"], x["ex_date"]), "ex_date": x["ex_date"].isoformat(),
                  "open_date": x["open_date"].isoformat(), "delay_sessions": x["delay_sessions"],
                  "spos_circular": x["spos_circular"], "covered": [(k, c.isoformat()) for k, c in x["covered"]],
                  "held_in": [arm for arm, names in held.items() if x["symbol"] in names],
                  "eligible_in": [arm for arm, names in eligible.items() if x["symbol"] in names]}
                 for x in prepared.demergers]
    uncredited = {(x["security"], x["swapped_from"], x["date"]) for w in prepared.walks.values() for x in w.uncredited}
    return {
        "status": "fail" if stop else "pass",
        "input_hash": d.input_hash,
        "reading_table_sha256": reader.TABLE_SHA256,
        "term_overrides": d.text_overrides,
        "scheme_rows_to_cessation": d.scheme_rows_to_cessation,
        "face_values": d.face_values,
        "ignored_no_amount": d.ignored_no_amount,
        "same_day_bases": [{**x, "symbol": d.symbol(x["symbol"], x["ex_date"]), "ex_date": x["ex_date"].isoformat()}
                           for x in prepared.bases],
        "dividends_listed_twice": [
            {**x, "symbol": d.symbol(x["symbol"], x["ex_date"]), "ex_date": x["ex_date"].isoformat()}
            for x in prepared.twice],
        "repeated_export_rows": [
            {"symbol": d.symbol(s, a), "kind": kind, "ex_dates": [a.isoformat(), b.isoformat()]}
            for s, records in sorted(d.actions.items()) for kind, a, b in ac.export_repeats(records)],
        "problems": [_row(p) for p in stop],
        "out_of_scope": [_row(p) for p in listed],
        "arms": arms,
        "membership_overlap": overlap,
        "demergers": demergers,
        "sessions": len(d.sessions),
        "dropped_dates": d.dropped_dates,
        "prevclose_matches": [{**x, "symbol": d.symbol(x["symbol"], x["day"]), "day": x["day"].isoformat()}
                              for x in prepared.matches],
        "flagged_gaps": prepared.flagged,
        "unmatched_action_rows": {"count": len(d.logged_rows),
                                  "rows": [{**r, "ex_date": r["ex_date"].isoformat()} for r in d.logged_rows]},
        "list_changes": [{"month": log["month"], "unexplained_count": log["unexplained_count"],
                          "unexplained": log["unexplained"], "disagreements": log["disagreements"],
                          "notices": [{"source": s, "notice_date": n.isoformat(), "effective": e.isoformat()}
                                      for s, n, e in log["notices"]]}
                         for log in d.change_logs],
        "frozen_list_not_traded": d.frozen_not_traded,
        "exclusions": d.exclusions,
        "frozen_list_differences": d.frozen_differences,
        "revision_warnings": [{"symbol": d.symbol(s), "kind": k, "ex_dates": [a.isoformat(), b.isoformat()]}
                              for s, k, a, b in loader.revision_warnings(simulator.action_records(d))],
        "dropped_no_effect": [{"symbol": d.symbol(x["symbol"], x["ex_date"]),
                               "ex_date": x["ex_date"] and x["ex_date"].isoformat()} for x in prepared.idle],
        "uncredited_acquirer_events": [
            {"security": d.symbol(a, date.fromisoformat(on)), "swapped_from": d.symbol(s), "date": on}
            for a, s, on in sorted(uncredited)],
    }


def _json(value):
    """The value as a record file holds it, so that a record read back compares equal to a new one."""
    return json.loads(json.dumps(value, default=str))


def _bound(config, window):
    return _json({"config": asdict(config), "window": asdict(window)})


def check(archive, universe, record_path, repo=REPO, window=Window(), config=Config()):
    try:
        record = build_record(Prepared(loader.load(archive, universe, window), config), config)
    except PitAbort as exc:
        record = {"status": "fail", "input_hash": None, "problems": [_row(p) for p in exc.problems]}
    record.update(_bound(config, window), code_commit=_git(repo, "rev-parse", "HEAD"))
    record_path.write_text(json.dumps(record, indent=2, default=str) + "\n")
    return json.loads(record_path.read_text())


def _preconditions(record_path, out, repo):
    if (out / "result.json").exists() or (out / "ABORT.md").exists():
        raise Refused(f"{out} already has a result or an abort; a further step needs a new amendment")
    if (out / RESERVATION).exists():  # before the git checks: inside the repository it also dirties the tree
        raise _reserved(out)
    try:
        record = json.loads(record_path.read_text())
    except (OSError, ValueError):
        record = {}
    if record.get("status") != "pass":
        raise Refused("no passing check record")
    _git(repo, "fetch", "-q", "origin")
    head = _git(repo, "rev-parse", "HEAD")
    if head != _git(repo, "rev-parse", "origin/main"):
        raise Refused("HEAD is not origin/main")
    if _git(repo, "status", "--porcelain"):
        raise Refused("tree is not clean")
    if record["code_commit"] != head:
        raise Refused("code commit differs from the one that was checked")
    return record, head


def run(archive, universe, record_path, out=OUT, repo=REPO, window=Window(), config=Config(),
        yahoo=report.YAHOO, expected_yahoo_rows=107):
    record, head = _preconditions(record_path, out, repo)
    if any(record.get(k) != v for k, v in _bound(config, window).items()):
        raise Refused("config or window differs from the one that was checked")
    try:
        prepared = Prepared(loader.load(archive, universe, window), config)
    except PitAbort as exc:
        raise Refused(f"inputs no longer load: {exc}") from exc
    if prepared.loaded.input_hash != record["input_hash"]:
        raise Refused("input hashes differ from the ones that were checked")
    stop, listed = prepared.gate()
    if stop:
        raise Refused("phase 1 does not pass on these inputs")
    rebuilt = _json({**build_record(prepared, config), **_bound(config, window), "code_commit": head})
    text = lambda r, k: json.dumps(r.get(k), sort_keys=True)  # text, so that NaN equals NaN
    differs = sorted(k for k in {*rebuilt, *record} if text(rebuilt, k) != text(record, k))
    if differs:
        raise Refused(f"the rebuilt record differs from the supplied one, in: {', '.join(differs)}")
    out.mkdir(parents=True, exist_ok=True)
    try:
        _create(out / RESERVATION, f"phase 2 started at commit {head}\n")
    except FileExistsError:
        raise _reserved(out) from None

    def abort(problems):
        _create(out / "ABORT.md", render_abort_md(problems, listed))
        return {"status": "abort"}

    try:
        arms, aborted = {}, {}
        for arm in ARMS:
            try:
                if arm in prepared.arm_aborts:
                    raise PitAbort(prepared.arm_aborts[arm])
                arms[arm] = report.run_arm(prepared.data[arm], config)
            except PitAbort as exc:
                if arm == "point_in_time":
                    return abort(exc.problems)
                aborted[arm] = [_row(p) for p in exc.problems]
        try:
            sensitivity = report.run_arm(prepared.data["point_in_time"], config, last_close_exit=True)
            sensitivity = {"statistics": sensitivity["statistics"]}
        except PitAbort as exc:
            sensitivity = {"abort": [_row(p) for p in exc.problems]}
        result = report.assemble(arms, aborted, sensitivity, report.yahoo_rows(yahoo, expected_yahoo_rows),
                                 {**record, "code_commit": head}, prepared)
    except PitAbort as exc:
        return abort(exc.problems)
    _create(out / "result.json", json.dumps(result, indent=2, default=str) + "\n")
    _create(out / "RESULT.md", report.render(result))
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("phase", choices=["check", "run"])
    p.add_argument("archive", type=Path)
    p.add_argument("--record", type=Path, required=True, help="phase 1 record; keep it outside the repository")
    args = p.parse_args(argv)
    if args.phase == "check":
        got = check(args.archive, UNIVERSE, args.record)
        print(f"check {got['status']}: {len(got['problems'])} aborting problems; record at {args.record}")
        return 0 if got["status"] == "pass" else 1
    try:
        got = run(args.archive, UNIVERSE, args.record)
    except Refused as exc:
        print(f"refused: {exc}")
        return 2
    print("aborted: see ABORT.md" if got.get("status") == "abort" else f"written to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
