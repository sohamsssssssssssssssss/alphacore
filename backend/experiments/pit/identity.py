"""ISIN chains, symbol changes and the exclusion map (PIT Amendment 2 §6)."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime

from .aborts import Problem, Reason

CAPITAL_EVENTS = frozenset({"split", "consolidation", "face_value", "capital_reduction", "bonus", "rights", "scheme",
                            "demerger"})
OMITTED_SYMBOLS = frozenset({"TATAMTRDVR"})
FORMATION_START = date(2012, 4, 1)


@dataclass(frozen=True)
class Chains:
    security_of: dict   # ISIN -> security id (the chain's first observed ISIN)
    problems: list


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
    count_unchanged: str = ""  # the official document that says the share count did not change (Amendment 12, 12)


def read_symbol_changes(text):
    out = []
    for cells in list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))[1:]:
        if len(cells) < 4 and any(c.strip() for c in cells):
            raise ValueError(f"short symbol change row: {cells}")
        if len(cells) >= 4:
            out.append(SymbolChange(cells[1].strip(), cells[2].strip(),
                                    datetime.strptime(cells[3].strip(), "%d-%b-%Y").date()))
    return out


class SymbolChanges(list):
    """The change list, indexed by old symbol so that lookups over a full archive stay fast."""

    def __init__(self, changes=()):
        super().__init__(changes)
        self.by_old, self.by_new = {}, {}
        for c in self:
            self.by_old.setdefault(c.old, []).append(c)
            self.by_new.setdefault(c.new, []).append(c)


def canonical(symbol, on, changes):
    """
    Latest symbol of the security that traded as `symbol` on `on`; `SYMBOL~date` if another security takes
    that symbol over on that later date, so a later change never merges two holders (protocol §2).
    """
    while True:
        out = changes.by_old.get(symbol, ()) if isinstance(changes, SymbolChanges) else changes
        into = changes.by_new.get(symbol, ()) if isinstance(changes, SymbolChanges) else changes
        later = [c for c in out if c.old == symbol and c.effective > on]
        taken = [c.effective for c in into if c.new == symbol and c.effective > on]
        first = min(later, key=lambda c: c.effective) if later else None
        if taken and (first is None or min(taken) < first.effective):  # someone else has the name before it moves
            return f"{symbol}~{min(taken)}"
        if first is None:
            return symbol
        symbol, on = first.new, first.effective


def resolve_key(symbol, on, changes, has_holder):
    """
    The key to look `symbol` up under on `on`. has_holder(key): did anyone trade under it by then? If not,
    `symbol` is a later name of the security, so look past the takeover that gave it the name.
    """
    key = canonical(symbol, on, changes)
    while "~" in key and not has_holder(key):
        name, takeover = key.split("~")
        key = canonical(name, date.fromisoformat(takeover), changes)
    return key


def untagged(key):
    """The symbol of a canonical key, whichever holder of it was meant."""
    return key.split("~")[0]


def build_chains(observations, changes, links):
    """
    observations: (date, symbol, isin) from EQ/BE rows. ISINs are joined only by a sourced link
    record, never by ex-date: saved files show the new ISIN appearing after the ex-date.
    """
    observations = sorted(observations)
    documented = [k for k in links if k.source and k.kind in CAPITAL_EVENTS]
    continuing = [k for k in documented if k.continuing]
    successors_documented = {(k.old, k.new) for k in documented if not k.continuing}
    predecessors = {}
    for k in continuing:
        predecessors.setdefault(k.new, set()).add(k.old)
    # two predecessors, one successor: neither history carries over (A3 §9)
    merged = {(k.old, k.new) for k in continuing if len(predecessors[k.new]) > 1}
    successors_documented |= merged
    problems = []
    name_of = {}
    for day, symbol, isin in observations:
        name_of.setdefault(isin, (symbol, day))

    parent = {}

    def find(isin):
        while parent.get(isin, isin) != isin:
            isin = parent[isin]
        return isin

    successors = {}
    for k in continuing:
        successors.setdefault(k.old, set()).add(k.new)
    for k in sorted(continuing, key=lambda k: k.effective):
        if (k.old, k.new) not in merged:
            parent[find(k.new)] = find(k.old)
    for isin, others in successors.items():
        if len(others) > 1:
            symbol = name_of.get(isin, (isin, None))[0]
            # undated: the chain shapes every date of this security's history
            problems.append(Problem(Reason.MULTIPLE_SUCCESSORS, f"{isin} has two successors: {sorted(others)}",
                                    symbol, security=find(isin)))

    last = {}
    for day, symbol, isin in observations:
        key = canonical(symbol, day, changes)
        prev = last.get(key)
        if prev and prev != isin and find(prev) != find(isin) and (prev, isin) not in successors_documented:
            problems.append(Problem(Reason.UNEXPLAINED_ISIN_CHANGE, f"{prev} -> {isin}", symbol, day,
                                    security=find(prev)))
        last[key] = isin
    linked = {isin for k in continuing for isin in (k.old, k.new)}
    return Chains({isin: find(isin) for isin in set(name_of) | linked}, problems)


def excluded_securities(observations, chains, changes, names):
    # the names are today's symbols: they mean the latest holder
    targets = {untagged(canonical(n, FORMATION_START, changes)) for n in names}
    return {chains.security_of[isin] for day, symbol, isin in observations
            if canonical(symbol, day, changes) in targets}


def arm_securities(member_securities, excluded, observations, chains):
    omitted = {chains.security_of[isin] for _, symbol, isin in observations if symbol in OMITTED_SYMBOLS}
    return set(member_securities) - set(excluded) - omitted


def security_for(symbol, on, observations, chains, changes):
    """
    The security trading as `symbol` (dated, or a later name of it) at the latest observation on or
    before `on`. None if unmatched or if two securities qualify.
    """
    seen = [(day, canonical(s, day, changes), isin) for day, s, isin in observations if day <= on]
    key = resolve_key(symbol, on, changes, {k for _, k, _ in seen}.__contains__)
    hits = [(day, chains.security_of[isin]) for day, k, isin in seen if k == key]
    if not hits:
        return None
    latest = max(day for day, _ in hits)
    found = {security for day, security in hits if day == latest}
    return found.pop() if len(found) == 1 else None


def members(symbols, as_of, observations, chains, changes):
    """Map a list's symbols to securities."""
    found, problems = set(), []
    for symbol in sorted(symbols):
        security = security_for(symbol, as_of, observations, chains, changes)
        if security is None:
            problems.append(Problem(Reason.UNMATCHED_SYMBOL, "unmatched or ambiguous at list date", symbol, as_of))
        else:
            found.add(security)
    return found, problems


def frozen_differences(frozen_symbols, arm_symbols):
    frozen, arm = set(frozen_symbols), set(arm_symbols)
    return {"only_in_frozen_list": sorted(frozen - arm), "only_in_arm": sorted(arm - frozen)}


