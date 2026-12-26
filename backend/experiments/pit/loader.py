"""
Archive folder -> the simulator's inputs. Layout:
  MANIFEST.json  {"files": [{"path", "sha256", ("from", "to", "retrieved" for actions)}]}; every file is listed
  bhavcopy/cm<DDMONYYYY>bhav.csv.zip (weekend sessions included)   lists/indices_data<Mon><YYYY>.zip
  actions/*.csv  symbolchange.csv
  terms/{actions,cessations,notices,isin_links,reviews}.jsonl  terms/holidays.json
  terms/confirmations.jsonl (optional): {symbol, ex_date, flag, source} for a review flag (A5 §6)
Typed records use symbols; they are matched to securities the same way as export rows.
"""
from __future__ import annotations

import hashlib
import json
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields, replace
from datetime import date, datetime, timedelta
from itertools import combinations, groupby
from operator import itemgetter

from . import simulator  # noqa: F401  (puts backend/ paths in place)
from universe import UNIVERSE_49  # noqa: E402

from . import actions as ac
from . import identity as idn
from . import monthly_lists as ml
from . import reader
from .aborts import PitAbort, PitError, Problem, Reason, raised_at
from .bhavcopy import SERIES, parse_bhavcopy, select_rows, valid_observation
from .inputs import Cessation
from .sessions import build_sessions, check_coverage
from .views import passes_raw_checks

FROZEN_AS_OF = date(2026, 11, 14)


@dataclass(frozen=True)
class Window:
    start: date = date(2012, 4, 1)
    end: date = date(2023, 3, 31)
    first_rank: tuple = (2013, 4)
    last_rank: tuple = (2022, 2)

    def months(self):
        y, m = self.first_rank
        while (y, m) <= self.last_rank:
            yield y, m
            y, m = (y, m + 1) if m < 12 else (y + 1, 1)


def _abort(reason, detail, *paths):
    return PitAbort([Problem(reason, detail, paths=paths)])


class Archive:
    """Every file is checksummed, and the bytes hashed are the bytes parsed."""

    def __init__(self, root):
        self.root = root
        try:
            manifest = (root / "MANIFEST.json").read_bytes()
            self.entries = {e["path"]: e for e in json.loads(manifest)["files"]}
        except (OSError, ValueError, KeyError) as exc:
            raise _abort(Reason.SCHEMA, f"manifest: {exc}", "MANIFEST.json") from exc
        on_disk = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} - {"MANIFEST.json"}
        if on_disk - self.entries.keys():
            extra = sorted(on_disk - self.entries.keys())
            raise _abort(Reason.CHECKSUM, f"files not in the manifest: {extra[:5]}", *extra)
        if self.entries.keys() - on_disk:
            gone = sorted(self.entries.keys() - on_disk)
            raise _abort(Reason.MISSING_FILE, f"listed files missing: {gone[:5]}", *gone)
        self.hashes = {"MANIFEST.json": hashlib.sha256(manifest).hexdigest()}
        for path in sorted(self.entries):  # parsed or not, circulars included
            self._verified(path)

    def names(self, prefix):
        return sorted(p for p in self.entries if p.startswith(prefix))

    def read(self, path):
        if path not in self.entries:
            raise _abort(Reason.MISSING_FILE, f"{path} is not in the manifest", path)
        return self._verified(path)

    def _verified(self, path):
        data = (self.root / path).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != self.entries[path]["sha256"]:
            raise _abort(Reason.CHECKSUM, f"{path} does not match its manifest checksum", path)
        self.hashes[path] = digest
        return data

    def records(self, path):
        try:
            return [json.loads(line) for line in self.read(path).decode().splitlines() if line.strip()]
        except ValueError as exc:
            raise _abort(Reason.SCHEMA, f"{path}: {exc}", path) from exc


def _record(cls, raw, **mapped):
    """A dataclass from a JSON object; ISO strings become dates, unknown fields abort."""
    try:
        known = {f.name: f.type for f in fields(cls)}
        out = {k: (date.fromisoformat(v) if v is not None and "date" in str(known[k]) else v) for k, v in raw.items()}
        return cls(**{**out, **mapped})
    except (KeyError, TypeError, ValueError) as exc:
        raise _abort(Reason.SCHEMA, f"{cls.__name__} record {raw}: {exc}") from exc


@contextmanager
def in_file(path):
    """Whatever stops while `path` is being read is about that file."""
    try:
        yield
    except PitAbort as exc:
        raise PitAbort([replace(p, paths=p.paths or (path,)) for p in exc.problems]) from exc
    except PitError as exc:
        raise PitAbort([replace(exc.problem, paths=(path,))]) from exc
    except Exception as exc:  # parsers raise many types
        raise PitAbort([Problem(Reason.SCHEMA, f"{path}: {type(exc).__name__}: {exc}", paths=(path,),
                                where=raised_at(exc))]) from exc


class SymbolIndex:
    """identity.security_for over indexed observations: (symbol, date) -> security or None."""

    def __init__(self, observations, chains, changes):
        self.changes, self.by_key, self.by_symbol = changes, {}, {}
        # in date order; keyed by the name each observation leads to, keeping only the days the answer changes
        for day, group in groupby(observations, key=itemgetter(0)):
            today = {}
            for _, symbol, isin in group:
                today.setdefault(idn.canonical(symbol, day, changes), set()).add(chains.security_of[isin])
                self.by_symbol.setdefault(symbol, set()).add(chains.security_of[isin])
            for key, found in today.items():
                days, answers = self.by_key.setdefault(key, ([], []))
                if not answers or answers[-1] != found:
                    days.append(day)
                    answers.append(found)

    def key(self, symbol, on):
        """The key of the bars of whoever `symbol` means on `on`."""
        return idn.resolve_key(symbol, on, self.changes,
                               lambda k: bisect_right(self.by_key.get(k, ((), ()))[0], on) > 0)

    def holders(self, symbol):
        """Every security that ever traded as `symbol`."""
        return self.by_symbol.get(symbol, set())

    def displaced(self, symbol, on):
        """Did `symbol` have a holder of its own on `on` that another security has replaced since?"""
        return "~" in self.key(symbol, on)

    def __call__(self, symbol, on):
        key = self.key(symbol, on)
        days, answers = self.by_key.get(key, ((), ()))
        i = bisect_right(days, on)
        if not i:
            return None
        latest = answers[i - 1]
        return next(iter(latest)) if len(latest) == 1 else None


@dataclass
class Loaded:
    sessions: list
    rows: dict              # security -> {session: Row}
    weekend: dict
    actions: dict
    cessations: dict
    reviews: dict
    members: dict           # arm -> {rank date: frozenset(security)}
    terminal: date
    raw: dict               # latest symbol -> {day: Row}, for the A2 raw checks only
    listed: dict            # arm -> {rank date: {raw key: security}}
    symbols: dict           # security -> {date: symbol}
    changes: object
    problems: list
    logged_rows: list
    change_logs: list
    frozen_not_traded: list
    input_hash: str
    exclusions: list
    frozen_differences: dict
    confirmed: dict         # security -> {(ex_date, review flag)}
    text_overrides: list    # typed records that replaced a text reading: both, and whether they disagree
    scheme_rows_to_cessation: list
    face_values: list       # A5 §9: each derived face value, or why there is none
    ignored_no_amount: list  # A5 §10
    unmatched: dict         # arm -> {rank date: {raw key}}: listed names no security was found for
    dropped_dates: list     # weekdays that are not sessions, with listed-name and close counts
    scheme_dates: dict      # security -> {ex_date} of its scheme rows, kept or not (A8)

    def symbol(self, security, on=None):
        seen = self.symbols.get(security, {})
        days = [d for d in seen if on is None or d <= on]
        return seen[max(days)] if days else (seen[min(seen)] if seen else security)


def _override(symbol, ex_date, purpose, typed, text):
    """Both readings of a row a typed record replaces (A5 §5); text is None if the row could not be read."""
    def say(records):
        return sorted(str({k: v for k, v in asdict(x).items() if v is not None and v is not False and v != ""
                           and k not in ("currency_stated", "parts", "listed_twice")}) for x in map(ac._terms, records))

    text = None if text is None else list(text)
    return {"symbol": symbol, "ex_date": ex_date.isoformat(), "row": purpose, "typed": say(typed),
            "text": None if text is None else say(text),
            "disagrees": text is not None and {ac._terms(x) for x in typed} != {ac._terms(x) for x in text}}


def _beside_consideration(records, ex_date):
    """Is there a consideration record that governs a scheme row here if the name does not keep trading (A5 §1)?"""
    return any(
        c.kind in simulator.CONSIDERATION and c.effective and abs((c.effective - ex_date).days) <= ac.MOVED_DAYS
        for c in records)


def _stops_after_ex_date(rows, sessions, ex_date):
    """Traded on the ex-date session but not after: without a trade that day the delayed-open rule aborts itself."""
    i = bisect_left(sessions, ex_date)
    day = sessions[i] if i < len(sessions) else None
    return day in rows and valid_observation(rows[day]) and not ac.keeps_trading(rows, sessions, ex_date)


def _sourced_review(raw):
    """The official files checked for the date, and what they showed (Amendment 6, answer 5)."""
    files = raw.get("files")
    return bool(raw.get("finding") == "no action found" and isinstance(files, list) and files and all(
        isinstance(f, dict) and f.get("name") and re.fullmatch("[0-9a-f]{64}", str(f.get("sha256"))) for f in files))


def _ledger_reduction(records, ex_date):
    """A cash reduction of the ledger on this date: it replaces the row's reading (Amendment 6, answer 9)."""
    # the same date only: a reduction is never matched by closeness (A3 §11)
    return any(c.kind == "reduction" and c.cash_per_share and c.effective == ex_date for c in records)


APRIL_2013_LIST = date(2013, 4, 18)  # accepted by protocol §2


def _read_universe(data):
    return frozenset(line.strip() for line in data.decode().splitlines() if line.strip() and not line.startswith("#"))


def load(root, universe_path, window=Window()):
    """Any unreadable or ill-formed input becomes a PitAbort, never a bare traceback."""
    try:
        return _load(root, universe_path, window)
    except PitAbort:
        raise
    except PitError as exc:
        raise PitAbort([exc.problem]) from exc
    except Exception as exc:  # parsers raise many types; any of them means an unusable file
        raise PitAbort([Problem(Reason.SCHEMA, f"{type(exc).__name__}: {exc}", where=raised_at(exc))]) from exc


def _load(root, universe_path, window):
    archive = Archive(root)
    with in_file("symbolchange.csv"):
        changes = idn.SymbolChanges(idn.read_symbol_changes(archive.read("symbolchange.csv").decode("utf-8-sig")))
    with in_file("terms/holidays.json"):
        holidays = {date.fromisoformat(k): v for k, v in json.loads(archive.read("terms/holidays.json")).items()}
    universe_bytes = universe_path.read_bytes()
    frozen = _read_universe(universe_bytes)

    lists = {}
    for y, m in window.months():
        path = f"lists/indices_data{date(y, m, 1):%b%Y}.zip"
        if path not in archive.entries:
            raise _abort(Reason.LIST_MISSING, f"{path} is not in the archive")
        lists[(y, m)] = ml.read_zip(root / path, y, m, data=archive.read(path))

    term_actions = archive.records("terms/actions.jsonl")
    cessation_records = archive.records("terms/cessations.jsonl")
    with in_file("terms/isin_links.jsonl"):
        links = [_record(idn.IsinLink, r) for r in archive.records("terms/isin_links.jsonl")]
    with in_file("terms/notices.jsonl"):
        notices = [_record(ml.Notice, r, added=frozenset(r.get("added", ())), removed=frozenset(r.get("removed", ())))
                   for r in archive.records("terms/notices.jsonl")]

    wanted = set(frozen) | set(UNIVERSE_49) | set(idn.OMITTED_SYMBOLS)
    wanted |= {s for l in lists.values() for s in l.symbols}
    confirmations = (archive.records("terms/confirmations.jsonl")
                     if "terms/confirmations.jsonl" in archive.entries else [])
    wanted |= {r.get(k) for r in term_actions + cessation_records + confirmations
               for k in ("symbol", "security", "acquirer")} - {None}
    known = 0
    while len(wanted) > known:  # names connected through symbolchange.csv, however long the chain
        known = len(wanted)
        wanted |= {c.new for c in changes if c.old in wanted} | {c.old for c in changes if c.new in wanted}
    linked = {isin for k in links for isin in (k.old, k.new)}

    by_day, weekend_rows, closes = {}, {}, {}
    for path in archive.names("bhavcopy/"):
        try:
            day = datetime.strptime(path.rsplit("/", 1)[1][2:11], "%d%b%Y").date()
        except ValueError as exc:
            raise _abort(Reason.SCHEMA, f"bhavcopy file name {path}", path) from exc
        if not window.start <= day <= window.end:
            continue
        if day in by_day or day in weekend_rows:  # A2 §2: a second file is a second row for every name
            raise _abort(Reason.DUPLICATE_ROW, f"two bhavcopy files for {day}: {path}", path)
        with in_file(path):
            parsed = parse_bhavcopy(archive.read(path), day)
        kept = [r for r in parsed if r.symbol in wanted or r.isin in linked]
        (weekend_rows if day.weekday() >= 5 else by_day)[day] = kept
        if day.weekday() < 5:
            for r in parsed:
                if r.close > 0:
                    closes.setdefault(r.symbol, set()).add(day)

    sessions = build_sessions(by_day.keys(), holidays, window.start, window.end)
    check_coverage(closes, sessions, holidays.keys())
    spans = [(min(d), max(d)) for d in closes.values()]
    dropped_dates = [{"date": day.isoformat(), "listed": sum(a <= day <= b for a, b in spans),
                      "closes": sum(day in d for d in closes.values())}
                     for day in (window.start + timedelta(n) for n in range((window.end - window.start).days + 1))
                     if day.weekday() < 5 and day not in by_day]
    del closes

    def observations():
        return ((day, r.symbol, r.isin) for day in sessions for r in by_day[day] if r.series != "BZ")

    seen, change_points = {}, []
    for day, symbol, isin in observations():
        if seen.get(symbol) != isin:
            change_points.append((day, symbol, isin))
            seen[symbol] = isin
    chains = idn.build_chains(change_points, changes, links)
    lookup = SymbolIndex(observations(), chains, changes)
    problems = list(chains.problems)

    rows, weekend, symbols, current = {}, {}, {}, {}
    for target, days in ((rows, by_day), (weekend, weekend_rows)):
        for day, parsed in sorted(days.items()):
            chosen, found, _ = select_rows(parsed, day, chains.security_of.get)
            problems += found
            for security, row in chosen.items():
                target.setdefault(security, {})[day] = row
                if current.get(security) != row.symbol:  # only the days the name changes
                    symbols.setdefault(security, {})[day] = current[security] = row.symbol

    export = []
    for path in archive.names("actions/"):
        with in_file(path):
            data = archive.read(path)
            retrieved = archive.entries[path].get("retrieved")
            export += [{**r, "source": f"{path} sha256 {archive.hashes[path]} row {r['row']}",
                        "retrieved": retrieved and date.fromisoformat(retrieved), "file": path}
                       for r in ac.read_action_export(data.decode("utf-8-sig"))]
    history = ac.RowHistory(export, changes, lookup.key)  # every row, including those after the price window
    spans = [(date.fromisoformat(archive.entries[p]["from"]), date.fromisoformat(archive.entries[p]["to"]))
             for p in archive.names("actions/")]
    ac.check_action_coverage(spans)

    def resolve(symbol, on, what):
        security = lookup(symbol, on)
        if security is None:
            problems.append(Problem(Reason.UNMATCHED_ACTION_ROW, f"{what} matches no security", symbol, on))
        return security

    typed, actions = {}, {}  # typed: (security, date) -> typed records
    with in_file("terms/actions.jsonl"):
        for raw in term_actions:
            record = _record(ac.Action, raw, kind=ac.Kind(raw["kind"]))
            security = resolve(record.symbol, record.ex_date or window.start, "typed action")
            if security is not None:
                actions.setdefault(security, []).append(record)
                # an unevidenced revision must not remove the old record unseen (A3 §11)
                evidenced = record.revises and ac._dated(record) and record.announced < record.revises
                for d in {record.ex_date, record.revises if evidenced else None} - {None}:
                    typed.setdefault((security, d), []).append(record)

    cessations = {}
    with in_file("terms/cessations.jsonl"):
        for raw in cessation_records:
            if raw.get("kind") not in (*simulator.CONSIDERATION, "suspension"):
                problems.append(Problem(Reason.SCHEMA, f"unknown cessation kind: {raw}",
                                        paths=("terms/cessations.jsonl",)))
                continue
            if raw.get("kind") == "reduction" and "ratio" not in raw:  # an absent ratio must not read as zero
                problems.append(Problem(Reason.MISSING_TERMS, "capital reduction without new shares per old share",
                                        raw.get("security")))
                continue
            if not isinstance(raw.get("basis_confirmed", ""), str):  # a bare true names no source
                problems.append(Problem(Reason.SCHEMA, f"basis_confirmed must name its source: {raw}",
                                        paths=("terms/cessations.jsonl",)))
                continue
            if (raw.get("kind") in ("swap", "reduction") and raw.get("cash_date")
                    and raw.get("cash_per_share") is None):  # read as no cash, it would be paid as 0
                problems.append(Problem(Reason.MISSING_TERMS, "a cash date without its amount", raw.get("security")))
                continue
            on = raw.get("suspended") or raw.get("effective")
            if not on or not raw.get("source"):
                problems.append(Problem(Reason.MISSING_TERMS, "cessation record without a date or source",
                                        raw.get("security")))
                continue
            on = date.fromisoformat(on)
            security = resolve(raw["security"], min(on, window.end), "cessation record")
            acquirer = resolve(raw["acquirer"], min(on, window.end), "acquirer") if raw.get("acquirer") else None
            if security is not None:
                cessations.setdefault(security, []).append(
                    _record(Cessation, raw, security=security, acquirer=acquirer))

    frozen_list = ml.MonthlyList(FROZEN_AS_OF, frozen)
    mapped, found, logged = ac.map_action_rows(export, lookup, [*lists.values(), frozen_list], changes)
    problems += found
    exported = {}  # (security, ex-date) -> {distinct PURPOSE: its first row}
    for r in mapped:
        if window.start <= r["ex_date"] <= window.end:
            exported.setdefault((r["security"], r["ex_date"]), {}).setdefault(r["purpose"], r)
    overrides, to_cessation, face_values, no_amount = [], [], [], []
    scheme_dates = {}
    times = ac.occurrences(mapped)
    for (security, ex_date), purposes in sorted(exported.items()):
        symbol = min(r["symbol"] for r in purposes.values())
        here = typed.get((security, ex_date), [])
        unquoted = [t for t in here if t.row not in purposes]
        text, payments, unreadable = {}, [], []  # text: distinct non-dividend reading -> its action
        for purpose, r in sorted(purposes.items()):
            readings = reader.read_purpose(purpose)
            scheme = bool(readings) and any(x.scheme for x in readings)
            if scheme:  # recorded before anything later decides what the row becomes (A8)
                scheme_dates.setdefault(security, set()).add(ex_date)
            trades = scheme and ac.keeps_trading(rows.get(security, {}), sessions, ex_date)
            if scheme and not trades and _beside_consideration(cessations.get(security, []), ex_date):
                to_cessation.append({"symbol": r["symbol"], "ex_date": ex_date.isoformat(), "row": purpose})
                readings = [x for x in readings if not x.scheme]
                if not readings:
                    continue
            elif scheme and _stops_after_ex_date(
                    rows.get(security, {}), sessions, ex_date):  # A5 §1: the ex-date open may not price it
                problems.append(Problem(Reason.NO_OPEN_WITHIN_5, "scheme row on a name that does not keep trading "
                                        "and has no consideration record", symbol, ex_date))
            if readings and _ledger_reduction(cessations.get(security, []), ex_date):
                to_cessation += [{"symbol": r["symbol"], "ex_date": ex_date.isoformat(), "row": purpose}
                                 for x in readings if x.kind is ac.Kind.REDUCTION]
                readings = [x for x in readings if x.kind is not ac.Kind.REDUCTION]  # booked from the ledger
                if not readings:
                    continue
            mine = []
            for x in readings or ():
                action, log = ac.text_action(x, r, history, spans)
                # on a name that keeps trading, the factor waits for the trade that shows it; a later record
                # must not decide which earlier dates see it
                mine.append((x, replace(action, if_trading=True) if trades and x.scheme else action))
                if log:
                    face_values.append(log)
            mine = ac.linked_reduction(mine)
            quoted = [t for t in here if t.row == purpose]
            replacing = quoted or [t for t in unquoted if t.kind in {x.kind for x, _ in mine}]
            if replacing:
                overrides.append(_override(symbol, ex_date, purpose, replacing, [a for _, a in mine] if readings else None))
            if quoted:
                continue
            if readings is None:
                unreadable.append(purpose)
            for reading, action in mine:
                if reading.kind is ac.Kind.DIVIDEND:
                    payments += [((purpose, i), action) for i in range(times[security, ex_date, purpose])]
                else:
                    text.setdefault(reading, action)
        dividends, ignored, clash = ac.day_dividends(payments)
        no_amount += [{"symbol": symbol, "ex_date": ex_date.isoformat(), "row": p} for p in dict.fromkeys(row for row, _ in ignored)]
        records = [*text.values(), *dividends]
        if unreadable:
            problems.append(Problem(Reason.UNREADABLE_PURPOSE, f"type not readable: {'; '.join(unreadable)}",
                                    symbol, ex_date))
        need, have = Counter(x.kind for x in records), Counter(t.kind for t in unquoted)
        detail = (f"export rows name {sorted(k.value for k in need.elements())}, typed records "
                  f"{sorted(k.value for k in have.elements())}: {'; '.join(sorted(purposes))}")
        if records and set(have) - set(need):
            problems.append(Problem(Reason.ACTION_TYPE_MISMATCH, detail, symbol, ex_date))
        if any(0 < have[k] < need[k] for k in need):
            problems.append(Problem(Reason.MISSING_TERMS, detail, symbol, ex_date))
        if clash and not have[ac.Kind.DIVIDEND]:
            problems.append(Problem(Reason.UNRESOLVED_RECORDS, f"document needed: {clash}", symbol, ex_date))
            records = [a for a in records if a.kind is not ac.Kind.DIVIDEND]
        actions.setdefault(security, []).extend(a for a in records if not have[a.kind])

    confirmed = {}
    with in_file("terms/confirmations.jsonl"):
        for raw in confirmations:
            day = date.fromisoformat(raw["ex_date"])
            security = resolve(raw["symbol"], day, "confirmation")
            if not raw.get("source"):
                problems.append(Problem(Reason.MISSING_TERMS, "confirmation without a source", raw["symbol"], day))
            elif security is not None:
                confirmed.setdefault(security, set()).add((day, raw["flag"]))

    reviews = {}
    with in_file("terms/reviews.jsonl"):
        for raw in archive.records("terms/reviews.jsonl"):
            day = date.fromisoformat(raw["date"])
            security = resolve(raw["symbol"], day, "review")
            if raw["result"] != "no_missing_action" or _sourced_review(raw):
                reviews[(security, day)] = raw["result"]

    rank_dates = {ym: max(d for d in sessions if (d.year, d.month) == ym) for ym in window.months()}
    for ym, rank in rank_dates.items():
        # read_zip holds the month, so a date after the rank date has no session in between
        if (rank - lists[ym].as_of).days > 5 and lists[ym].as_of != APRIL_2013_LIST:
            raise _abort(Reason.LIST_SCHEMA, f"list dated {lists[ym].as_of}, more than 5 days before {rank}")
    after = [d for d in sessions if d > rank_dates[window.last_rank]]
    later_month = [d for d in after if (d.year, d.month) != (after[0].year, after[0].month)] if after else []
    if not later_month:
        raise _abort(Reason.MISSING_FILE, "no terminal-mark session after the last holding month")
    terminal = later_month[0]

    excluded = idn.excluded_securities(change_points, chains, changes, UNIVERSE_49)
    members = {"point_in_time": {}, "frozen_list": {}}
    listed = {"point_in_time": {}, "frozen_list": {}}
    # resolved at the list's own date; only window prices are loaded, so the answer is the latest holder's bars
    not_traded = sorted(s for s in frozen if lookup(s, FROZEN_AS_OF) is None)
    raw = raw_rows(by_day, changes)
    unmatched = {"point_in_time": {}, "frozen_list": {}}
    for ym, rank in rank_dates.items():
        for arm, names, as_of in (("point_in_time", lists[ym].symbols, lists[ym].as_of),
                                  ("frozen_list", frozen, FROZEN_AS_OF)):
            found = {}
            for symbol in sorted(names):
                security = lookup(symbol, as_of)
                if security is not None:
                    found[lookup.key(symbol, as_of)] = security
                    continue
                key = lookup.key(symbol, as_of)
                unmatched[arm].setdefault(rank, set()).add(key)
                # a frozen name that never traded is normal; one passing the raw checks is not (A2 scope)
                if arm == "point_in_time" or (key in raw and passes_raw_checks(raw[key], sessions, rank)):
                    problems.append(Problem(Reason.UNMATCHED_SYMBOL, "unmatched or ambiguous at list date",
                                            symbol, as_of if arm == "point_in_time" else rank))
            keep = idn.arm_securities(found.values(), excluded, change_points, chains)
            members[arm][rank] = frozenset(keep)
            listed[arm][rank] = {k: s for k, s in found.items() if s in keep}

    logs = [ml.change_log(lists[a], lists[b], changes, notices)
            for a, b in zip(window.months(), list(window.months())[1:])]
    digest = hashlib.sha256()
    for name, value in sorted({**archive.hashes, "universe": hashlib.sha256(universe_bytes).hexdigest(),
                               "reading_table": reader.TABLE_SHA256}.items()):
        digest.update(f"{name}:{value}\n".encode())
    frozen_now = {idn.canonical(s, FROZEN_AS_OF, changes) for s in frozen}
    differences = {arm: idn.frozen_differences(frozen_now, set().union(*by_rank.values()))
                   for arm, by_rank in listed.items()}
    out = Loaded(sessions, rows, weekend, actions, cessations, reviews, members, terminal,
                  raw, listed, symbols, changes, problems, logged, logs, not_traded,
                  digest.hexdigest(), [], differences, confirmed, overrides, to_cessation, face_values, no_amount, unmatched, dropped_dates,
                  scheme_dates)
    out.exclusions = sorted(out.symbol(s) for s in excluded if s in rows)
    return out


def raw_rows(by_day, changes):
    """views.raw_series with an indexed change list: latest symbol -> {day: Row}."""
    out = {}
    for day, rows in by_day.items():
        key = {}
        for row in sorted(rows, key=lambda r: SERIES.index(r.series)):
            if valid_observation(row):
                if row.symbol not in key:
                    key[row.symbol] = (idn.canonical(row.symbol, day, changes)
                                       if row.symbol in changes.by_old or row.symbol in changes.by_new
                                       else row.symbol)
                out.setdefault(key[row.symbol], {}).setdefault(day, row)
    return out


def revision_warnings(actions):
    """Same security and type, ex-dates within 60 days, different terms and no evidence either way."""
    out = []
    for security, records in sorted(actions.items()):
        for a, b in combinations(sorted((r for r in records if r.ex_date), key=lambda r: r.ex_date), 2):
            same_type = a.kind is b.kind and (a.component == b.component or not a.component or not b.component)
            if (same_type and 0 < (b.ex_date - a.ex_date).days <= ac.MOVED_DAYS
                    and replace(ac._terms(a), component="") != replace(ac._terms(b), component="")
                    and b.revises != a.ex_date and not (a.separate_evidence or b.separate_evidence)):
                out.append((security, a.kind.value, a.ex_date, b.ex_date))
    return out
