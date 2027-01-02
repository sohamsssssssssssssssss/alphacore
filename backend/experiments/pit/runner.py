"""
Two-phase runner for registry #17.

  python -m experiments.pit.runner check ARCHIVE --record PATH    loads and runs every input abort; writes the
                                                                  sealed record at PATH, which nobody reads before
                                                                  the run, and the blind CASES file beside it
  python -m experiments.pit.runner run ARCHIVE --record PATH      only with a merged run declaration of the sealed
                                                                  record's sha256, at origin/main with a clean tree

Amendment 9 holds the run rules.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import subprocess
import traceback
import warnings
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path

from . import actions as ac
from . import cases
from . import loader, reader, report, simulator
from .aborts import PitAbort, Problem, Reason, Scope, raised_at, render_abort_md
from .bhavcopy import valid_observation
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
RESULTS = ("result.json", "RESULT.md", "ABORT.md")
ATTEMPTS = "research/momentum/pit/ATTEMPTS.md"
DECLARATION = "research/momentum/pit/RUN_DECLARATION.md"
# what may differ between the checked commit and the one phase 2 runs at (A9 §4)
MAY_DIFFER = (DECLARATION, ATTEMPTS, "research/momentum/pit/DECISIONS.md")
FORWARD = "research/momentum/forward/"
PRICE_DETAIL = (Reason.PREVCLOSE_MISMATCH, Reason.UNMATCHED_FACTOR, Reason.DIRECTION, Reason.DIVIDEND_GE_PRICE)


class Refused(RuntimeError):
    pass


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _create(path, text):
    with path.open("x") as f:  # exclusive: an existing file is never overwritten
        f.write(text)


def _shared(repo, sealed):
    """The reservation of this sealed record, in the git directory that all worktrees of the clone share."""
    common = repo / _git(repo, "rev-parse", "--git-common-dir")  # may be relative to repo
    return common.resolve() / f"registry17-{hashlib.sha256(sealed).hexdigest()}.reserved"


def _reserved(out, shared):
    return Refused(f"{shared} or {out / RESERVATION} exists: a phase 2 run was already started; the first file names "
                   "its output directory. The owner removes both files only after an interruption with no result file "
                   "is logged and merged in ATTEMPTS.md (A9 §6)")


class Prepared:
    """Loaded inputs with events, markets, walks and the scope gate applied. No money, no return."""

    def __init__(self, loaded, config):
        self.loaded = loaded
        self.problems = list(loaded.problems)
        self.demergers, self.events, self.data, self.walks, self.arm_aborts, self.flagged = [], {}, {}, {}, {}, []
        self.walk_problems = []  # about held names by construction, so never filtered by scope
        self.walk_raw = []  # the same, still under security ids, for the CASES file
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
                            loaded.scheme_dates, loaded.part_closes, loaded.part_events, loaded.part_dividends, loaded.part_company,
                            loaded.part_issuers, loaded.open_cases, loaded.link_dates)
            self.data[arm] = simulator.Data(market, self.events)
            try:
                self.walks[arm] = simulator.walk(self.data[arm], config)
            except PitAbort as exc:
                self.arm_aborts[arm] = exc.problems
                continue
            self.walk_raw += self.walks[arm].problems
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
        found = self._open_cases()  # like the walk's: decided by the list, never filtered by scope
        self.walk_raw += found
        self.walk_problems += [self._named(p) for p in found]
        primary = self.arm_aborts.get("point_in_time")
        if primary:
            self.problems += primary
        self.problems = list(dict.fromkeys(self.problems))

    def _named(self, problem):
        """Problems raised against a security id are re-labelled with its symbol on that date."""
        if problem.symbol not in self.loaded.symbols:
            return problem
        return Problem(problem.reason, problem.detail, self.loaded.symbol(problem.symbol, problem.on), problem.on,
                       security=problem.symbol)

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
                        scope.add_id(security, d.sessions[max(0, i - 252)], d.sessions[min(i + 1, len(d.sessions) - 1)])
        for arm in ARMS:  # a listed name nothing was matched to is in scope on the raw checks alone
            for rank, keys in d.unmatched[arm].items():
                i = index[rank]
                for key in keys:
                    rows = d.raw.get(key)
                    if rows and passes_raw_checks(rows, d.sessions, rank):
                        scope.add({untagged(key)}, d.sessions[max(0, i - 252)],
                                  d.sessions[min(i + 1, len(d.sessions) - 1)])

        new = {c.acquirer for found in d.cessations.values() for c in found if c.listing_date} | {*d.part_company.values()}

        def owned(security, start, end):  # it may have taken its symbol from another company after `start`
            first = {}
            for day, symbol in sorted(d.symbols.get(security, {}).items()):
                first.setdefault(symbol, day)
            for symbol, day in first.items():
                scope.add({symbol}, start, end, day)
            todo = list(first.items()) if security in new else []
            for symbol, day in todo:  # and the symbols it takes later: a document may use those
                scope.undated.add(symbol)
                for c in d.changes:
                    step = c.new, date.min  # the next change can have any date in the file
                    if c.old == symbol and c.effective > day and step not in todo:
                        todo.append(step)

        for security, spans in held.items():
            for start, end in spans:
                last = end if end != d.terminal else d.sessions[-1]
                if security in new:
                    owned(security, start, last)
                scope.add({d.symbol(security, start)}, d.sessions[max(0, index[start] - 252)], last)
                scope.add_id(security, d.sessions[max(0, index[start] - 252)], last)
        self._links(scope, held)  # before the scope of claims: a confirmed basis settles those (A12, 12)
        for walk in self.walks.values():  # an acquirer may be on no list and not yet, or never, held
            for security, start, end in walk.claims + walk.basis:
                scope.add({d.symbol(security, start)}, start, end)
                scope.add_id(security, start, end)
                owned(security, start, end)
        for found in d.only_bz:  # the new ISIN is unexplained on every session it trades, not only on its first (A12, answer 1)
            self.problems += [p for p in found if scope(p.symbol, p.on, p.security)][:1]
        return scope

    def _links(self, scope, held):
        """Amendment 12, 5 and 12: symbols no file links, and ISIN changes no share-count event explains."""
        d, index = self.loaded, {day: i for i, day in enumerate(self.loaded.sessions)}
        for security, dates in sorted(d.link_dates.items()):
            first = min((day for day, row in d.rows.get(security, {}).items() if valid_observation(row)), default=None)
            for on in sorted(dates):
                if first and first < simulator._session(d.sessions, on) and scope(None, on, security):
                    self.problems.append(Problem(Reason.MISSING_ACTION, "the ISIN changes and no share-count event within 60 "
                                                 "days explains it", d.symbol(security, on), on, security=security))
        for security, old, new, on, rows in d.broken_names:
            for arm in ARMS:
                for rank, names in d.listed[arm].items():  # its own rows under every symbol, for this problem only
                    i = index[rank]
                    listed = {*names.values(), *map(untagged, names), *map(untagged, d.unmatched[arm].get(rank, ()))}
                    if (listed & {security, old, new} and d.sessions[max(0, i - 252)] <= on <= d.sessions[min(i + 1, len(d.sessions) - 1)]
                            and passes_raw_checks(rows, d.sessions, rank)):
                        scope.add_id(security, on, on)
            if security in held and any(c.kind in simulator.CONSIDERATION and c.effective and c.effective < on
                                        for c in d.cessations.get(security, ())):
                scope.add_id(security, on, on)  # it trades on after its record, as point 13 says
            self.problems.append(Problem(Reason.UNMATCHED_SYMBOL, f"trades on as {new}, and no symbol change of that date links "
                                         f"it to {old}", old, on, security=security))

    def _open_cases(self):
        """The open cases of names on a list that pass the raw checks as A2 runs them, by symbol (A11, 17)."""
        d, ranks = self.loaded, {}
        for arm in ARMS:
            for rank, names in d.listed[arm].items():
                for key, security in names.items():
                    if security in d.open_cases and key in d.raw and passes_raw_checks(d.raw[key], d.sessions, rank):
                        ranks[security] = max(rank, ranks.get(security, rank))
        market = Market(d.sessions, {}, {}, {}, d.terminal, open_cases=d.open_cases)
        return simulator.open_cases(market, {}, ranks)

    def gate(self):
        """(aborting, listed)."""
        stop, listed = [], []
        from .aborts import gate
        try:
            listed = gate(self.problems, self.scope)
        except PitAbort as exc:
            stop, listed = exc.problems, exc.listed
        stop = list(dict.fromkeys(stop + self.walk_problems))
        data = self.data["point_in_time"]  # the records are those of both arms; who held none of it is listed (A13, 2)
        both = [self._named(p) for p in map(data.paid_and_cancelled, sorted(self.loaded.cessations)) if p]
        return stop, listed + [p for p in both if p not in stop]

    def cases(self):
        """The blind rows of every problem that aborts, either arm's own gate included."""
        walked = set(self.walk_problems)
        data = [p for p in self.gate()[0] if p not in walked]
        data += [p for problems in self.arm_aborts.values() for p in problems]
        return cases.rows(self.loaded, self.loaded.symbol, data, self.walk_raw)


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
                                  "rows": [{**r, "ex_date": r["ex_date"] and r["ex_date"].isoformat()} for r in d.logged_rows]},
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


def cases_path(record_path):
    return record_path.with_name(record_path.stem + ".CASES.md")


def check(archive, universe, record_path, repo=REPO, window=Window(), config=Config()):
    """
    Writes the sealed record and the CASES file, neither over an existing one, and logs the attempt however it
    ends. The returned record also carries the sealed file's sha256 and the number of cases.
    """
    listed = cases_path(record_path)
    for path in (record_path, listed):
        if path.exists():
            raise Refused(f"{path} exists: every attempt is kept, so give a new --record path")
    commit = _git(repo, "rev-parse", "HEAD")
    bound = {**_bound(config, window), "code_commit": commit}
    try:
        prepared = Prepared(loader.load(archive, universe, window), config)
        record, found = build_record(prepared, config), prepared.cases()
        text = json.dumps({**record, **bound}, indent=2, default=str)
    except BaseException as exc:  # nothing about a case may reach the console, a traceback included
        record = {"status": "fail", "input_hash": None}
        if isinstance(exc, PitAbort):
            record["problems"] = [_row(p) for p in exc.problems]
            found = cases.rows(Market([], {}, {}, {}, None), lambda s, day: s, exc.problems, [])
        else:
            record.update(problems=[], crash=traceback.format_exc())
            found = [cases.crashed(raised_at(exc))]
        text = json.dumps({**record, **bound}, indent=2, default=str)
    sealed = (text + "\n").encode()
    with record_path.open("xb") as f:
        f.write(sealed)
    _create(listed, cases.render(found))
    sha = hashlib.sha256(sealed).hexdigest()
    got = json.loads(sealed)
    _log_attempt(repo / ATTEMPTS, commit, got["input_hash"], sha, len(found))
    return {**got, "sealed_sha256": sha, "case_count": len(found)}


def _log_attempt(path, commit, input_hash, sha, count):
    path.parent.mkdir(parents=True, exist_ok=True)
    before = path.read_text() if path.exists() else ""
    number = 1 + len(re.findall(r"^\| \d+ \|", before, re.M))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with path.open("a") as f:
        f.write(f"| {number} | {now} | {commit} | {input_hash or '-'} | {sha} | {count} |\n")


def _preconditions(record_path, out, repo):
    if any((out / name).exists() for name in RESULTS):
        raise Refused(f"{out} already has a result or an abort; a further step needs a new amendment")
    try:
        sealed = record_path.read_bytes()
        record = json.loads(sealed)
    except (OSError, ValueError):
        sealed, record = b"", {}
    shared = _shared(repo, sealed)
    # before the git checks: inside the repository, RESERVED also dirties the tree
    if (out / RESERVATION).exists() or shared.exists():
        raise _reserved(out, shared)
    if record.get("status") != "pass":
        raise Refused("no passing check record")
    _git(repo, "fetch", "-q", "origin")
    head = _git(repo, "rev-parse", "HEAD")
    if head != _git(repo, "rev-parse", "origin/main"):
        raise Refused("HEAD is not origin/main")
    if _git(repo, "status", "--porcelain"):
        raise Refused("tree is not clean")
    try:
        declaration = _git(repo, "show", f"HEAD:{DECLARATION}")
    except subprocess.CalledProcessError:
        raise Refused(f"no run declaration is merged at {DECLARATION}") from None
    declared = re.findall(r"^- sealed_sha256: ([0-9a-f]{64})$", declaration, re.M)
    if len(declared) != 1:
        raise Refused("the run declaration does not have one filled-in sealed_sha256 line")
    if declared[0] != hashlib.sha256(sealed).hexdigest():
        raise Refused("the sealed record differs from the declared one")
    try:
        _git(repo, "merge-base", "--is-ancestor", record["code_commit"], head)
    except subprocess.CalledProcessError:
        raise Refused("code commit differs from the one that was checked") from None
    changed = _git(repo, "diff", "--name-only", "--no-renames", record["code_commit"], head).splitlines()
    if [p for p in changed if p not in MAY_DIFFER and not p.startswith(FORWARD)]:
        raise Refused("code, rules or inputs changed since the check")
    return record, head, shared


def run(archive, universe, record_path, out=OUT, repo=REPO, window=Window(), config=Config(),
        yahoo=report.YAHOO, expected_yahoo_rows=107):
    record, head, shared = _preconditions(record_path, out, repo)
    if any(record.get(k) != v for k, v in _bound(config, window).items()):
        raise Refused("config or window differs from the one that was checked")
    try:  # before the run: no detail of a problem is printed
        prepared = Prepared(loader.load(archive, universe, window), config)
        if prepared.loaded.input_hash != record["input_hash"]:
            raise Refused("input hashes differ from the ones that were checked")
        stop, listed = prepared.gate()
        if stop:
            raise Refused("phase 1 does not pass on these inputs")
        rebuilt = _json({**build_record(prepared, config), **_bound(config, window),
                         "code_commit": record["code_commit"]})
    except Refused:
        raise
    except Exception:
        raise Refused("inputs no longer load: phase 2 stopped before the run") from None
    text = lambda r, k: json.dumps(r.get(k), sort_keys=True)  # text, so that NaN equals NaN
    differs = sorted(k for k in {*rebuilt, *record} if text(rebuilt, k) != text(record, k))
    if differs:
        raise Refused(f"the rebuilt record differs from the supplied one, in: {', '.join(differs)}")
    try:  # an edited record would be a new hash, and so a new reservation (A9 §6)
        attempts = _git(repo, "show", f"HEAD:{ATTEMPTS}")
    except subprocess.CalledProcessError:
        attempts = ""
    if f"| {hashlib.sha256(record_path.read_bytes()).hexdigest()} |" not in attempts:
        raise Refused("the sealed record is not one that phase 1 logged in ATTEMPTS.md")
    out.mkdir(parents=True, exist_ok=True)
    try:
        for path in (shared, out / RESERVATION):  # shared first: a refused run leaves nothing in out
            _create(path, f"phase 2 started at commit {head}, output {out.resolve()}\n")
    except FileExistsError:
        raise _reserved(out, shared) from None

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
    p.add_argument("--record", type=Path, required=True, help="sealed record; keep it outside the repository")
    args = p.parse_args(argv)
    if args.phase == "check":
        warnings.simplefilter("ignore")
        level = logging.root.manager.disable
        logging.disable(logging.CRITICAL)  # a library's message could name what it was reading
        try:
            got = check(args.archive, UNIVERSE, args.record)
        except Refused as exc:
            print(f"refused: {exc}")
            return 2
        finally:
            logging.disable(level)
        print("\n".join([f"check {got['status']}", f"cases: {got['case_count']}", f"CASES: {cases_path(args.record)}",
                         f"sealed record: {args.record}", f"sealed sha256: {got['sealed_sha256']}"]))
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
