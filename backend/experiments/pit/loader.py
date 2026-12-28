"""
Archive folder -> the simulator's inputs. Layout:
  MANIFEST.json  {"files": [{"path", "sha256", ("from", "to", "retrieved" for actions)}]}; every file is listed
  bhavcopy/cm<DDMONYYYY>bhav.csv.zip (weekend sessions included)   lists/indices_data<Mon><YYYY>.zip
  actions/*.csv  symbolchange.csv
  terms/{actions,cessations,notices,isin_links,reviews}.jsonl  terms/holidays.json
  terms/open_cases.jsonl  {security, event, missing, from, source}; it must exist, even if empty (A10 §6)
  bhavcopy rows of a second security (A10 §4) are read by the ISIN and series its record names, for its close only
  terms/confirmations.jsonl (optional): {symbol, ex_date, flag, source} for a review flag (A5 §6)
Typed records use symbols. Where a symbol has had several holders, a record states the `isin` of its company, or an
action quotes the export row it is about; else it aborts (A12, 4). An action that quotes a compound row names its `part`.
"""
from __future__ import annotations

import hashlib
import json
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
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
from .inputs import Cessation, Market, OpenCase, Part, Payment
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


def _named(records, *keys):
    """An optional name or source is a text that says something, or it is not there."""
    for r in records:
        for k in keys:
            if k in r and not (isinstance(r[k], str) and r[k].strip()):
                raise _abort(Reason.SCHEMA, f"{k} is not a text: {r}")


def _strict(raw, required, what):
    """The object itself if it has exactly these fields: name -> str, float or date. Anything else is a SCHEMA error."""
    def good(value, kind):
        if kind is float:
            return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < float("inf")
        return isinstance(value, str) and bool(value.strip()) and (kind is str or bool(date.fromisoformat(value)))

    try:
        if isinstance(raw, dict) and raw.keys() == required.keys() and all(good(raw[k], t) for k, t in required.items()):
            return {k: date.fromisoformat(raw[k]) if t is date else raw[k] for k, t in required.items()}
    except ValueError:
        pass
    raise _abort(Reason.SCHEMA, f"{what} with unknown, missing or bad fields: {raw}")


def read_parts(raw):
    """The further parts of a swap or cash record (A10 §4 and §7, A11 12)."""
    out = []
    if not isinstance(raw, list):
        raise _abort(Reason.SCHEMA, f"parts is not a list: {raw}")
    for r in raw:
        kind = r.get("type") if isinstance(r, dict) else None
        if kind == "cash":
            out.append(Part(**_strict(r, {"type": str, "amount": float, "paid": date, "source": str}, "part")))
        elif kind == "security" and isinstance(r.get("payments"), list):
            known = _strict({k: v for k, v in r.items() if k != "payments"},
                            {"type": str, "units": float, "isin": str, "series": str, "source": str}, "part")
            payments = []
            for x in r["payments"]:
                form = {"type": str, "amount": float, "paid": date, "source": str}
                if isinstance(x, dict) and x.get("type") == "dividend":
                    form["ex_date"] = date
                elif not isinstance(x, dict) or x.get("type") != "redemption":
                    raise _abort(Reason.SCHEMA, f"payment is neither a dividend nor a redemption: {x}")
                payments.append(Payment(**_strict(x, form, "payment")))
            out.append(Part(**known, payments=tuple(payments)))
        else:
            raise _abort(Reason.SCHEMA, f"part is neither cash nor a security with payments: {r}")
        if (out[-1].isin, out[-1].series) != (out[-1].isin.strip(), out[-1].series.strip()):  # it would match no row
            raise _abort(Reason.SCHEMA, f"part with a space in its ISIN or series: {r}")
        if kind == "security" and not out[-1].units:
            raise _abort(Reason.SCHEMA, f"part of no units: {r}")
        once = [replace(x, source="") for x in out[-1].payments]
        same = [(p.type, p.isin, p.series, p.amount, p.paid) for p in out]
        if len(set(once)) < len(once) or len(set(same)) < len(same):
            raise _abort(Reason.SCHEMA, f"a part or a payment is listed twice: {r}")
    return tuple(out)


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
        self.changes, self.by_key, self.by_symbol, self.last = changes, {}, {}, {}
        self.waiting, self._holders, self.trading = {}, {}, lambda names, on: set()
        # in date order; keyed by the name each observation leads to, keeping only the days the answer changes
        for day, group in groupby(observations, key=itemgetter(0)):
            today = {}
            for _, symbol, isin in group:
                today.setdefault(idn.canonical(symbol, day, changes), set()).add(chains.security_of[isin])
                self.by_symbol.setdefault(symbol, set()).add(chains.security_of[isin])
                self.last[chains.security_of[isin]] = day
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
        """
        Everyone `symbol` may mean (A12, 4, and answer 2): who ever traded under it or under an earlier symbol of it,
        whatever the dates of the changes, and an acquirer that is to list under one of them.
        """
        if symbol not in self._holders:
            self._holders[symbol] = {s for name in self.names(symbol)
                                     for s in (*self.by_symbol.get(name, ()), *self.waiting.get(name, ()))}
        return self._holders[symbol]

    def names(self, symbol):
        """`symbol` and every symbol that the change file leads to it, also after the data ends."""
        out = [symbol]
        for name in out:
            out += dict.fromkeys(c.old for c in self.changes.by_new.get(name, ()) if c.old not in out)
        return out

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
    part_closes: dict       # (isin, series) -> {session: valid close} of second securities (A10 §4)
    part_dividends: dict    # (isin, series) -> {ex-date: [rupees or None] of the dividends in the official files}
    part_events: dict       # (isin, series) -> {date its share count may change} (A11, 15)
    part_company: dict      # (isin, series) -> the security with that ISIN, if it is loaded
    part_issuers: dict      # (isin, series) -> {security of a company that may have issued it}
    open_cases: dict        # security -> [OpenCase] (A10 §6)
    link_dates: dict        # security -> {date of an ISIN change that no share-count event explains} (A12, 12)
    broken_names: list      # (security, its symbol, the next, first day, its rows): no symbol change links them (A12, 5)
    only_bz: list           # per new ISIN that trades only in BZ: its problem on each of its sessions (A12, answer 1)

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
        link_records = archive.records("terms/isin_links.jsonl")
        links = [_record(idn.IsinLink, r) for r in link_records]
        _named(link_records, "count_unchanged")
    with in_file("terms/notices.jsonl"):
        notices = [_record(ml.Notice, r, added=frozenset(r.get("added", ())), removed=frozenset(r.get("removed", ())))
                   for r in archive.records("terms/notices.jsonl")]

    wanted = set(frozen) | set(UNIVERSE_49) | set(idn.OMITTED_SYMBOLS)
    wanted |= {s for l in lists.values() for s in l.symbols}
    with in_file("terms/open_cases.jsonl"):
        form = {"security": str, "event": str, "missing": str, "from": date, "source": str}
        cases = []
        for r in archive.records("terms/open_cases.jsonl"):
            unknown = isinstance(r, dict) and r.get("from", "") is None  # stated as unknown (A10 §6)
            got = _strict({**r, "from": date.min.isoformat()} if unknown else r, form, "open case")
            cases.append({**got, "from": None if unknown else got["from"]})
    with in_file("terms/cessations.jsonl"):
        parts = [read_parts(r["parts"]) if "parts" in r else () for r in cessation_records]
        for r in cessation_records:
            if "parts" in r and r.get("kind") not in ("swap", "cash"):
                raise _abort(Reason.SCHEMA, f"parts on a record that is neither a swap nor cash: {r}")
            if {"listing_date", "listing_source"} & r.keys() and not (
                    r.get("kind") == "swap" and r.get("listing_date") and str(r.get("listing_source") or "").strip()):
                raise _abort(Reason.SCHEMA, f"a listing date needs a swap record and an official source: {r}")
            if "legal" in r:  # set by the code, never read
                raise _abort(Reason.SCHEMA, f"unknown field: {r}")
    seconds = frozenset((p.isin, p.series) for found in parts for p in found if p.type == "security")
    confirmations = (archive.records("terms/confirmations.jsonl")
                     if "terms/confirmations.jsonl" in archive.entries else [])
    reviewed = archive.records("terms/reviews.jsonl")
    for path, found in (("actions", term_actions), ("cessations", cessation_records), ("confirmations", confirmations),
                        ("reviews", reviewed)):
        with in_file(f"terms/{path}.jsonl"):
            _named(found, "isin", *["part"] * (path == "actions"))
    wanted |= {r.get(k) for r in term_actions + cessation_records + confirmations + cases
               for k in ("symbol", "security", "acquirer")} - {None}
    known = 0
    while len(wanted) > known:  # names connected through symbolchange.csv, however long the chain
        known = len(wanted)
        wanted |= {c.new for c in changes if c.old in wanted} | {c.old for c in changes if c.new in wanted}
    linked = {isin for k in links for isin in (k.old, k.new)}

    by_day, weekend_rows, closes, part_closes = {}, {}, {}, {}
    files = []
    for path in archive.names("bhavcopy/"):
        try:
            day = datetime.strptime(path.rsplit("/", 1)[1][2:11], "%d%b%Y").date()
        except ValueError as exc:
            raise _abort(Reason.SCHEMA, f"bhavcopy file name {path}", path) from exc
        if window.start <= day <= window.end:
            files.append((day, path))
    files.sort()
    current, renamed = {}, []  # ISIN -> (last day, its symbols then); (ISIN, symbol, next symbol, last day, first day)
    for day, path in files:
        if day in by_day or day in weekend_rows:  # A2 §2: a second file is a second row for every name
            raise _abort(Reason.DUPLICATE_ROW, f"two bhavcopy files for {day}: {path}", path)
        with in_file(path):
            parsed = parse_bhavcopy(archive.read(path), day, seconds)
        for r in parsed if day.weekday() < 5 else ():  # a weekend session values nothing (A3 §1)
            if (r.isin, r.series) in seconds:
                if day in part_closes.setdefault((r.isin, r.series), {}):
                    raise _abort(Reason.DUPLICATE_ROW, f"two rows for {r.isin} {r.series} on {day}", path)
                part_closes[r.isin, r.series][day] = r
        parsed = [r for r in parsed if r.series in SERIES]
        names = defaultdict(set)
        for r in parsed if day.weekday() < 5 else ():  # every row: one under a symbol no file links is not kept below
            names[r.isin].add(r.symbol)
        for isin, now in names.items():  # it may trade under both symbols on one day, or take a symbol twice
            last, before = current.get(isin, (day, now))
            renamed += [(isin, a, b, last, day) for b in sorted(now - before) for a in sorted(before)]
            current[isin] = day, now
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
    part_symbols = {k: {r.symbol for r in v.values()} for k, v in part_closes.items()}
    part_closes = {k: {d: r.close for d, r in v.items() if valid_observation(r)} for k, v in part_closes.items()}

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
    lookup.trading = lambda names, on: {chains.security_of.get(r.isin) for day in sessions[bisect_left(sessions, on):][:1]
                                        for r in by_day[day] if r.symbol in names} - {None}

    broken_names = [(chains.security_of.get(isin, isin), isin, a, b, day) for isin, a, b, last, day in renamed
                    if (isin in chains.security_of or {a, b} & wanted)
                    and idn.canonical(a, last, changes) != idn.canonical(b, day, changes)]
    if broken_names:  # shortcut: reads every price file again, worth indexing if links are often missing
        whole = {isin: {} for _, isin, *_ in broken_names}
        for day, path in files:
            for r in parse_bhavcopy(archive.read(path), day) if day in by_day else ():
                if r.isin in whole and valid_observation(r) and (
                        day not in whole[r.isin] or SERIES.index(r.series) < SERIES.index(whole[r.isin][day].series)):
                    whole[r.isin][day] = r
        broken_names = [(security, a, b, day, whole[isin]) for security, isin, a, b, day in broken_names]

    documented, only_bz = {k.new for k in links if k.source and k.kind in idn.CAPITAL_EVENTS}, {}
    for day in sessions:  # A2 §2 reads a BZ row only by a known ISIN, so a new one there goes unseen (A12, 6)
        for r in by_day[day]:
            if r.series == "BZ" and r.isin not in chains.security_of and r.isin not in documented:
                if security := lookup(r.symbol, day):
                    only_bz.setdefault((security, r.isin), []).append(Problem(
                        Reason.UNEXPLAINED_ISIN_CHANGE, f"{security} -> {r.isin}, in BZ only", r.symbol, day, security=security))
    problems += [found[0] for found in only_bz.values()]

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
                       for r in ac.read_action_export(data.decode("utf-8-sig"), {series for _, series in seconds})]
    undated, export = [r for r in export if not r["ex_date"]], [r for r in export if r["ex_date"]]
    second_rows = [r for r in export if r["series"] not in SERIES]
    export = [r for r in export if r["series"] in SERIES]
    history = ac.RowHistory(export, changes, lookup.key)  # every row, including those after the price window
    spans = [(date.fromisoformat(archive.entries[p]["from"]), date.fromisoformat(archive.entries[p]["to"]))
             for p in archive.names("actions/")]
    ac.check_action_coverage(spans)

    def resolve(symbol, on, what):
        security = lookup(symbol, on)
        if security is None:
            problems.append(Problem(Reason.UNMATCHED_ACTION_ROW, f"{what} matches no security", symbol, on))
        return security

    rank_dates = {ym: max(d for d in sessions if (d.year, d.month) == ym) for ym in window.months()}
    after = [d for d in sessions if d > rank_dates[window.last_rank]]
    later_month = [d for d in after if (d.year, d.month) != (after[0].year, after[0].month)] if after else []
    if not later_month:
        raise _abort(Reason.MISSING_FILE, "no terminal-mark session after the last holding month")
    terminal = later_month[0]

    listing, replaced = {}, {}  # symbol of an acquirer yet to list -> last day its F may fall on; {old companies}

    def as_listed(symbol):
        """The security that trades as `symbol` once listed (A10 §2), or its symbol if it never does in the data."""
        found = lookup(symbol, listing[symbol])
        return symbol if found is None or found in replaced[symbol] else found

    def doubt(reason, detail, symbol, on=None):
        """A faulty record is a problem of everyone its symbol may mean, whatever ISIN it states (A12, 4)."""
        problems.extend(Problem(reason, detail, symbol, on, security=s) for s in sorted(lookup.holders(symbol)) or [None])

    def owner(raw, symbol, on, what, row=None, takes=None):
        """
        The company a typed record means (A12, 4): by its ISIN, else the only holder, else that of the row it quotes.
        takes: the date of the event, if the quoted row has none (`on` is None).
        """
        among = lookup.holders(symbol)
        if "isin" in raw or not among:
            if (security := chains.security_of.get(raw.get("isin"))) in among:
                day = on or takes
                if day and len(among) > 1 and sessions[0] <= day < min(rows.get(security, ()), default=day):
                    doubt(Reason.UNMATCHED_SYMBOL, f"{what} states the ISIN of a company that first trades later", symbol, day)
                    return None
                return security
            problems.append(Problem(Reason.UNMATCHED_ACTION_ROW, f"{what} matches no security", symbol, on))
            return None
        found = among if len(among) == 1 else row_owners.get((symbol, on, row), ())
        if len(found) == 1:
            return next(iter(found))
        doubt(Reason.UNMATCHED_SYMBOL, f"{what} under a symbol that has had several holders states no ISIN", symbol, on)
        return None

    for r in cessation_records:
        if r.get("listing_date") and r.get("acquirer") and (on := r.get("effective") or r.get("suspended")):
            with in_file("terms/cessations.jsonl"):
                i = bisect_left(sessions, date.fromisoformat(r["listing_date"]))
                last = sessions[min(i + 5, len(sessions) - 1)]
                old = chains.security_of.get(r.get("isin")) or lookup(r["security"], date.fromisoformat(on))
                replaced.setdefault(r["acquirer"], set()).add(old)
            listing[r["acquirer"]] = max(last, listing.get(r["acquirer"], last))
    lookup.waiting = {symbol: {as_listed(symbol)} for symbol in listing}
    lookup._holders.clear()

    frozen_list = ml.MonthlyList(FROZEN_AS_OF, frozen)
    all_lists = [*lists.values(), frozen_list]
    stated = {(r.get("symbol"), date.fromisoformat(r["ex_date"]), r["row"]): chains.security_of.get(r["isin"])
              for r in term_actions if r.get("isin") and r.get("row") and r.get("ex_date")}
    mapped, found, logged = ac.map_action_rows(export, lookup, all_lists, changes, stated)
    problems += found
    row_owners = {}  # (symbol, ex-date, PURPOSE) -> the companies such rows belong to
    for r in mapped:
        row_owners.setdefault((r["symbol"], r["ex_date"], r["purpose"]), set()).add(r["security"])
    company_names = ac.list_names(all_lists, lookup)

    part_events, part_dividends = {k: set() for k in seconds}, {k: {} for k in seconds}
    part_since = {}  # (isin, series) -> the earliest date a record brings it in
    for r, further in zip(cessation_records, parts):
        for key in {(p.isin, p.series) for p in further}:
            day = date.fromisoformat(r.get("effective") or r.get("suspended") or window.start.isoformat())
            part_since[key] = min(day, part_since.get(key, day))
    part_quoted = {}  # (symbol, date, PURPOSE) of rows of second securities -> the typed records that quote it
    for names in part_symbols.values():
        known = 0
        while len(names) > known:  # the export uses later symbols too
            known = len(names)
            names |= {c.new for c in changes if c.old in names} | {c.old for c in changes if c.new in names}

    def of_second(key, symbol):
        """May a row of the series of a second security under `symbol` be about it? If it never trades, any may."""
        return symbol in part_symbols[key] if key in part_symbols else key[1] not in SERIES

    def same_series(a, b):  # EQ, BE and BZ are one name (A2 §2)
        return a == b or (a in SERIES and b in SERIES)

    # a row with ex-date "-" is logged; one that can change something needs a record for each of its appearances (A12, 6)
    quoted_for = defaultdict(list)  # an undated row -> the company whose ISIN each of its records states, or None
    quotes, dated_rows = defaultdict(list), {(r["symbol"], r["ex_date"], r["purpose"]) for r in export + second_rows}
    times = Counter((r["symbol"], r["purpose"]) for r in undated
                    if date.fromisoformat(archive.entries[r["file"]]["from"]) <= ac.COVERAGE[1])
    undated_rows = {(r["symbol"], r["purpose"]): r for r in undated if not ac.harmless(r["purpose"])
                    and date.fromisoformat(archive.entries[r["file"]]["from"]) <= ac.COVERAGE[1]}
    placed_rows = {}  # an undated row -> the companies its name settles; row_owners has every company it can mean
    for symbol, purpose in undated_rows:
        among = lookup.holders(symbol)
        meant = [ac.whose(r, among, company_names, lookup) for r in undated if (r["symbol"], r["purpose"]) == (symbol, purpose)]
        placed_rows[symbol, purpose] = set(meant) - {None}
        row_owners[symbol, None, purpose] = placed_rows[symbol, purpose] | (among if None in meant else set())

    typed, actions = {}, {}  # typed: (security, date) -> typed records
    with in_file("terms/actions.jsonl"):
        for raw in term_actions:
            dateless = {"ex_date": None} if (raw.get("symbol"), raw.get("row")) in undated_rows else {}
            record = _record(ac.Action, {**dateless, **{k: v for k, v in raw.items() if k != "isin"}}, kind=ac.Kind(raw["kind"]))
            undated_row = ((record.symbol, record.row) in undated_rows
                           and (record.symbol, record.ex_date, record.row) not in dated_rows)
            if raw.get("isin") and undated_row and chains.security_of.get(raw["isin"]) not in (
                    row_owners[record.symbol, None, record.row] or lookup.holders(record.symbol)):
                undated_row = False  # it means another company, so it does not clear the row
            if undated_row and (record.source or "").strip() and (record.ex_date or record.kind is ac.Kind.NO_EFFECT):
                quotes[record.symbol, record.row].append(record)
                quoted_for[record.symbol, record.row].append(chains.security_of.get(raw.get("isin")))
                if not record.ex_date:
                    continue  # it says that the row changes nothing, and has no date to place
            on = record.ex_date or window.start
            if record.kind is ac.Kind.NO_EFFECT and not (record.source or "").strip():  # A11, 18
                doubt(Reason.UNDOCUMENTED_EVENT, "no-effect record without a source", record.symbol, on)
            quoted = [r for r in second_rows if (r["symbol"], r["ex_date"], r["purpose"]) == (record.symbol, on, record.row)]
            second = [k for k in sorted(seconds) if any(of_second(k, r["symbol"]) and r["series"] == k[1] for r in quoted)
                      or record.symbol in part_symbols.get(k, ())]
            own_row = any((r["symbol"], r["ex_date"], r["purpose"]) == (record.symbol, on, record.row) for r in export)
            if second and (not lookup.holders(record.symbol) or quoted and not own_row):  # no company of ours (A11, 15)
                sourced = bool((record.source or "").strip())
                part_quoted.setdefault((record.symbol, on, record.row), []).append(record)
                for k in second:
                    if not sourced:
                        part_events[k].add(on)
                    elif record.kind is ac.Kind.DIVIDEND:
                        part_dividends[k].setdefault(on, []).append(record.amount)
                    elif record.kind is not ac.Kind.NO_EFFECT:
                        part_events[k].add(on)
                continue
            for k in second if not own_row else ():  # it may be about the second security: its units are in doubt
                if record.kind is not ac.Kind.NO_EFFECT and (record.kind is not ac.Kind.DIVIDEND or on >= part_since[k]):
                    part_events[k].add(on)
            if not own_row and any(on >= part_since[k] for k in second):  # ambiguous: A2 §3
                doubt(Reason.UNMATCHED_SYMBOL, "typed action under a symbol of a company and of a second security, and it quotes "
                      "no row of either", record.symbol, on)
            if len(lookup.holders(record.symbol)) > 1:
                try:
                    ac.factor(record, float("inf"), 1.0)
                except PitError as exc:  # whose it is cannot rest on a faulty record (A12, 4)
                    if exc.problem.reason in (Reason.UNDOCUMENTED_EVENT, Reason.MISSING_TERMS):
                        doubt(exc.problem.reason, exc.problem.detail, record.symbol, record.ex_date)
            security = owner(raw, record.symbol, None if undated_row else record.ex_date, "typed action", record.row,
                             record.ex_date)
            if security is not None:
                actions.setdefault(security, []).append(record)
                # an unevidenced revision must not remove the old record unseen (A3 §11)
                evidenced = record.revises and ac._dated(record) and record.announced < record.revises
                for d in {record.ex_date, record.revises if evidenced else None} - {None}:
                    typed.setdefault((security, d), []).append(record)

    for (symbol, purpose), r in undated_rows.items():
        found = quotes[symbol, purpose]
        rest = ac.unnamed(purpose, found) if found else None
        said = quoted_for[symbol, purpose]
        if len(placed_rows[symbol, purpose] - set(said)) > said.count(None):  # a company whose row no record is about
            rest = None
        once = min(Counter(t.part for t in found).values(), default=0)
        if (rest == "" or rest and ac.harmless(rest)) and once >= times[symbol, purpose]:
            continue
        among = row_owners[symbol, None, purpose] or lookup.holders(symbol) or {
            s for s, known in company_names.items() if s and ml.name_key(r["company"]) in known}
        if r["series"] not in SERIES:  # of a second security: the companies whose records name it
            among = {s for x, further in zip(cessation_records, parts) for p in further
                     if p.series == r["series"] and of_second((p.isin, p.series), symbol) for s in lookup.holders(x["security"])}
        problems += [Problem(Reason.UNDOCUMENTED_EVENT, f"row without an ex-date: {purpose}", symbol, security=s)
                     for s in sorted(among)]
    logged += undated

    cessations = {}
    with in_file("terms/cessations.jsonl"):
        for raw, further in zip(cessation_records, parts):
            if raw.get("kind") not in (*simulator.CONSIDERATION, "suspension"):
                problems.append(Problem(Reason.SCHEMA, f"unknown cessation kind: {raw}",
                                        paths=("terms/cessations.jsonl",)))
                continue
            if raw.get("kind") == "reduction" and "ratio" not in raw:  # an absent ratio must not read as zero
                doubt(Reason.MISSING_TERMS, "capital reduction without new shares per old share", raw.get("security"))
                continue
            if not isinstance(raw.get("basis_confirmed", ""), str):  # a bare true names no source
                problems.append(Problem(Reason.SCHEMA, f"basis_confirmed must name its source: {raw}",
                                        paths=("terms/cessations.jsonl",)))
                continue
            if (raw.get("kind") in ("swap", "reduction") and raw.get("cash_date")
                    and raw.get("cash_per_share") is None):  # read as no cash, it would be paid as 0
                doubt(Reason.MISSING_TERMS, "a cash date without its amount", raw.get("security"))
                continue
            if raw.get("kind") == "cancelled" and (raw.get("cash_per_share") or 0) > 0:  # A12, answer 6
                doubt(Reason.CONFLICTING_EVIDENCE, "cancelled without consideration, but it states cash", raw.get("security"))
                continue
            on = raw.get("suspended") or raw.get("effective")
            if not on or not raw.get("source"):
                doubt(Reason.MISSING_TERMS, "cessation record without a date or source", raw.get("security"))
                continue
            on = date.fromisoformat(on)
            security = owner(raw, raw["security"], min(on, window.end), "cessation record")
            if security is not None:
                cessations.setdefault(security, []).append(
                    _record(Cessation, {k: v for k, v in raw.items() if k != "isin"}, security=security, parts=further, legal=None))
            elif raw.get("acquirer"):
                resolve(raw["acquirer"], min(on, window.end), "acquirer")

    def placed():
        """The records dated as the simulator reads them (A10 §1 and §2): the scheme rows below look at these dates."""
        return simulator.placed(Market(sessions, rows, {}, {}, terminal, cessations)).cessations

    for security, dated in placed().items():  # the acquirer is whoever has the symbol when the swap takes effect
        for i, c in enumerate(dated):
            if not c.acquirer:
                continue
            on = c.effective or c.suspended  # who has the symbol on the effective session (A12, 3)
            on = min(simulator._session(sessions, on), window.end)
            if c.listing_date and c.listing_date > on:
                acquirer = as_listed(c.acquirer)
                if any(d <= c.effective for d in rows.get(acquirer, ())):  # it traded, so it is not the one that lists
                    problems.append(Problem(Reason.CONFLICTING_EVIDENCE, "another company, or the acquirer before its "
                                            "documented first listing, traded under the acquirer's symbol",
                                            [name for d, name in symbols[security].items() if d <= c.effective][-1],
                                            c.effective, security=security))
            else:
                # the symbol of a swap that moved may have changed hands since the legal date: no rule says which counts
                named = {lookup(c.acquirer, day) for day in (c.legal, on) if day} - {None}
                if len(named) > 1:
                    problems.append(Problem(Reason.CONFLICTING_EVIDENCE, "the acquirer's symbol names another company on "
                                            "the swap session than on the legal date", [*symbols[security].values()][-1], on,
                                            security=security))
                acquirer = min(named) if named else resolve(c.acquirer, on, "acquirer")
            cessations[security][i] = replace(cessations[security][i], acquirer=acquirer)
    cessations = placed()  # an unlisted acquirer's first close is known only now

    exported = {}  # (security, ex-date) -> {distinct PURPOSE: its first row}
    for r in mapped:
        if window.start <= r["ex_date"] <= window.end:
            exported.setdefault((r["security"], r["ex_date"]), {}).setdefault(r["purpose"], r)
    owners = {r["source"]: r["security"] for r in mapped if ac.COVERAGE[0] <= r["ex_date"] <= ac.COVERAGE[1]}
    dated = set()
    for r in export:  # a row nobody can place, or one outside the coverage under a reused symbol, may be of any holder
        among = lookup.holders(r["symbol"])
        who = owners.get(r["source"]) or ac.whose(r, among, company_names, lookup)
        if who:
            history.own(who, r["ex_date"], r["purpose"], r["source"])
            if ac.tells_face_value(r["purpose"]):
                dated.add((who, r["ex_date"]))
        for s in among if not who and ac.tells_face_value(r["purpose"]) else ():
            history.own(s, r["ex_date"], "split")  # without its values: they may be another company's
    # a change of face value that no export row dates: without both values, so a percentage needs a document (A5 §9)

    def shown(k):  # by an export row at most 60 days from the link
        return any(s == chains.security_of.get(k.new) and abs((d - k.effective).days) <= ac.MOVED_DAYS for s, d in dated)

    for s, on in [*((s, t.ex_date) for (s, _), found in typed.items() for t in found if t.kind in (ac.Kind.SPLIT, ac.Kind.REDUCTION)),
                  *((s, c.effective) for s, found in cessations.items() for c in found if c.kind == "reduction"),
                  *((chains.security_of.get(k.new), k.effective) for k in links
                    if k.source and k.continuing and k.kind in ("split", "consolidation", "face_value", "capital_reduction") and not shown(k))]:
        if on and (s, on) not in dated:
            history.own(s, on, "split")
    overrides, to_cessation, face_values, no_amount = [], [], [], []
    scheme_dates = {}
    times = ac.occurrences(mapped)
    for (security, ex_date), purposes in sorted(exported.items()):
        symbol = min(r["symbol"] for r in purposes.values())
        here = typed.get((security, ex_date), [])
        apart = [t for t in here if t.row not in purposes and (t.symbol, t.row) in undated_rows]  # of a row with ex-date "-"
        unquoted = [t for t in here if t.row not in purposes and t not in apart]
        text, payments, unreadable = {}, [], []  # text: distinct non-dividend reading -> its action

        def flag(reason, detail):
            problems.append(Problem(reason, detail, symbol, ex_date, security=security))

        pieces = []  # (PURPOSE, its row, the words read here, the typed records that quote them)
        for purpose, r in sorted(purposes.items()):
            quoted = [t for t in here if t.row == purpose]
            rest = ac.unnamed(purpose, quoted) if quoted else purpose
            if rest is None:
                flag(Reason.MISSING_TERMS, "typed record that quotes a compound or unreadable row and does not name its part, "
                     f"or leaves a text that cannot be read: {purpose}")
            if quoted:
                covered = "/".join(dict.fromkeys(t.part for t in quoted)) if rest else purpose
                pieces.append((purpose, r, covered, quoted))
            if rest:
                pieces.append((purpose, r, rest, []))
        partly = {purpose for purpose, _, _, quoted in pieces if quoted}
        for purpose, r, words, quoted in pieces:
            readings = reader.read_purpose(words)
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
                flag(Reason.NO_OPEN_WITHIN_5, "scheme row on a name that does not keep trading and has no consideration record")
            if readings and _ledger_reduction(cessations.get(security, []), ex_date):
                to_cessation += [{"symbol": r["symbol"], "ex_date": ex_date.isoformat(), "row": purpose}
                                 for x in readings if x.kind is ac.Kind.REDUCTION]
                readings = [x for x in readings if x.kind is not ac.Kind.REDUCTION]  # booked from the ledger
                if not readings:
                    continue
            mine = []
            for x in readings or ():
                action, log = ac.text_action(x, r, history, spans)
                if purpose in partly:
                    action = replace(action, part=words)
                # on a name that keeps trading, the factor waits for the trade that shows it; a later record
                # must not decide which earlier dates see it
                mine.append((x, replace(action, if_trading=True) if trades and x.scheme else action))
                if log:
                    face_values.append(log)
            mine = ac.linked_reduction(mine)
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
            flag(Reason.UNREADABLE_PURPOSE, f"type not readable: {'; '.join(unreadable)}")
        need, have = Counter(x.kind for x in records), Counter(t.kind for t in unquoted)
        detail = (f"export rows name {sorted(k.value for k in need.elements())}, typed records "
                  f"{sorted(k.value for k in have.elements())}: {'; '.join(sorted(purposes))}")
        if records and set(have) - set(need):
            flag(Reason.ACTION_TYPE_MISMATCH, detail)
        if any(0 < have[k] < need[k] for k in need):
            flag(Reason.MISSING_TERMS, detail)
        if any(t.kind in need for t in apart):  # one event or two? a record that quotes the dated row settles it
            flag(Reason.MISSING_TERMS, f"a record for a row without an ex-date beside a dated row of its type: {detail}")
        if clash and not have[ac.Kind.DIVIDEND]:
            flag(Reason.UNRESOLVED_RECORDS, f"document needed: {clash}")
            records = [a for a in records if a.kind is not ac.Kind.DIVIDEND]
        actions.setdefault(security, []).extend(a for a in records if not have[a.kind])

    confirmed = {}
    with in_file("terms/confirmations.jsonl"):
        for raw in confirmations:
            day = date.fromisoformat(raw["ex_date"])
            security = owner(raw, raw["symbol"], day, "confirmation")
            if not raw.get("source"):
                doubt(Reason.MISSING_TERMS, "confirmation without a source", raw["symbol"], day)
            elif security is not None:
                confirmed.setdefault(security, set()).add((day, raw["flag"]))

    reviews = {}
    with in_file("terms/reviews.jsonl"):
        for raw in reviewed:
            day = date.fromisoformat(raw["date"])
            security = owner(raw, raw["symbol"], day, "review")
            if raw["result"] != "no_missing_action" or _sourced_review(raw):
                reviews[(security, day)] = raw["result"]

    for ym, rank in rank_dates.items():
        # read_zip holds the month, so a date after the rank date has no session in between
        if (rank - lists[ym].as_of).days > 5 and lists[ym].as_of != APRIL_2013_LIST:
            raise _abort(Reason.LIST_SCHEMA, f"list dated {lists[ym].as_of}, more than 5 days before {rank}")
    redeemed = {(p.isin, p.series): x.paid for found in parts for p in found for x in p.payments if x.type == "redemption"}
    for key in sorted(seconds):  # its dividends, and every date its share count changes or may change (A11, 13 and 15)
        company = chains.security_of.get(key[0])
        dates, dividends, repaid = part_events[key], part_dividends[key], set()
        typed_here = [t for (who, _), found in typed.items() if who == company for t in found]
        quoted = {k: list(v) for k, v in part_quoted.items()}
        for t in typed_here:
            quoted.setdefault((t.symbol, t.ex_date, t.row), []).append(t)
        dates |= {t.ex_date for t in typed_here if t.kind not in (ac.Kind.DIVIDEND, ac.Kind.NO_EFFECT)}
        dates |= {c.effective for c in cessations.get(company, ()) if c.kind == "reduction"}
        for t in typed_here:
            if t.kind is ac.Kind.DIVIDEND:
                dividends.setdefault(t.ex_date, []).append(t.amount)
        for r in {(r["symbol"], r["ex_date"], r["purpose"]): r for r in second_rows + export
                  if same_series(r["series"], key[1]) and of_second(key, r["symbol"])}.values():
            rest = r["purpose"]
            if records := quoted.get((r["symbol"], r["ex_date"], rest)):
                rest = ac.unnamed(rest, records)
                if rest is None:  # which part the record covers is not known (A12, 8)
                    dates.add(r["ex_date"])
                if not rest:
                    continue
            readings, words = reader.read_purpose(rest), rest.lower()
            for x in readings or ():
                if x.kind is ac.Kind.DIVIDEND:
                    amount = x.amount
                    if amount is None and x.percent is not None and re.fullmatch(r"\d+(\.\d+)?", r["face_value"]):
                        amount = x.percent / 100 * float(r["face_value"])
                    dividends.setdefault(r["ex_date"], []).append(amount)
            if readings is None and re.fullmatch(r"redemption( of (?!.*\bpart)[a-z ]*shares?)?", words):
                repaid.add(r["ex_date"])
                continue
            harmless = readings is not None and (  # interest is a payment the rules do not name
                {x.kind for x in readings} <= {ac.Kind.DIVIDEND, ac.Kind.NO_EFFECT} and "interest" not in words)
            if not harmless:
                dates.add(r["ex_date"])
        if len(repaid) > 1 or any(d > redeemed.get(key, date.min) for d in repaid):  # not the one the record has
            dates |= repaid
        dates |= {k.effective for k in links
                  if k.source and k.kind in idn.CAPITAL_EVENTS and not k.count_unchanged and key[0] in (k.old, k.new)}
    logged += [r for r in second_rows if not any(r["series"] == k[1] and of_second(k, r["symbol"]) for k in seconds)]

    part_company = {k: chains.security_of[k[0]] for k in seconds if k[0] in chains.security_of}
    part_issuers = {k: {s for isin, s in chains.security_of.items() if isin[:7] == k[0][:7]}  # an ISIN starts with it
                    | {s for symbol in part_symbols.get(k, ()) for s in lookup.by_symbol.get(symbol, ())} for k in seconds}
    open_cases = {}
    for c in cases:
        # everyone the symbol can mean, on that date or since, so that no case is lost
        found = {lookup(c["security"], sessions[-1])} | lookup.holders(c["security"])
        if c["from"]:
            found.add(lookup(c["security"], c["from"]))
        if found == {None}:
            problems.append(Problem(Reason.UNMATCHED_ACTION_ROW, "open case matches no security", c["security"], c["from"]))
        for security in sorted(found - {None}):
            open_cases.setdefault(security, []).append(OpenCase(c["event"], c["missing"], c["from"], c["source"]))

    link_dates = {}  # share-count events known only from an ISIN change (A12, 12)
    for k in links:
        if not (k.source and k.continuing and k.kind in idn.CAPITAL_EVENTS) or k.count_unchanged:
            continue
        s = chains.security_of.get(k.new)
        known = [a.ex_date for a in actions.get(s, ()) if a.kind.value in (*ac.SHARE_BASIS, k.kind) and a.ex_date]
        known += [c.effective for c in cessations.get(s, ()) if c.kind == "reduction" and c.effective]
        if not any(abs((d - k.effective).days) <= ac.MOVED_DAYS for d in [*known, *scheme_dates.get(s, ())]):
            link_dates.setdefault(s, set()).add(k.effective)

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
                  scheme_dates, part_closes, part_dividends, part_events, part_company, part_issuers, open_cases,
                  link_dates, broken_names, list(only_bz.values()))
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
