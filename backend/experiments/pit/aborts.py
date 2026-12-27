"""Typed abort reasons and the scope gate (PIT Amendment 2, 'Scope of per-security aborts')."""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


class Reason(str, Enum):
    SCHEMA = "SCHEMA"
    MISSING_FILE = "MISSING_FILE"
    LOW_COVERAGE = "LOW_COVERAGE"
    LIST_MISSING = "LIST_MISSING"
    LIST_UNREADABLE = "LIST_UNREADABLE"
    LIST_SCHEMA = "LIST_SCHEMA"
    LIST_ROW_COUNT = "LIST_ROW_COUNT"
    ACTION_COVERAGE = "ACTION_COVERAGE"
    DUPLICATE_ROW = "DUPLICATE_ROW"
    UNEXPLAINED_ISIN_CHANGE = "UNEXPLAINED_ISIN_CHANGE"
    MULTIPLE_SUCCESSORS = "MULTIPLE_SUCCESSORS"
    UNMATCHED_SYMBOL = "UNMATCHED_SYMBOL"
    UNMATCHED_ACTION_ROW = "UNMATCHED_ACTION_ROW"
    UNRESOLVED_RECORDS = "UNRESOLVED_RECORDS"
    UNDOCUMENTED_EVENT = "UNDOCUMENTED_EVENT"
    NO_OPEN_WITHIN_5 = "NO_OPEN_WITHIN_5"
    MISSING_TERMS = "MISSING_TERMS"
    UNCLEAR_SHARE_COUNT = "UNCLEAR_SHARE_COUNT"
    DIVIDEND_GE_PRICE = "DIVIDEND_GE_PRICE"
    UNSUPPORTED_EVENT = "UNSUPPORTED_EVENT"
    SAME_DAY_BASIS = "SAME_DAY_BASIS"
    SAME_DAY_ORDER = "SAME_DAY_ORDER"
    PREVCLOSE_MISMATCH = "PREVCLOSE_MISMATCH"
    UNMATCHED_FACTOR = "UNMATCHED_FACTOR"
    DIRECTION = "DIRECTION"
    MISSING_ACTION = "MISSING_ACTION"
    MISSING_ACTION_UNCHECKED = "MISSING_ACTION_UNCHECKED"
    TWO_ISINS = "TWO_ISINS"
    SHARED_SYMBOL = "SHARED_SYMBOL"
    NO_VALID_OPEN = "NO_VALID_OPEN"
    MOVED_EX_DATE = "MOVED_EX_DATE"
    CHECKSUM = "CHECKSUM"
    CARRY_UNDOCUMENTED = "CARRY_UNDOCUMENTED"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    NO_ADV = "NO_ADV"
    TOO_FEW_ELIGIBLE = "TOO_FEW_ELIGIBLE"
    NEVER_STARTS = "NEVER_STARTS"
    INVESTED_GATE = "INVESTED_GATE"
    LOCKED_ABOVE_TARGET = "LOCKED_ABOVE_TARGET"
    NO_ACQUIRER_CLOSE = "NO_ACQUIRER_CLOSE"
    ACTION_TYPE_MISMATCH = "ACTION_TYPE_MISMATCH"
    UNREADABLE_PURPOSE = "UNREADABLE_PURPOSE"
    REVIEW_UNCONFIRMED = "REVIEW_UNCONFIRMED"
    EFFECTIVE_ON_EXECUTION = "EFFECTIVE_ON_EXECUTION"
    OPEN_CASE = "OPEN_CASE"


@dataclass(frozen=True)
class Problem:
    reason: Reason
    detail: str
    symbol: str | None = None
    on: date | None = None
    # what CASES may add (Amendment 9 §1): archive paths, and where a program error was raised
    paths: tuple = field(default=(), compare=False)
    where: str | None = field(default=None, compare=False)
    case: tuple = field(default=(), compare=False)  # (event, missing fact) of an open case (Amendment 10 §6)
    security: str | None = None  # the company it was found on, whatever symbol it is shown under (Amendment 12, 4)


def raised_at(exc):
    """'Type at repo/file.py:line' of the deepest repository frame. No message and no value."""
    frame, found = exc.__traceback__, "?"
    while frame:
        path = Path(frame.tb_frame.f_code.co_filename).resolve()
        if path.is_relative_to(REPO) and "site-packages" not in path.parts:
            found = f"{path.relative_to(REPO).as_posix()}:{frame.tb_lineno}"
        frame = frame.tb_next
    return f"{type(exc).__name__} at {found}"


class PitError(Exception):
    """One security's problem; the caller collects it and gate() decides."""

    def __init__(self, problem):
        super().__init__(f"{problem.reason.value}: {problem.detail}")
        self.problem = problem


class PitAbort(Exception):
    def __init__(self, problems, listed=()):
        super().__init__("; ".join(f"{p.reason.value}: {p.detail}" for p in problems))
        self.problems, self.listed = list(problems), list(listed)


# never filtered by scope; an unmatched action row is raised only when it names a listed security (A3 §10)
FILE_LEVEL = frozenset({Reason.UNMATCHED_ACTION_ROW, Reason.SCHEMA, Reason.MISSING_FILE, Reason.LOW_COVERAGE, Reason.LIST_MISSING,
                        Reason.LIST_UNREADABLE, Reason.LIST_SCHEMA, Reason.LIST_ROW_COUNT, Reason.ACTION_COVERAGE})


class Scope:
    """
    Symbols and the date ranges whose data their calculations use (raw checks or holdings). Every name
    is reduced to its latest symbol, so a problem under an old or a later name still matches.
    """

    def __init__(self, symbol_changes, sessions=()):
        self.changes, self.intervals, self.sessions = list(symbol_changes), {}, sessions
        self.ids = {}  # the same date ranges by security
        self.undated = set()  # symbols in scope whose undated problems may be read as an earlier holder's

    def _key(self, symbol, on):
        from .identity import FORMATION_START, canonical, untagged  # identity imports this module

        # every holder of a symbol counts: a filter that can only widen never drops a held name's problem
        return untagged(canonical(symbol, on or FORMATION_START, self.changes))

    def add(self, symbols, start, end, on=None):
        """on: a day on which the symbols are the security's own, if `start` may be before it had them."""
        for symbol in symbols:
            self.intervals.setdefault(self._key(symbol, on or start), []).append((start, end))

    def add_id(self, security, start, end):
        self.ids.setdefault(security, []).append((start, end))

    def __call__(self, symbol, on=None, security=None):
        by_id = self._within(self.ids.get(security, []), on)
        if by_id or symbol is None:
            return by_id
        return self._within(self.intervals.get(self._key(symbol, on), []), on) or (on is None and symbol in self.undated)

    def _within(self, spans, on):
        if on is None:
            return bool(spans)
        # a date on a closed day takes effect on the next session (A9 §7)
        i = bisect_left(self.sessions, on)
        takes = self.sessions[i] if i < len(self.sessions) else on
        return any(start <= takes and on <= end for start, end in spans)


def gate(problems, scope):
    """Raise PitAbort for file-level or in-scope problems; otherwise return the out-of-scope ones."""
    stop, listed = [], []
    for p in problems:
        # fail closed: a problem nobody attributed to a security cannot be shown to be out of scope
        unscoped = p.reason in FILE_LEVEL or p.symbol is None
        (stop if unscoped or scope(p.symbol, p.on, *[p.security] * bool(p.security)) else listed).append(p)
    if stop:
        raise PitAbort(stop, listed)
    return listed


def render_abort_md(aborting, listed):
    """ABORT.md content. Takes only Problems, so no performance figure can reach it."""
    def table(problems):
        rows = [f"| {p.reason.value} | {p.symbol or '-'} | {p.on.isoformat() if p.on else '-'} | {p.detail} |"
                for p in problems]
        return "\n".join(["| Reason | Security | Date | Detail |", "|---|---|---|---|", *rows])

    return ("# Registry #17 run aborted\n\nNo performance statistic is reported.\n\n"
            f"## Aborting problems\n\n{table(aborting)}\n\n## Out of scope (listed, not aborting)\n\n{table(listed)}\n")


