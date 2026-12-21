from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


@dataclass(frozen=True)
class SymbolChange:
    old: str
    new: str
    effective: date


@dataclass(frozen=True)
class IsinLink:
    old: str
    new: str
    effective: date
    kind: str
    source: str
    continuing: bool = True


def read_symbol_changes(text):
    raise NotImplementedError


def canonical(symbol, on, changes):
    raise NotImplementedError


def build_chains(observations, changes, links):
    raise NotImplementedError


def excluded_securities(observations, chains, changes, names):
    raise NotImplementedError


def arm_securities(member_securities, excluded, observations, chains):
    raise NotImplementedError


def members(symbols, as_of, observations, chains, changes):
    raise NotImplementedError


def frozen_differences(frozen_symbols, arm_symbols):
    raise NotImplementedError


