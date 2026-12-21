from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


@dataclass(frozen=True)
class MonthlyList:
    as_of: date
    symbols: frozenset


@dataclass(frozen=True)
class Notice:
    effective: date
    notice_date: date
    added: frozenset
    removed: frozenset
    source: str


def parse_csv(text):
    raise NotImplementedError


def parse_pdf_lines(lines):
    raise NotImplementedError


def read_zip(path, year, month):
    raise NotImplementedError


def change_log(prev, cur, symbol_changes, notices):
    raise NotImplementedError


