from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


@dataclass(frozen=True)
class Row:
    symbol: str
    series: str
    open: float
    close: float
    prevclose: float
    qty: float
    isin: str


def parse_bhavcopy(data, day):
    raise NotImplementedError


def valid_observation(row):
    raise NotImplementedError


def valid_execution(row):
    raise NotImplementedError


def select_rows(rows, day, security_of):
    raise NotImplementedError


