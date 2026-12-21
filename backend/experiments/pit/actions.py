from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


class Kind(str, Enum):
    SPLIT = "split"                    # also consolidation (paid-up capital unchanged)
    BONUS = "bonus"
    RIGHTS = "rights"
    DIVIDEND = "dividend"
    DEMERGER = "demerger"              # or a scheme distributing value
    REDUCTION = "capital_reduction"
    NO_EFFECT = "no_effect_scheme"
    DISTRIBUTION_IN_KIND = "distribution_in_kind"
    UNCLASSIFIED = "unclassified"


@dataclass(frozen=True)
class Action:
    """Typed, sourced terms. Nothing here is guessed from free-text PURPOSE."""
    symbol: str
    kind: Kind
    ex_date: date | None
    source: str
    old_shares: float | None = None
    new_shares: float | None = None
    a: float | None = None
    b: float | None = None
    issue_price: float | None = None
    premium: float | None = None
    face_value: float | None = None
    face_value_source: str | None = None
    partly_paid: bool = False
    amount: float | None = None
    percent: float | None = None
    currency_stated: bool = True
    announcement: str | None = None
    basis: str | None = None           # "pre" or "post": share basis of a same-day dividend
    order: int | None = None           # documented order of same-day events
    component: str = ""                # separates e.g. interim from special
    announced: date | None = None
    established_by: str | None = None  # "circular" or "bc"


def factor(action, p, open_price=None):
    raise NotImplementedError


def combine(actions, p, open_price=None):
    raise NotImplementedError


def resolve_records(records):
    raise NotImplementedError


def cross_check(prevclose, p, f, open_price, share_f=None, weekend_between=False):
    raise NotImplementedError


def missing_action_check(open_price, f, p, held, review):
    raise NotImplementedError


def demerger_open(ex_date, sessions, rows):
    raise NotImplementedError


def read_action_export(text):
    raise NotImplementedError


def map_action_rows(rows, security_of):
    raise NotImplementedError


def check_action_coverage(years):
    raise NotImplementedError


