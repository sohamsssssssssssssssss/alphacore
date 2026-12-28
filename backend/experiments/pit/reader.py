"""
Terms read from an export PURPOSE (PIT Amendment 5 §4). Text only, deterministic. A text is read only if every
word and number in it is accounted for; anything left over makes the whole row unreadable.
"""
from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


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
class Reading:
    kind: Kind
    component: str = ""                # dividend type: interim, final, special or unstated
    amount: float | None = None        # rupees per share
    percent: float | None = None
    old_shares: float | None = None    # split: new face value
    new_shares: float | None = None    # split: old face value
    a: float | None = None
    b: float | None = None
    issue_price: float | None = None
    premium: float | None = None
    at_par: bool = False
    scheme: bool = False               # a scheme of arrangement or amalgamation row (§1)
    par_value: float | None = None     # a stated "at par Rs X", checked against the dated face value (A5 §9)
    face_from: float | None = None     # a capital reduction's face values (A5 §18)
    face_to: float | None = None


# general normalisation: (pattern, replacement), applied in order to the lower-cased text
_FIXES = [(re.compile(p), r) for p, r in (
    (r"\s+", " "),
    (r"\(+[^()]*\b(?:revised|updated) ?\)+", " "),
    (r"/ ?-", " "),
    (r"/(?= ?per\b)", " "),
    (r"\b(?:divdend|dividned|divided|dividiend|divividend|ividend)\b", "dividend"),
    (r"\bspecia ldividend\b", "special dividend"),
    (r"(?<=interim)(?=dividend)|(?<=meeting)(?=dividend)|(?<=annual)(?=general)|(?<=general)(?=meeting)", " "),
    (r"\bfianl\b", "final"),
    (r"\b(?:inteim|inerim|interm|inetrim)\b", "interim"),
    (r"\bsplecial\b", "special"),
    (r"\b(?:annaul|annnual|annua|anual|annul|annula)\b", "annual"),
    (r"\b(?:genral|genaral|geeneral|genereral)\b", "general"),
    (r"\b(?:meetin|meetng|meeing)\b", "meeting"),
    (r"\barangement\b", "arrangement"),
    (r"\bsheme\b", "scheme"),
    (r"\bfv splt frm\b", "face value split from"),
    (r"\bvalus\b", "value"),
    (r"\b(?:sahre|hsare|hare|shar|shre)\b", "share"),
    (r"\bpe r\b|\bpr(?= sh\b)", "per"),
    (r"\bextra- ?ordinary\b", "extra ordinary"),
    (r"\s+", " "),
)]

_N = r"\d+(?:\.\d+)?"
_CUR = r"(?:rs|re)(?![a-z])\.?:?"
_UNIT = r"(?: ?per\b)?(?: ?(?:(?:equity|ordinary|eq) )?(?:share|sh)\b)?"
_QUALIFIER = (r"(?:(?:first|second|third|fourth|1st|2nd|3rd|4th|ii|iii|iv|final|interim|int|special|spl|one[ -]?time|"
              r"anniversary celebration|anniversary|[a-z]+ jubilee|interest) )")
_DIVIDEND = re.compile(
    rf"(?P<q>{_QUALIFIER}*)(?:dividend|div)\b(?: of\b)?"
    rf"(?:[ \-:@�]*(?P<q2>(?:final|interim|special)\b))?"
    rf"(?:[ \-:@�]*(?P<cur>(?:{_CUR}[ \-]*)+)?(?P<amount>{_N}|(?<![\d.])\.\d+)(?P<percent> ?%)?"
    rf"(?P<unit>{_UNIT})"
    rf"(?P<special> ?\(special dividend\))?(?: ?\({_N} ?%\))?"
    rf"(?: ?\(including special dividend of {_CUR} ?{_N}{_UNIT}\))?)?")
_SPECIAL = re.compile(rf"special (?P<cur>{_CUR}) ?(?P<amount>{_N})(?P<unit>{_UNIT})")  # "... + special re 0.20"

_FV = rf"{_CUR} ?({_N})(?: ?per\b)?(?: share\b)?(?: each\b)?"
_SPLIT = re.compile(rf"(?:face value split|split|sub[- ]?division|consolidation(?: of (?:equity )?shares)?)(?: \(sub[- ]division\))?"
                    rf"(?:[ :\-]*(?:from )?{_FV} to {_FV})?")
_REDUCTION = re.compile(rf"(?:capital reduction|reduction of capital)(?: {_FV} to {_FV})?")
_BONUS = re.compile(r"bonus(?: issue)?(?:[ \-]*(\d+) ?: ?(\d+))?")
_RIGHTS = re.compile(rf"rights?(?: issue)?[ \-]*(\d+) ?: ?(\d+)(?:(?: ?@ ?| at )"
                     rf"(?:(?P<prem>prem(?:ium)?(?: of)?)|(?P<par>par)|(?P<price>price))"
                     rf"(?: ?{_CUR} ?(?P<value>{_N})(?: per)?(?: (?:equity )?share\b)?)?)?")
_PAID = rf"\d+ ?: ?\d+ (?:fully|partly) paid(?: up shares)?(?: ?@ ?premium {_CUR} ?{_N}(?: per share)?)?"
_PART_PAID = re.compile(rf"rights?[ \-]*{_PAID}(?: ?/ ?{_PAID})*")  # read only if a part is partly paid

_DEMERGER = re.compile(r"(?:scheme of arrangement(?: cum)?[ \-]*)?(?:scheme of )?de-?merger\b")
_SCHEME = re.compile(
    r"(?:composite )?(?:scheme of )?(?:arrangement|amalgamation)\b"
    r"(?:[ \-]*(?:bonus debentures \d+ ?: ?\d+|issue of bonus debentures|bonus[ \-]*\d+ debentures? for \d+ equity "
    r"shares? held|to ascertain eligible members to provide option to opt for ncd in place of equity shares))?")
_IN_KIND = re.compile(r"bonus (?:preference shares|debentures)\b(?: \d+ ?: ?\d+)?|\d+ ccds? for every \d+ equity shares|"
                      r"for distribution of [a-z ]+ shares to the shareholders of [a-z ]+")
_MEETING = re.compile(r"(?:adjourned )?(?:annual|extra ordinary|extraordinary) general meeting(?:\b|(?=agm\b))|agm\b|egm\b")
_NOTHING = re.compile(r"interest payment|(?:annual )?book closure|annual closure|buy[ -]?back(?: of shares?)?(?: ?- ?tender offer)?|"
                      r"e-voting|change in (?:registrar(?: and transfer agent)?|rd|record date)\b|record date change")
_SEPARATOR = re.compile(r" ?(?P<mark>/|&|\+|,|\band\b|\bplus\b)? ?")


def numbers(text):
    return re.findall(_N, text)


_EVENT_WORDS = (r"div", r"bonus", r"spli?t|sub-?division|consolidat", r"right", r"scheme|sheme|ar+ang|amalgamat",
                r"de-?merger", r"reduction", r"debenture|preference|distribution|ccd", r"partly")


def _events(text):
    return [bool(re.search(p, text.lower())) for p in _EVENT_WORDS]


def _repaired(text):
    """The only number repairs a table entry may make (A5 §13)."""
    text = re.sub(r"(?<=\d)\.\.(?=\d)|(?<=\d) \.(?=\d)", ".", text)
    return text.replace("9purpose Revised)", "(Purpose Revised)")


def load_table(path):
    """{exact PURPOSE: corrected text}. An entry that could change an amount, ratio or event type is refused."""
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    if rows[0] != ["purpose", "corrected"]:
        raise ValueError("reading table header")
    out = dict(rows[1:])
    for original, corrected in out.items():
        if numbers(_repaired(original)) != numbers(corrected) or _events(original) != _events(corrected):
            raise ValueError(f"reading table changes more than spelling: {original!r}")
    return out


TABLE_PATH = Path(__file__).with_name("reading_table.csv")
TABLE = load_table(TABLE_PATH)
TABLE_SHA256 = hashlib.sha256(TABLE_PATH.read_bytes()).hexdigest()


def normalise(purpose, table=TABLE):
    text = table.get(purpose, purpose).lower()
    for pattern, replacement in _FIXES:
        text = pattern.sub(replacement, text)
    return text.strip(" .")


def _dividend(m, per_share):
    """A Reading, or None if a bare number cannot be shown to be rupees."""
    groups = m.groupdict()
    words = f"{groups.get('q') or ''} {groups.get('q2') or ''}".split() if "q" in groups else ["special"]
    component = ("special" if {"special", "spl"} & set(words) or re.search(r"anniversary|jubilee|one[ -]?time",
                                                                           groups.get("q") or "") or groups.get("special") and not
                 {"interim", "int", "final"} & set(words) else
                 "interim" if {"interim", "int"} & set(words) else "final" if "final" in words else "")
    value = m["amount"] and float(m["amount"])
    if value is None:
        return Reading(Kind.DIVIDEND, component)
    if groups.get("percent"):
        return Reading(Kind.DIVIDEND, component, percent=value)
    if not m["cur"] and not per_share:
        return None
    return Reading(Kind.DIVIDEND, component, amount=value)


def _segment(text, at, per_share, after_dividend):
    """(Reading or None for no effect, end), or None if nothing accounts for the text at `at`."""
    if (m := _PART_PAID.match(text, at)) and "partly" in m[0]:
        return Reading(Kind.DISTRIBUTION_IN_KIND), m.end()
    if m := _DEMERGER.match(text, at):
        return Reading(Kind.DEMERGER), m.end()
    if m := _SCHEME.match(text, at):
        return Reading(Kind.DISTRIBUTION_IN_KIND, scheme=True), m.end()
    if m := _IN_KIND.match(text, at):
        return Reading(Kind.DISTRIBUTION_IN_KIND), m.end()
    if m := _DIVIDEND.match(text, at) or (after_dividend and _SPECIAL.match(text, at)):
        reading = _dividend(m, per_share)
        return reading and (reading, m.end())
    if m := _RIGHTS.match(text, at):
        value = m["value"] and float(m["value"])
        if (m["prem"] or m["price"]) and value is None:
            return None
        return Reading(Kind.RIGHTS, a=float(m[1]), b=float(m[2]), premium=value if m["prem"] else None,
                       issue_price=value if m["price"] else None, at_par=bool(m["par"]),
                       par_value=value if m["par"] else None), m.end()
    if m := _BONUS.match(text, at):
        return Reading(Kind.BONUS, a=m[1] and float(m[1]), b=m[2] and float(m[2])), m.end()
    if m := _SPLIT.match(text, at):
        return Reading(Kind.SPLIT, old_shares=m[2] and float(m[2]), new_shares=m[1] and float(m[1])), m.end()
    if m := _REDUCTION.match(text, at):
        return Reading(Kind.REDUCTION, face_from=m[1] and float(m[1]),  # face values alone give no share ratio
                       face_to=m[2] and float(m[2])), m.end()
    if m := _MEETING.match(text, at) or _NOTHING.match(text, at):
        return None, m.end()
    return None


def read_purpose(purpose, table=TABLE):
    """The events a PURPOSE names, with the terms it states, or None if any part of it cannot be read."""
    found = read_all(purpose, table)
    return None if found is None else found[0] or [Reading(Kind.NO_EFFECT)]


def read_all(purpose, table=TABLE):
    """(the events a PURPOSE names, whether it also names something without effect), or None as above."""
    text = normalise(purpose, table)
    # "per share" in a rights clause says nothing about the dividend's number (A5 §4)
    per_share = bool(re.search(r"per (?:(?:equity|ordinary|eq) )?sh", _RIGHTS.sub(" ", _PART_PAID.sub(" ", text))))
    out, at, previous, marked, meeting = [], 0, "start", True, False
    while at < len(text):
        found = _segment(text, at, per_share, previous == "dividend")
        if not found:
            return None
        reading, at = found
        kind = "nothing" if reading is None else "dividend" if reading.kind is Kind.DIVIDEND else "event"
        # without a separator: a dividend after a meeting or dividend, or one no-effect item after another
        if not marked and not (previous in ("dividend", "nothing") and kind == "dividend" or
                               previous == kind == "nothing"):
            return None
        previous = kind
        if reading is None:
            meeting = True
        else:
            out.append(reading)
        gap = _SEPARATOR.match(text, at)
        marked, at = bool(gap["mark"]), gap.end()
        if marked and at >= len(text):
            return None
    types = [r.component for r in out if r.kind is Kind.DIVIDEND]
    stated = [t for t in types if t]
    if len(stated) != len(set(stated)):  # two of one stated type cannot be told from a repeat (A5 §10)
        return None
    return (out, meeting) if out or meeting else None
