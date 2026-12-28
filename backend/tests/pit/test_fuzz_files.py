"""
Fuzz test of #17 from the files to the result, written from the protocol and Amendments 1-12.

A seed makes a small world: which company trades when, under which ISIN and symbol, and what happens to it. Every event
conserves value, so a holder loses only what a cancellation takes. `files` writes that world down as NSE would, with later
symbols for earlier rows. Then documents are spoiled. Whatever the files say, the run must abort or give the right answer;
with nothing spoiled it must give the answer, unless a rule named in `expected` stops it.

    python -m tests.pit.test_fuzz_files START COUNT
"""
import hashlib
import io
import json
import random
import re
import sys
import tempfile
import zipfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pytest

from experiments.pit import loader, runner, simulator
from experiments.pit.aborts import PitAbort
from experiments.pit.bhavcopy import HEADER
from experiments.pit.inputs import Config

from .archive_helpers import DAYS, MONTHS, WINDOW, export, universe_file

I = {d: i for i, d in enumerate(DAYS)}
RANKS = [max(i for d, i in I.items() if (d.year, d.month) == m) for m in MONTHS]
EXECS = [r + 1 for r in RANKS]
MARK = min(i for d, i in I.items() if (d.year, d.month) == (2013, 10))
FREE = dict(min_eligible=4, spread_bps=0, k_impact=0, stt_rate=0)
CONFIGS = Config(top_divisor=1, **FREE), Config(top_divisor=2, **FREE)
FILLER = [f"Z{i:03d}" for i in range(500)]


class Company:
    def __init__(self, k, symbol, first=0, listed=True):
        self.isins, self.symbols = [(first, f"INE{k:02d}A")], [(first, symbol)]
        self.name, self.first, self.end, self.listed = f"Company {k:02d} Ltd.", first, len(DAYS), listed
        self.later, self.via, self.shown = None, None, {}  # symbols after the data ends; symbol its rows are shown under
        self.face = 10.0                                    # today's face value once all is made: the export's column
        self.taken = False                                  # is the acquirer of a swap
        self.shrunk = False                                 # had a capital reduction with cash, and resumed
        self.moves, self.counts, self.bz, self.halt = [], [], len(DAYS), range(0)  # (session, price factor), (session, share factor)

    def at(self, pairs, i):
        return [v for j, v in pairs if j <= i][-1]

    def trades(self, i):
        return self.first <= i < self.end and i not in self.halt

    def price(self, i):
        p = 100.0
        for j, f in self.moves:
            p *= f if j <= i else 1
        return p

    def count(self, i):
        out = 1.0
        for j, f in self.counts:
            out *= f if j <= i else 1
        return out


def iso(i):
    return DAYS[min(i, len(DAYS) - 1)].isoformat()


class World:
    """docs: [kind, content, how it can be spoiled]; expected: why a rule stops the run although nothing is spoiled."""

    def __init__(self, seed):
        self.rng, self.seed = random.Random(seed), seed
        self.companies, self.docs, self.expected, self.losses, self.used = [], [], set(), [], set()
        self.quiet = [self.company() for _ in range(6)]
        for _ in range(self.rng.choice((1, 1, 2, 3))):
            self.story()
        self.spoiled = []
        if self.rng.random() < 0.6:
            for _ in range(self.rng.choice((1, 1, 2))):
                self.spoil()

    def company(self, symbol=None, **kw):
        c = Company(len(self.companies), symbol or f"S{len(self.companies):02d}", **kw)
        self.companies.append(c)
        return c

    def day(self, low=EXECS[0] - 40, high=MARK - 3):
        """A session clear of the execution days, whose own rules are not what is asked here."""
        clear = [i for i in range(low, max(high, low + 9)) if min(abs(i - e) for e in [*EXECS, *RANKS]) > 2]
        i = self.rng.choice([i for i in clear if not self.used & {i - 1, i, i + 1}] or clear)
        self.used.add(i)
        return i

    def add(self, kind, content, *spoils):
        self.docs.append([kind, content, spoils])

    # ------------------------------------------------------------ what happens

    def story(self):
        rng = self.rng
        c = self.company(listed=rng.random() < 0.85)
        self.identity(c)
        for _ in range(rng.choice((0, 1, 1, 2, 3))):
            self.event(c)
        kind = rng.choice((None, None, "swap", "swap", "new", "new", "cash", "cancel", "reduce"))
        if kind:
            self.ending(c, kind)

    def rename(self, c, symbol, i):
        old = c.symbols[-1][1]
        c.symbols.append((i, symbol))
        self.add("change", [old, symbol, i], "drop", "shift")

    def identity(self, c):
        rng = self.rng
        how = rng.choice((None, "rename", "rename", "handover", "handover", "handover", "isin", "isin", "bz", "late", "halt", "shrink", "shrink"))
        first = c.symbols[0][1]
        if how in ("rename", "handover"):
            i = self.day(EXECS[0] - 150)
            self.rename(c, f"R{len(self.companies)}", i)
            if how == "handover":                      # another company takes the symbol, by a change or by listing under it
                j = i + rng.choice((1, 2, 5, 12, 30, 60))
                if j in EXECS or j >= MARK - 2:
                    j = i + 1
                if rng.random() < 0.6:
                    other = self.company(listed=rng.random() < 0.7)
                    self.rename(other, first, j)
                else:
                    other = self.company(first, first=j, listed=rng.random() < 0.5)
                    self.link(c, other, j)
                for _ in range(rng.choice((0, 1, 1, 2))):
                    self.event(other)
        elif how == "isin":
            i = self.day(EXECS[0] - 100)
            c.isins.append((i, c.isins[0][1][:-1] + "B"))
            self.add("link", dict(old=c.isins[0][1], new=c.isins[1][1], effective=iso(i), kind="face_value", source="l",
                                  count_unchanged="circular"), "drop", "count_unchanged", "source")
        elif how == "bz":
            c.bz = i = self.day(EXECS[1])
            if rng.random() < 0.7:
                c.isins.append((i, c.isins[0][1][:-1] + "B"))
                self.add("link", dict(old=c.isins[0][1], new=c.isins[1][1], effective=iso(i), kind="face_value", source="l",
                                      count_unchanged="circular"), "drop")
        elif how == "late":                            # the symbol changes only after the data ends
            c.later = f"R{len(self.companies)}"
            self.add("change", [first, c.later, len(DAYS) + 40], "drop")
            if rng.random() < 0.5:                     # and another company takes the free symbol, and moves on as well
                other = self.company(listed=rng.random() < 0.7)
                self.add("change", [other.symbols[0][1], first, len(DAYS) + 60])
                self.add("change", [first, f"T{len(self.companies)}", len(DAYS) + 80])
                other.later, other.via = f"T{len(self.companies)}", first
                self.event(other)
        elif how == "shrink":
            self.shrink(c)
        elif how == "halt":
            i = self.day(EXECS[0])
            c.halt = range(i, i + rng.choice((2, 6, 12)))
            self.add("cessations", dict(of=c, on=i, kind="suspension", source="n", effective=iso(i)), "isin")

    def shrink(self, c):
        """A capital reduction with cash: some sessions without trading, then the new shares."""
        i, cf, r = self.day(EXECS[0]), self.rng.choice((0.1, 0.3)), self.rng.choice((0.5, 1.0))
        c.halt = range(i, i + self.rng.choice((1, 2, 4, 5, 12)))
        if len(c.halt) > 5:
            self.expected.add("NO_ACQUIRER_CLOSE")  # no close values the new shares (A4 §8b)
        if any(e in range(i, max(c.halt.stop, i + 6) + 1) for e in [*EXECS, MARK]):
            self.expected.add("EFFECTIVE_ON_EXECUTION")
        p = c.price(i)
        c.shrunk = True
        c.moves.append((i, (1 - cf) / r)), c.counts.append((i, r))
        self.add("cessations", dict(of=c, on=i, kind="suspension", source="n", effective=iso(i)), "isin", "source")
        self.add("cessations", dict(of=c, on=i, kind="reduction", source="s", effective=iso(i), terms_dated=iso(i - 1), ratio=r,
                                    cash_per_share=cf * p, cash_date=iso(i + self.rng.choice((0, 3, 9))),
                                    share_date=iso(c.halt.stop)), "isin", "source", "ratio")

    def link(self, old, new, i):
        """The files show a new ISIN under a symbol another company had: a document says they are two companies."""
        if old.bz < len(DAYS) and len(old.isins) > 1:
            self.expected.add("UNEXPLAINED_ISIN_CHANGE")  # an ISIN seen in BZ only is no predecessor for the price files
        self.add("link", dict(old=old.isins[-1][1], new=new.isins[0][1], effective=iso(i), kind="scheme", source="l",
                              continuing=False), "drop", "source")

    def event(self, c):
        rng = self.rng
        i = self.day(max(EXECS[0] - 60, c.first + 3))
        if not c.trades(i) or not c.trades(i - 1) or any(j >= i for j, _ in c.moves):
            return  # in date order: an amount is a share of the price of its day
        p, kind = c.price(i - 1), rng.choice(("dividend", "dividend", "bonus", "split", "both", "undated", "nothing", "relink"))
        cash, (a, b) = round(p * rng.choice((0.08, 0.15)), 2), rng.choice(((1, 4), (1, 2), (1, 1)))
        dividend, bonus = f"Dividend - Rs {cash} Per Share", f"Bonus {a}:{b}"
        if kind == "dividend" and rng.random() < 0.5:  # in per cent of the face value of that day
            dividend = f"Dividend - {round(cash / c.face * 100)}%"
            cash = round(cash / c.face * 100) / 100 * c.face
        typed = dict(of=c, on=i, ex_date=iso(i), source="t")
        if kind in ("dividend", "undated"):
            c.moves.append((i, (p - cash) / p))
            if kind == "undated":
                self.add("row", [c, i, dividend, None])
                self.add("actions", dict(typed, kind="dividend", amount=cash, row=dividend), "drop", "isin", "row", "source")
            else:
                self.add("row", [c, i, dividend, i], "company")
                if rng.random() < 0.3:
                    self.add("actions", dict(typed, kind="dividend", amount=cash, row=dividend), "isin", "drop")
        elif kind == "split" or kind == "relink":
            c.moves.append((i, 0.5)), c.counts.append((i, 2.0))
            self.add("row", [c, i, f"Face Value Split From Rs {c.face:g} To Rs {c.face / 2:g}", i], "company")
            c.face /= 2
            if kind == "relink" and len(c.isins) == 1 and c.bz > i:
                c.isins.append((i, c.isins[0][1][:-1] + "C"))
                self.add("link", dict(old=c.isins[0][1], new=c.isins[1][1], effective=iso(i), kind="split", source="l"), "drop", "source")
        elif kind == "bonus":
            c.moves.append((i, b / (a + b))), c.counts.append((i, (a + b) / b))
            self.add("row", [c, i, bonus, i], "company")
        elif kind == "both":                           # one row, two events: both happen, or one was withdrawn
            row = f"{dividend}/ {bonus}"
            self.add("row", [c, i, row, i], "company")
            which = rng.choice(("both", "dividend", "bonus"))
            if which != "bonus":
                c.moves.append((i, (p - cash) / p))
            if which != "dividend":
                c.moves.append((i, b / (a + b))), c.counts.append((i, (a + b) / b))
            if which == "both":
                self.add("actions", dict(typed, kind="dividend", amount=cash, row=row, part=dividend, basis="pre", order=1,
                                         announcement="a"), "isin", "part")
                self.add("actions", dict(typed, kind="bonus", a=a, b=b, row=row, part=bonus, order=2), "isin", "part")
            else:
                self.add("actions", dict(typed, kind="no_effect_scheme", row=row, part=bonus if which == "dividend" else dividend),
                         "isin", "part")
        else:
            self.add("row", [c, i, "Annual General Meeting", rng.choice((i, None))], "company")
            if rng.random() < 0.3:
                self.add("row", [c, i, dividend, None])
                record = dict(typed, kind="no_effect_scheme", row=dividend)
                del record["ex_date"]
                self.add("actions", record, "drop", "isin", "row", "source")

    def ending(self, c, kind):
        rng = self.rng
        last = max([c.first, c.symbols[-1][0], c.isins[-1][0], *[j for j, _ in c.moves], *c.halt, min(c.bz, len(DAYS) - 99)])
        if max(last + 3, EXECS[0] + 3) >= MARK - 12 or c.halt and not c.shrunk or c.later:
            return
        if c.shrunk and kind == "reduce":
            kind = "cancel"
        i = c.end = self.day(max(last + 3, EXECS[0] + 3))
        t = max(i - 5, c.first)
        if c.count(t) != c.count(t - 1):
            self.expected.add("MISSING_TERMS")         # terms written on the day of a split
        record = dict(of=c, on=i, source="s", effective=iso(i), terms_dated=iso(t))
        self.add("cessations", dict(of=c, on=i, kind="suspension", source="n", effective=iso(i)), "isin", "source")
        if kind in ("swap", "new"):
            if kind == "new":
                f = i + rng.choice((1, 4, 9, 16))
                if f in EXECS:
                    f += 1
                heir = rng.random() < 0.4              # it lists under the symbol of the company it replaces
                y = self.company(c.symbols[-1][1] if heir else None, first=f, listed=False)
                if rng.random() < 0.3:
                    y.name = c.name
                if heir:
                    self.link(c, y, f)
                record.update(listing_date=iso(f), listing_source="e")
                share = f + rng.choice((0, 0, 3))
            else:
                y, f = rng.choice(self.quiet), i
                share = i + rng.choice((-6, -1, 0, 1, 8, 25))
                if rng.random() < 0.35:                # the acquirer splits around the swap
                    j = i + rng.choice((-3, 0, 1, 3, 12))
                    if not y.moves and not y.taken:    # the terms of an earlier swap are written already
                        y.moves.append((j, 0.5)), y.counts.append((j, 2.0))
                        self.add("row", [y, j, "Face Value Split From Rs 10 To Rs 5", j], "company")
                        y.face = 5.0
            y.taken = True
            basis = self.confirmed(record, c.count(i) / c.count(t), y.count(f) / y.count(t))
            if y.count(i) != y.count(i - 1):
                self.expected.add("SAME_DAY_ORDER")
            record.update(kind="swap", acquirer=y, ratio=c.price(i) / y.price(f) * basis, share_date=iso(share))
        elif kind == "cash":
            record.update(kind="cash", cash_per_share=c.price(i) * self.confirmed(record, c.count(i) / c.count(t)), cash_date=iso(i + rng.choice((-7, 0, 5, 30))))
        else:
            kept, gone = 0.0, i
            if kind == "reduce":
                kept, gone = rng.choice((0.1, 0.4)), i + rng.choice((0, 1, 4, 9, 30, MARK + 1 - i, MARK + 14 - i))
                paid, share = i + rng.choice((-3, 0, 6, 50)), i + rng.choice((0, 5, 20, 70))
                self.add("cessations", dict(record, kind="reduction", ratio=1.0, cash_per_share=kept * c.price(i) * self.confirmed(record, c.count(i) / c.count(t)),
                                            cash_date=iso(paid), share_date=iso(share)), "isin", "source", "ratio")
                if gone == i:
                    self.expected.add("SAME_DAY_ORDER")
                if rng.random() < 0.3 and i + 2 not in EXECS:      # it splits the new shares, not the cash
                    self.add("row", [c, i + 2, f"Face Value Split From Rs {c.face:g} To Rs {c.face / 2:g}", i + 2], "company")
                    c.face /= 2
                if gone in [*EXECS, MARK]:
                    gone += 1
                if any(i <= e <= max(i + 5, gone) for e in EXECS if e < MARK):
                    # traded on while the name may still resume (A6), or the new shares have no close and no cancellation yet
                    self.expected.add("EFFECTIVE_ON_EXECUTION")
            if kind == "reduce" and rng.random() < 0.25:           # not cancelled: a merger pays for the new shares
                self.expected.add("CONFLICTING_EVIDENCE")
                record = dict(of=c, on=gone, kind="cash", source="x", effective=iso(gone), terms_dated=iso(gone - 1),
                              cash_per_share=c.price(i) * (1 - kept), cash_date=iso(gone + 3))
            else:
                record = dict(of=c, on=gone, kind="cancelled", source="x", effective=iso(gone))
                self.losses.append((c, i, 1 - kept))
        self.add("cessations", record, *["isin", "source"] if kind != "cancel" else ["isin"])  # an unsourced one is no evidence of a loss
        if kind in ("cash", "cancel", "reduce") and rng.random() < 0.35 and i + 9 < MARK:
            f = i + rng.choice((9, 40))                # an unrelated company lists under the free symbol
            self.link(c, self.company(c.symbols[-1][1], first=f, listed=rng.random() < 0.5), f)

    def confirmed(self, record, own, acquirer=1.0):
        """The terms in the share counts of their own date, or of the effective session if a document confirms that."""
        if self.rng.random() < 0.5:
            record["basis_confirmed"] = "letter"
            return 1.0
        if own != 1 or acquirer != 1:
            self.expected.add("MISSING_TERMS")
        return own / acquirer

    # ------------------------------------------------------------ what is lost or wrong in the files

    def spoil(self):
        found = [(d, how) for d in self.docs for how in d[2]]
        if not found:
            return
        doc, how = self.rng.choice(found)
        kind, content, _ = doc
        if {("change", "drop"), ("row", "company")} == {(kind, how), *self.spoiled}:
            return  # a row under a symbol and a name that no file knows: only logged (A3 §10), and nobody could tell
        self.spoiled.append((kind, how))
        if how == "drop":
            self.docs.remove(doc)
        elif how == "shift":
            content[2] += self.rng.choice((-4, -1, 1, 4))
        elif how == "company":
            doc[1] = [*content, self.rng.choice(("Nobody Ltd.", self.rng.choice(self.companies).name))]
        elif how == "row":
            doc[1] = {**content, "row": "Dividend - Rs 77 Per Share"}
        elif how == "isin":
            doc[1] = {**content, "isin": self.rng.choice((None, self.rng.choice(self.companies).isins[0][1]))}
        elif how == "source":
            doc[1] = {**content, how: ""}
        else:
            doc[1] = {k: v for k, v in content.items() if k != how}
        doc[2] = ()

    # ------------------------------------------------------------ the files

    def owners(self, symbol):
        """Whoever has the symbol at any time, or an earlier symbol that the changes on file lead to it (A12, answer 2)."""
        names = [symbol]
        for name in names:
            names += [d[0] for k, d, _ in self.docs if k == "change" and d[1] == name and d[0] not in names]
        return {c for c in self.companies if {s for _, s in c.symbols} & {*names} or {c.later, c.via} & {*names}}

    def nameless(self):
        """Is there a row under a symbol of several companies whose own company is on no list? No name can settle it."""
        known = {c for c in self.companies if c.listed and any(c.first <= r < c.end + 15 for r in RANKS)}
        # an old list that shows a company just gone under a symbol its successor has: the name then fits both
        known -= {c for c in self.companies for x in self.companies for r in RANKS
                  if x is not c and c.symbols[-1][1] == x.symbols[0][1] and x.first <= r and c.end <= r < c.end + 15}
        return any(d[0] == "row" and d[1][0] not in known and "General Meeting" not in d[1][2]
                   and len(self.owners(d[1][0].shown.get(d[1][2]))) > 1 for d in self.docs)

    def faceless(self):
        """Is a dividend in per cent followed by a change of the face value that no row dates? It needs a document (A5 §9)."""
        rows = [(d[1][0], d[1][1]) for d in self.docs if d[0] == "row" and "%" in d[1][2]]
        later = [(d["of"], d["on"]) for k, d, _ in self.docs if k == "cessations" and d["kind"] == "reduction"]
        later += [(c, I[date.fromisoformat(d["effective"])]) for k, d, _ in self.docs if k == "link" and d["kind"] == "face_value"
                  for c in self.companies if (0, d["old"]) in c.isins]
        return any(c == who and on >= i for c, i in rows for who, on in later)

    def repeated(self):
        """Are there two rows of one company with equal bonuses or splits at most 60 days apart? They need evidence (A3 §11)."""
        found = [(d[1][0], DAYS[d[1][1]], x) for d in self.docs if d[0] == "row" and d[1][3] is not None
                 for x in re.findall(r"Bonus \d:\d|Split|Dividend - Rs [\d.]+", d[1][2])]
        return any(a[0] is b[0] and a[2] == b[2] and 0 < (b[1] - a[1]).days <= 60 for a in found for b in found)

    def misnamed(self):
        """Was a row given the name of another holder of its symbol? By the rules it is that company's: nobody could tell."""
        return any(d[0] == "row" and len(d[1]) > 4 and d[1][4] in {
            c.name for c in self.owners(d[1][0].shown.get(d[1][2])) if c is not d[1][0]} for d in self.docs)

    def files(self):
        rng, out = random.Random(self.seed + 1), {}
        for i, d in enumerate(DAYS):
            lines = [",".join(HEADER)]
            for c in self.companies:
                if c.trades(i):
                    p = round(c.price(i), 6)
                    before = round(c.price(i - 1), 6) if i > c.first else p
                    lines.append(f"{c.at(c.symbols, i)},{'BZ' if i >= c.bz else 'EQ'},{p},{p},{p},{p},{p},{before},9000000,0,"
                                 f"{d:%d-%b-%Y},1,{c.at(c.isins, i)},")
            out[f"bhavcopy/cm{d:%d}{d:%b}".upper().replace("BHAVCOPY/CM", "bhavcopy/cm") + f"{d:%Y}bhav.csv.zip"] = zipped("\n".join(lines) + "\n")
        for i, (y, m) in zip(RANKS, MONTHS):
            d = DAYS[i]
            on = [(c.at(c.symbols, i), c.name) for c in self.companies if c.listed and c.first <= i and i < c.end + 15]
            on = list(dict(on).items())  # a company that lists under the symbol of one just gone takes its place
            on += [(z, z) for z in FILLER[len(on):]]
            out[f"lists/indices_data{d:%b%Y}.zip"] = zipped("\n".join(
                ["Date,Index Name,Symbol,Security Name,Industry,Close Price,Index MCap(Rs. Crores),Weightage(%)"]
                + [f"{d:%d-%m-%Y},CNX 500,{s},{n},X,1,1,1" for s, n in on]) + "\n", f"cnx500_{d:%b%Y}.csv")
        rows, terms = [], {k: [] for k in ("actions", "cessations", "notices", "isin_links", "reviews", "confirmations", "open_cases")}
        changes = "NAME,OLD,NEW,DATE\n"
        for kind, content, _ in self.docs:
            if kind == "change":
                old, new, i = content
                on = DAYS[i] if i < len(DAYS) else DAYS[-1] + timedelta(i - len(DAYS))
                changes += f"x,{old},{new},{on:%d-%b-%Y}\n"
            elif kind == "link":
                terms["isin_links"].append(content)
            elif kind == "row":
                c, i, purpose, ex, *wrong = content
                names = [s for j, s in c.symbols if j >= i] + [c.at(c.symbols, i), *filter(None, (c.via, c.later))]
                symbol = rng.choice(names)
                rows.append(f'"{symbol}","{(wrong or [c.name])[0]}","EQ","{purpose}","{c.face:g}",'
                            f'"{"-" if ex is None else format(DAYS[ex], "%d-%b-%Y")}","-","-","-"\n')
                c.shown[purpose] = symbol
            else:
                c = content["of"]
                record = {k: v for k, v in content.items() if k not in ("of", "on")}
                key = "symbol" if kind == "actions" else "security"
                record[key] = c.at(c.symbols, content["on"])
                if kind == "actions":
                    record[key] = c.shown.get(record.get("row"), record[key])
                if "isin" not in record and len(self.owners(record[key])) > 1:
                    record["isin"] = c.isins[0][1]
                if record.get("isin", "") is None:
                    del record["isin"]
                if "acquirer" in record:
                    record["acquirer"] = record["acquirer"].symbols[0][1]
                terms[kind].append(record)
        out["actions/nse.csv"] = (export([]) + "".join(rows)).encode()
        out["symbolchange.csv"] = changes.encode()
        out.update({f"terms/{k}.jsonl": "".join(json.dumps(r) + "\n" for r in v).encode() for k, v in terms.items()})
        out["terms/holidays.json"] = b"{}"
        return out


def zipped(text, name="cm.csv"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, text)
    return buf.getvalue()


def write(root, files):
    entries = []
    for path, data in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
        entries.append({"path": path, "sha256": hashlib.sha256(data).hexdigest()} | (
            {"from": "2012-04-01", "to": "2023-03-31", "retrieved": "2023-03-31"} if path.startswith("actions/") else {}))
    (root / "MANIFEST.json").write_text(json.dumps({"files": entries}))


def wealth(world, loaded, result):
    """What the budget must be worth at the mark: it loses the last bought holding of each cancelled company, less cash paid."""
    lost = 0.0
    for c, i, share in world.losses:
        held = [r for r in result.rebalances if r.day < DAYS[i]]
        ids = {s for s, rows in loaded.rows.items() if (row := rows.get(DAYS[i - 1])) and row.isin == c.at(c.isins, i - 1)}
        for s in ids:
            if held and s in held[-1].holdings:
                # the cash of a reduction that kept trading was put back into the shares, so it is lost too (A12, 11)
                lost += held[-1].holdings[s] * c.price(I[held[-1].day]) * share
    return 1 - lost / CONFIGS[0].budget


def check(seed):
    """(what happened, the reasons, the fault or None)."""
    world = World(seed)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "a"
        write(root, world.files())
        final = [c.symbols[-1][1] for c in world.companies if c.listed]
        try:
            loaded = loader.load(root, universe_file(Path(tmp), sorted(set(final))), WINDOW)
            prepared = runner.Prepared(loaded, CONFIGS[0])
            stop, _ = prepared.gate()
        except PitAbort as x:
            stop = x.problems
    if stop:
        reasons = {p.reason.value for p in stop}
        needless = not world.spoiled and not world.expected and not world.nameless() and not (world.faceless() or world.repeated())
        return "abort", reasons, f"needless abort {[(p.reason.value, p.symbol, str(p.on), p.detail) for p in stop][:4]}" if needless else None
    for arm in runner.ARMS:
        for config in CONFIGS:
            try:
                got = simulator.simulate(prepared.data[arm].m, config, data=prepared.data[arm])
            except PitAbort as x:
                return "ran", set(), f"phase 2 aborts: {[(p.reason.value, p.symbol, p.detail) for p in x.problems]}"
            want, have = wealth(world, loaded, got), got.terminal_equity / config.budget
            if abs(want - have) > 1e-7 and not world.misnamed():
                return "ran", set(), f"{arm}: worth {have:.6f}, right is {want:.6f}, returns {[round(x, 5) for x in got.returns]}"
    return "ran", {"loss"} if world.losses else set(), None


def describe(seed):
    world = World(seed)
    return [(k, {**c, "of": c["of"].name, **({"acquirer": c["acquirer"].name} if "acquirer" in c else {})} if isinstance(c, dict) and "of" in c
             else [getattr(x, "name", x) for x in c] if isinstance(c, list) else c) for k, c, _ in world.docs], world.spoiled


def test_from_files_to_result():
    seen, faults = Counter(), []
    for seed in range(60):
        kind, _, fault = check(seed)
        seen[kind] += 1
        if fault:
            faults.append((seed, fault))
    assert not faults, (faults[:5], describe(faults[0][0]))
    assert seen["ran"] >= 20 and seen["abort"] >= 5, seen


def main(start, count):
    seen, reasons, spoils, bad = Counter(), Counter(), Counter(), 0
    for seed in range(start, start + count):
        try:
            kind, why, fault = check(seed)
        except Exception as x:  # noqa: BLE001: a crash is a fault of the seed, not of the batch
            kind, why, fault = "crash", set(), f"{type(x).__name__}: {x}"
        spoiled = World(seed).spoiled
        seen[kind, "spoiled" if spoiled else "whole"] += 1
        reasons.update(why)
        spoils.update((k, how, kind) for k, how in spoiled)
        if fault:
            bad += 1
            print(f"seed {seed}: {fault[:500]}")
    print(f"archives {count}; {dict(seen)}\nreasons {dict(reasons)}\nspoiled {dict(spoils)}\nfaults {bad}")


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
