from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


def build_sessions(file_days, holidays, start, end):
    raise NotImplementedError


def check_coverage(closes, sessions, explained):
    raise NotImplementedError


