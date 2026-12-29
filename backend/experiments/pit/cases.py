"""
The CASES file of the blind check phase (Amendment 9 §1): what a reader needs to find a document, and nothing about
who held the name. Every word comes from the fixed table or from the input files, never from a problem's detail.
"""
from .aborts import Reason
from .bhavcopy import valid_observation

SOURCE = "An official NSE or company document that states "
ARCHIVE = "A complete and readable copy of the input file, with its source."

# reason -> (the one sentence for it, the document that is missing)
TABLE = {
    Reason.SCHEMA: ("An input file does not have the expected form.", ARCHIVE),
    Reason.MISSING_FILE: ("An input file is missing.", ARCHIVE),
    Reason.LOW_COVERAGE: ("The price files do not cover enough of the sessions.", ARCHIVE),
    Reason.LIST_MISSING: ("A monthly list is missing.", ARCHIVE),
    Reason.LIST_UNREADABLE: ("A monthly list cannot be read.", ARCHIVE),
    Reason.LIST_SCHEMA: ("A monthly list does not have the expected form.", ARCHIVE),
    Reason.LIST_ROW_COUNT: ("A monthly list has an unexpected number of rows.", ARCHIVE),
    Reason.ACTION_COVERAGE: ("The action exports leave a period uncovered.", ARCHIVE),
    Reason.DUPLICATE_ROW: ("The price files give two rows for one day.", SOURCE + "which row is right."),
    Reason.UNEXPLAINED_ISIN_CHANGE: ("An identifier change has no source.", SOURCE + "the change of identifier."),
    Reason.MULTIPLE_SUCCESSORS: ("A name has more than one successor.", SOURCE + "the successor."),
    Reason.UNMATCHED_SYMBOL: ("A symbol does not lead to one company in the price files.",
                              SOURCE + "the company, by its ISIN, or its change of symbol."),
    Reason.UNMATCHED_ACTION_ROW: ("An action row matches no single security.", SOURCE + "which security it is."),
    Reason.UNRESOLVED_RECORDS: ("Records of one event disagree.", SOURCE + "the terms."),
    Reason.UNDOCUMENTED_EVENT: ("An action has no ex-date.", SOURCE + "the ex-date."),
    Reason.NO_OPEN_WITHIN_5: ("There is no opening price soon enough after an action.", SOURCE + "the terms."),
    Reason.MISSING_TERMS: ("The terms of an event are incomplete.",
                           SOURCE + "the missing terms, or the share basis they are stated on."),
    Reason.UNCLEAR_SHARE_COUNT: ("The change in the number of shares is unclear.", SOURCE + "the share ratio."),
    Reason.DIVIDEND_GE_PRICE: ("A dividend is not below the price.", SOURCE + "the dividend."),
    Reason.UNSUPPORTED_EVENT: ("An event is of a type the rules do not cover.", SOURCE + "the terms."),
    Reason.SAME_DAY_BASIS: ("Events on one date have an unclear share basis.", SOURCE + "the share basis."),
    Reason.SAME_DAY_ORDER: ("Events on one date have an unclear order.", SOURCE + "the order."),
    Reason.PREVCLOSE_MISMATCH: ("An action does not agree with the price file.", SOURCE + "the terms."),
    Reason.UNMATCHED_FACTOR: ("The price file shows a factor no action explains.", SOURCE + "the action."),
    Reason.DIRECTION: ("A price moved against the direction of an action.", SOURCE + "the terms."),
    Reason.MISSING_ACTION: ("An action is missing from the export.",
                            SOURCE + "the action, or that the number of shares did not change."),
    Reason.MISSING_ACTION_UNCHECKED: ("A large price move has no action.", "The Bc file and circulars for that date."),
    Reason.TWO_ISINS: ("A name has two identifiers on one date.", SOURCE + "which identifier applies."),
    Reason.SHARED_SYMBOL: ("Two securities share a symbol.", SOURCE + "which security it is."),
    Reason.NO_VALID_OPEN: ("A close has no valid opening price.", SOURCE + "the opening price."),
    Reason.MOVED_EX_DATE: ("Two ex-dates for one event disagree.", SOURCE + "which ex-date is right."),
    Reason.CHECKSUM: ("An input file does not match its hash.", ARCHIVE),
    Reason.CARRY_UNDOCUMENTED: ("A spell without trading has no source.", "An NSE suspension or cessation notice."),
    Reason.CONFLICTING_EVIDENCE: ("Records and trading contradict each other.", SOURCE + "what happened."),
    Reason.NO_ADV: ("There is too little trading history to cost a trade.", SOURCE + "why trading is missing."),
    Reason.TOO_FEW_ELIGIBLE: ("A rank date does not meet the data minimum.", ARCHIVE),
    Reason.NEVER_STARTS: ("No rank date meets the data minimum.", ARCHIVE),
    Reason.INVESTED_GATE: ("A bookkeeping check failed.", "None: a rule or the program must be looked at."),
    Reason.LOCKED_ABOVE_TARGET: ("A cash limit was not met.", "None: a rule must be looked at."),
    Reason.NO_ACQUIRER_CLOSE: ("An acquirer has no closing price in time.", SOURCE + "the terms and the listing."),
    Reason.ACTION_TYPE_MISMATCH: ("A typed record and the export name different types.", SOURCE + "the type."),
    Reason.UNREADABLE_PURPOSE: ("The text of an action row cannot be read.", SOURCE + "the type and terms."),
    Reason.REVIEW_UNCONFIRMED: ("Terms read from text need a second source.", SOURCE + "the terms."),
    Reason.EFFECTIVE_ON_EXECUTION: ("Whether a factor or a record dated here applies cannot be decided from the "
                                    "documents.", SOURCE + "whether it applies on that date."),
    Reason.OPEN_CASE: ("A fact about an event is in no official document found.", SOURCE + "the missing fact."),
}

def crashed(where):
    return ("-", "-", where, "Phase 1 stopped on a program error.", "None: the program must be looked at.")
NEAR_DAYS = 60
ONE_ARM = ("lists/", "terms/notices.jsonl")  # read for one arm's membership only: never named (A9 §1)


def _records(market, s):
    """[(date, what)] of the input files for one security, spells without trading included."""
    out = [(c.effective or c.suspended, f"{c.kind} record") for c in market.cessations.get(s, [])
           if c.effective or c.suspended]
    out += [(a.ex_date, f"{a.kind.value} action") for a in market.actions.get(s, []) if a.ex_date]
    out += [(d, "scheme row") for d in market.scheme_dates.get(s, ())]
    traded = False
    for day in market.sessions:
        row = market.rows.get(s, {}).get(day)
        observed = bool(row) and valid_observation(row)
        if traded and not observed:
            out.append((day, "start of a spell without trading"))
        traded = observed
    return sorted(set(out))


def _event(records, on):
    near = [f"{what} {day.isoformat()}" for day, what in records if abs((day - on).days) <= NEAR_DAYS]
    return "; ".join(near) or "-"


def rows(market, symbol, data, walk):
    """
    One (symbol, date, event, reason, document) per case. `data` problems name a symbol and are dated from the
    input files; `walk` problems name a security and are dated by the execution that met them, which is not shown:
    their date is the last one the input files give for that security up to then.
    """
    found = set()

    def add(p, name, on, records):
        event = _event(records, on) if on else "-"
        shown = [x for x in p.paths if not x.startswith(ONE_ARM)]
        # a bad file and a fault in the program look alike to the loader, so both are said
        event = "; ".join([f"file: {', '.join(shown)}"] * bool(shown) + [p.where] * bool(p.where)) or event
        sentence, document = TABLE[p.reason]
        if p.case:  # the words of the input file (Amendment 10 §6), kept inside one table cell
            event, document = (" ".join(x.replace("|", "/").split()) for x in p.case)
        found.add((name or "-", on.isoformat() if on else "-", event, sentence, document))

    for p in data:
        s = p.security if p.security in market.rows else next((s for s in market.rows if p.on and symbol(s, p.on) == p.symbol), None)
        add(p, p.symbol, p.on, _records(market, s) if s is not None else [])
    for p in walk:
        if p.case:  # dated by its own `from`
            add(p, symbol(p.symbol, p.on), p.on, [])
            continue
        records = _records(market, p.symbol)
        on = max((day for day, _ in records if p.on and day <= p.on), default=None)
        add(p, symbol(p.symbol, on or p.on) if p.symbol else None, on, records)
    return sorted(found)


def render(found):
    lines = ["# Registry #17: phase 1 cases", "", f"{len(found)} case(s). A listed name is in scope. Amendment 9 §1 "
             "says what a row can show.", "", "| Symbol | Date | Event | Reason | Missing document |", "|---|---|---|---|---|"]
    return "\n".join(lines + [f"| {' | '.join(r)} |" for r in found]) + "\n"
