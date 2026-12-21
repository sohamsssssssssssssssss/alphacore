from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


@dataclass(frozen=True)
class Event:
    effective: date   # ex-date, or the delayed-open date
    f: float          # price factor (all kinds)
    g: float          # share-basis factor; 1.0 for holding-only events


def total_return(rows, events, as_of):
    raise NotImplementedError


def prior_close(rows, events, sessions, ex_date):
    raise NotImplementedError


def holding_after(shares, events, after, through):
    raise NotImplementedError


def inr_adv(rows, sessions, day):
    raise NotImplementedError


def impact_adv(rows, sessions, events, rank_day, exec_day, held=False):
    raise NotImplementedError


def passes_raw_checks(rows, sessions, day):
    raise NotImplementedError


