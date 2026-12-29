"""Data contract of the #17 simulator: what goes in and what comes out. Types only, no rule logic."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Payment:
    """A payment on a second security, per unit (Amendment 10 §4, Amendment 11, 12)."""
    type: str                       # "dividend" or "redemption"
    amount: float
    paid: date
    source: str
    ex_date: date | None = None     # dividends only


@dataclass(frozen=True)
class Part:
    """A further part of a swap or cash record, per old share: later cash, or a second security."""
    type: str                       # "cash" or "security"
    source: str
    amount: float = 0.0             # cash
    paid: date | None = None        # cash
    units: float = 0.0              # security, as are the rest
    isin: str = ""
    series: str = ""
    payments: tuple = ()


@dataclass(frozen=True)
class OpenCase:
    """A fact no official document gives (Amendment 10 §6)."""
    event: str
    missing: str
    since: date | None              # "from"; None: unknown, so the start of the data window
    source: str


@dataclass(frozen=True)
class Cessation:
    """
    One sourced record about a security's equity, from the case ledger.
    kind:  "cancelled"  equity cancelled without consideration from `effective`
           "cash"       cash_per_share paid: valued from `effective`, usable from `cash_date`
           "swap"       ratio acquirer shares per share (plus any cash_per_share): valued from `effective`,
                        the shares usable from `share_date`
           "reduction"  capital reduction: ratio new shares per old share, plus any cash_per_share
           "suspension" documented NSE suspension or cessation starting `effective`; no consideration
    """
    security: str
    kind: str
    source: str
    effective: date | None = None
    cash_per_share: float = 0.0
    cash_date: date | None = None
    ratio: float = 0.0
    acquirer: str | None = None
    share_date: date | None = None
    label: str = ""                 # merger, liquidation, voluntary delisting, ...
    announced: date | None = None
    suspended: date | None = None
    terms_dated: date | None = None  # the date of the document that states the terms
    basis_confirmed: str = ""        # source confirming the terms are on the effective-date share basis
    listing_date: date | None = None  # a swap's acquirer first lists then (Amendment 10 §2)
    listing_source: str = ""
    parts: tuple = ()
    legal: date | None = None        # the legal date, where `effective` is the swap session (Amendment 10 §1)


@dataclass(frozen=True)
class Config:
    budget: float = 10_000_000.0
    spread_bps: float = 30.0
    min_eligible: int = 50          # tests of small markets lower it; a real run never does
    top_divisor: int = 5            # basket = eligible // 5; this and the two below change only in tests
    k_impact: float = 0.0015
    stt_rate: float = 0.001


@dataclass(frozen=True)
class Market:
    """One arm's inputs. Securities are ids; the symbol on a date is rows[id][date].symbol."""
    sessions: list                  # every session, in order
    rows: dict                      # id -> {session: bhavcopy.Row}, one chosen row per day
    actions: dict                   # id -> [actions.Action]
    members: dict                   # rank date (last session of its month) -> frozenset(id), after exclusions
    terminal: date                  # the session whose open is the terminal mark
    cessations: dict = field(default_factory=dict)  # id -> [Cessation]
    weekend: dict = field(default_factory=dict)     # id -> {weekend date: Row}
    reviews: dict = field(default_factory=dict)     # (id, day) -> "no_missing_action" | "action_missing"
    confirmed: dict = field(default_factory=dict)   # id -> {(ex_date, review flag)} (A5 §6)
    scheme_dates: dict = field(default_factory=dict)  # id -> {ex_date} of its scheme rows, kept or not (A8)
    part_closes: dict = field(default_factory=dict)   # (isin, series) -> {session: valid close} of second securities
    part_events: dict = field(default_factory=dict)   # (isin, series) -> {date its share count may change}
    part_dividends: dict = field(default_factory=dict)  # (isin, series) -> {ex-date: [amount or None]}, official
    part_company: dict = field(default_factory=dict)  # (isin, series) -> id of the company, if it is one of rows
    part_issuers: dict = field(default_factory=dict)  # (isin, series) -> {id of a company that may have issued it}
    open_cases: dict = field(default_factory=dict)    # id -> [OpenCase]
    link_dates: dict = field(default_factory=dict)    # id -> {date of an ISIN change whose share ratio nothing gives} (A12, 12)


@dataclass(frozen=True)
class Rebalance:
    rank_date: date
    day: date                       # execution session: trades happen at its open
    trades: dict                    # id -> signed notional at the fill price (+ buy, - sell)
    holdings: dict                  # id -> as-traded shares held after fills
    claims: float                   # value of consideration received as a right but not yet usable
    cash: float
    costs: float
    equity: float
    dropped: tuple = ()        # unheld targets with no execution open, removed before sizing
    adv_fallbacks: tuple = ()  # (held name, end of the earlier ADV window used)
    adv_short: tuple = ()      # (held name, sessions) of each ADV over fewer than 63 sessions since a reduction or a listing


@dataclass(frozen=True)
class Result:
    rebalances: list                # [Rebalance], from the first month-end that meets the start gate
    terminal_equity: float
    returns: list                   # one per rebalance: next equity / this equity - 1; the last uses terminal
    carried_at_mark: tuple | list = ()  # (security, source day) of each carried price the terminal mark used
    waited: list = field(default_factory=list)  # claims on companies not yet listed (Amendment 10 §2)
    parts: list = field(default_factory=list)   # later cash and second securities, and how each was settled (§4)
