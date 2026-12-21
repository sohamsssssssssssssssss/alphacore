from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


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
    AMBIGUOUS_RULE = "AMBIGUOUS_RULE"


@dataclass(frozen=True)
class Problem:
    reason: Reason
    detail: str
    symbol: str | None = None
    on: date | None = None


class PitError(Exception):
    """One security's problem; the caller collects it and gate() decides."""

    def __init__(self, problem):
        super().__init__(f"{problem.reason.value}: {problem.detail}")
        self.problem = problem


class PitAbort(Exception):
    def __init__(self, problems, listed=()):
        super().__init__("; ".join(f"{p.reason.value}: {p.detail}" for p in problems))
        self.problems, self.listed = list(problems), list(listed)


class Scope:
    def add(self, symbols, start, end):
        raise NotImplementedError


def gate(problems, scope):
    raise NotImplementedError


def render_abort_md(aborting, listed):
    raise NotImplementedError


