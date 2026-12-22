# NASDAQ TotalView-ITCH 5.0: plan, checks and predictions

Written 2026-12-23, before any data file was downloaded or read. After this commit the file only gets
dated sections appended; the definitions and predictions below are not edited.

## Sources

- **Spec:** Nasdaq TotalView-ITCH 5.0,
  `nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/NQTVITCHspecification.pdf`,
  latest revision entry April 28, 2023 (PDF p.22), md5 of the PDF read `d6e067cf31ef2127ba3cd1d62abbfd94`.
  "p." below is the PDF page. Integers are unsigned big-endian, prices have 4 decimals, timestamps are
  nanoseconds since midnight (p.4).
- **File framing:** Nasdaq BinaryFILE 1.00 (`.../dataproducts/binaryfile.pdf`, p.2): each message has a
  2-byte big-endian length; a zero length ends the session; a file without it is incomplete.
- **Data:** `emi.nasdaq.com/ITCH/`. Development: `Nasdaq BX ITCH/20190730.BX_ITCH_50.gz`. Check day:
  `Nasdaq ITCH/07302019.NASDAQ_ITCH50.gz`. Neither is committed.

## Messages

Every type in the spec. "Ignored" means: length checked and counted, no effect on any result.

| Type | Message | Bytes | p. | Effect on book | Handling |
|---|---|---|---|---|---|
| S | System Event | 12 | 4-5 | none | handled: event times reported |
| R | Stock Directory | 39 | 5-8 | none | handled: locate to symbol, test flag |
| H | Stock Trading Action | 25 | 8 | none | handled: trading state per symbol |
| Y | Reg SHO Restriction | 20 | 9 | none | ignored |
| L | Market Participant Position | 26 | 9-10 | none | ignored |
| V | MWCB Decline Level | 35 | 10 | none | ignored |
| W | MWCB Status | 12 | 11 | none | ignored |
| K | IPO Quoting Period Update | 28 | 11 | none | ignored |
| J | LULD Auction Collar | 35 | 11-12 | none | ignored |
| h | Operational Halt | 21 | 12 | none | ignored |
| A | Add Order | 36 | 13 | add at the back of its price level | handled |
| F | Add Order with MPID | 40 | 13 | as A | handled (attribution not kept) |
| E | Order Executed | 31 | 14 | reduce; remove at zero | handled, priority checked |
| C | Order Executed With Price | 36 | 14-15 | reduce; remove at zero | handled, priority checked |
| X | Order Cancel (partial) | 23 | 15 | reduce, keeps place | handled |
| D | Order Delete | 19 | 15 | remove | handled |
| U | Order Replace | 35 | 15-16 | remove old, add new at the back; side and symbol from old | handled |
| P | Trade, non-displayable | 44 | 16-17 | none | counted only |
| Q | Cross Trade | 40 | 17 | none | handled: marks the symbol's opening cross |
| B | Broken Trade | 19 | 18 | none (p.18) | counted only |
| I | NOII | 50 | 18-19 | none | ignored |
| N | Retail Price Improvement | 20 | 19-20 | none | ignored |
| O | Direct Listing price discovery | 48 | 20 | none | ignored |

A length that does not match its type, an unknown type, a truncated message or a missing end marker stops
the run with a non-zero exit and the message index. Nothing is skipped.

## Checks

1. **Integrity (whole day).** Counted separately: E/C/X/D/U naming no live order; A/F/U reusing a live
   reference; executed or cancelled shares above the remaining shares (negative quantity); a message whose
   stock locate differs from the order's. An offending message leaves the book unchanged, except over-size
   E/C/X, which remove the order.
2. **Share conservation (per symbol, whole day).** added = executed + cancelled + deleted + replaced +
   left. "added" includes U's new shares; "replaced" is the old remainder a U removes. "left" is summed by
   walking the final book, not derived from the counters. Count of symbols that do not balance.
3. **Crossed and locked.** Window 09:30:00 <= t < 16:00:00. After every book message, look at that symbol:
   crossed is best bid > best ask, locked is best bid = best ask. Each is counted as messages and as
   episodes (entries into the state). Episodes are bucketed in this order: trading state not `T`; no
   opening cross (`Q` type `O`) yet for the symbol; neither.
4. **Priority (same window, clock only).** Before applying each E or C: was that order first in the queue
   at the best price on its side? Headline rate is over all E and C in the window, also shown separately.
   Each miss goes to the first cause that applies:
   1. `C` marked non-printable (a cross execution);
   2. symbol's trading state not `T`;
   3. no opening cross yet for the symbol;
   4. a better price on its side, book crossed at that moment;
   5. a better price on its side, book not crossed;
   6. best price but not first, message `C`;
   7. best price but not first, message `E`: unexplained.
5. **Independent book.** A fresh agent that has not seen the C++ writes a Python parser and book from the
   spec. Full books, order by order in queue order (reference and remaining shares), are compared for
   AAPL MSFT AMZN FB GOOGL INTC CSCO NVDA AMD QQQ SPY IWM BAC GE F T PFE XOM UBER SNAP at
   09:30:01, 09:35, 10:00, 11:00, 12:00, 13:00, 14:00, 15:00, 15:50 and 15:59:59. A snapshot at time T is
   the state after the last message with timestamp <= T.
6. **Reported:** messages per type, runtime, peak memory. Not a benchmark; the machine is busy.

The checks test the price-time rule and this book builder against what NASDAQ published. They do not run
`MatchingEngine`.

## Predictions (Nasdaq 07302019)

| Quantity | Prediction | Reason |
|---|---|---|
| Total messages | 260M to 310M | 3.66 GB gzip; full Nasdaq days run about 13 compressed bytes per message |
| Share A / D / U | 40-47% / 38-45% / 5-10% | most displayed orders are cancelled unfilled, and market makers reprice with U |
| Share E | 1.5-3.5% | few orders ever trade |
| O and N messages | 0 and 0 | O was added to the spec in 2023; the RPI programme (N) ended in 2014 (p.22) |
| Unknown types, wrong lengths | 0 | 5.0 layouts have not changed for existing types since 2019 |
| End marker present | yes | complete published file |
| Integrity violations (all four) | 0 | a published, sequenced exchange feed |
| Symbols failing conservation | 0 | follows from zero violations |
| Crossed episodes, state T and after opening cross | under 100 | Nasdaq does not leave its own displayed book crossed |
| Locked episodes, state T and after opening cross | under 1,000 | locking the displayed book is as unlikely, but hidden-order repricing edge cases exist |
| Priority rate, E | above 99.5% | Nasdaq matches by price, then display, then time |
| Priority rate, C | below 95% | C covers executions away from the display price, including cross executions |
| Priority rate, E and C together | above 99% | E far outnumbers C |
| Largest miss cause | `C` non-printable | cross executions do not follow displayed time order |
| Independent snapshot mismatches | 0 of 200 books | both sides implement the same few book messages |
| Runtime, gzip pipe plus checker | 2 to 8 minutes | about 9 GB unpacked, one hash lookup per message |
| Peak memory of the checker | under 600 MB | a few million live orders at about 100 bytes |
| Symbols in the directory | 8,000 to 9,500 | all Nasdaq, NYSE, Arca and Cboe listings plus test symbols |

---

## 2026-12-23: status, real day not yet run

No NASDAQ data file has been downloaded, so checks 1-6 have no results and no prediction is tested yet.
The task requires 15 GB of free disk before downloading; the machine had 15.5 GB when work started and
12.8 GB once the code was ready. The disk is shared and the cause of the fall is not confirmed (swap grew by
a 1 GB file in that time, which explains only part of it).

Done without data: tests on hand-made messages (Release, ASan + UBSan), a truncation and corruption fuzz,
and the Python book (`tests/itch50_independent.py`, written by a separate agent from the spec only) giving
identical snapshots to the C++ book on five made-up days (`tests/itch50_synthetic.py`). Made-up days test
that the two books agree with each other, not that either agrees with NASDAQ.

### Run (from `engine/`, with at least 15 GB free)

```sh
D=~/alphacore-wt/itch-data; mkdir -p $D
F='07302019.NASDAQ_ITCH50.gz'; U='https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH'
curl -C - -o $D/$F $U/$F && curl -o $D/$F.md5sum $U/$F.md5sum
grep -qi "$(md5 -q $D/$F)" $D/$F.md5sum && echo md5 ok || echo MD5 MISMATCH
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build --target itch50_check
set -o pipefail
gzip -dc $D/$F | /usr/bin/time -l build/itch50_check $D/snap_cpp.txt $D/detail.log | tee $D/results.txt
gzip -dc $D/$F | python3 -I tests/itch50_independent.py $D/snap_py.txt && cmp $D/snap_cpp.txt $D/snap_py.txt
```

The development file is `Nasdaq%20BX%20ITCH/20190730.BX_ITCH_50.gz` (391 MB), run the same way.

## 2026-12-23: development day run (BX 20190730); check day not run

Work stopped before the check day, so the predictions above are still untested.

Deviations: both published `.md5sum` files return 404, so the file was checked by size (391,242,214 bytes,
as listed) and gzip CRC. The BX file has no zero-length end record; it ends on System Event `C`, "End of
Messages". The run appended the two bytes on the pipe: `(gzip -dc $F && printf '\0\0') | ...`.

| BX 20190730 | |
|---|---|
| messages | 28,734,686 |
| types | A 10,580,123; F 49,470; E 679,389; C 2,304; X 299,199; D 10,164,658; U 2,046,443; P 243,778; R 8,849; H 8,867; Y 8,959; L 5,936; N 4,636,704; S 6; V 1 |
| unknown type, wrong length | 0, 0 |
| integrity violations (all four), time going backwards | 0, 0 |
| unbalanced symbols | 0 |
| shares added / executed / cancelled / deleted / replaced / left | 8,425,926,953 / 79,037,316 / 134,283,869 / 6,401,720,135 / 1,810,885,633 / 0 |
| peak live orders | 67,283 |
| E in 09:30-16:00: first at best | 678,158 of 678,158 |
| C in 09:30-16:00: first at best | 1,636 of 2,300; all 664 misses fall under "no opening cross", as BX sends no `Q` |
| crossed, locked | 0, 0 |
| Python book against C++ | identical, 4,177 order lines |
| C++ time, peak memory | 6.12 s, 19.8 MB |
