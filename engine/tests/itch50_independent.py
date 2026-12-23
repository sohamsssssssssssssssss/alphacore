"""Displayed order book snapshots from a framed TotalView-ITCH 5.0 stream.

gzip -dc DAY.gz | python3 -I itch50_independent.py OUT.txt
"""
import os
import sys
from collections import Counter

SYMBOLS = ("AAPL MSFT AMZN FB GOOGL INTC CSCO NVDA AMD QQQ "
           "SPY IWM BAC GE F T PFE XOM UBER SNAP").split()
TIMES = ("09:30:01 09:35:00 10:00:00 11:00:00 12:00:00 "
         "13:00:00 14:00:00 15:00:00 15:50:00 15:59:59").split()
CHUNK = 1 << 22

# Payload length per message type: last field offset + length in the spec.
LENGTHS = {"S": 12, "R": 39, "H": 25, "Y": 20, "L": 26, "V": 35, "W": 12,
           "K": 28, "J": 35, "h": 21, "A": 36, "F": 40, "E": 31, "C": 36,
           "X": 23, "D": 19, "U": 35, "P": 44, "Q": 40, "B": 19, "I": 50,
           "N": 20, "O": 48}


def nanos(hms):
    h, m, s = map(int, hms.split(":"))
    return (h * 3600 + m * 60 + s) * 10**9


def run(stream, out):
    length_of = [0] * 256
    for t, n in LENGTHS.items():
        length_of[ord(t)] = n
    counts = [0] * 256
    anomalies = Counter()

    # One dict per symbol: ref -> [side, price, shares]. Insertion order is
    # queue order: reductions mutate in place, adds and replaces go to the end.
    books = [{} for _ in SYMBOLS]
    by_name = {s.ljust(8).encode(): books[i] for i, s in enumerate(SYMBOLS)}
    tracked = [None] * 65536          # stock locate -> that symbol's book

    times = [nanos(t) for t in TIMES]
    done = 0                          # snapshots written so far
    last_ts = 0
    u = int.from_bytes

    def snapshot():
        nonlocal done
        for name, book in zip(SYMBOLS, books):
            for side, sign in ((66, -1), (83, 1)):   # B high->low, S low->high
                rows = [(sign * o[1], ref, o) for ref, o in book.items() if o[0] == side]
                rows.sort(key=lambda r: r[0])        # stable: keeps queue order
                for _, ref, o in rows:
                    out.write("%s %s %c %d %d %d\n"
                              % (TIMES[done], name, side, o[1], ref, o[2]))
        done += 1

    def reduce(book, ref, shares):
        order = book.get(ref)
        if order is None:
            anomalies["unknown reference"] += 1
            return
        if shares > order[2]:
            anomalies["execute/cancel exceeds remaining shares"] += 1
        order[2] -= shares
        if order[2] <= 0:
            del book[ref]

    def add(book, ref, side, price, shares):
        if ref in book:
            anomalies["duplicate reference"] += 1
        elif side not in (66, 83):
            anomalies["bad side"] += 1
        elif shares == 0:
            anomalies["zero-share order"] += 1
        else:
            book[ref] = [side, price, shares]

    buf = b""
    p = 0
    while True:
        size = len(buf)
        n = buf[p] << 8 | buf[p + 1] if size - p >= 2 else -1
        if n == 0:
            break
        if n < 0 or size - p < n + 2:
            more = stream.read(CHUNK)
            if not more:
                sys.exit("error: truncated input (EOF without end-of-session marker)")
            buf = buf[p:] + more
            p = 0
            continue
        t = buf[p + 2]
        if length_of[t] != n:
            sys.exit("error: message type %r with length %d (unknown type or wrong length), "
                     "after %d messages" % (chr(t), n, sum(counts)))
        counts[t] += 1
        start = p
        p += n + 2
        locate = buf[start + 3] << 8 | buf[start + 4]
        book = tracked[locate]
        if book is None:
            if t == 82:                                        # R
                book = by_name.get(buf[start + 13:start + 21])
                if book is not None:
                    tracked[locate] = book
                continue
            if t != 65 and t != 70:                            # A F
                continue
            book = by_name.get(buf[start + 26:start + 34])
            if book is None:
                continue
            anomalies["add for listed symbol before its directory message"] += 1
            tracked[locate] = book
        # Only these change the displayed book: A F E C X D U
        if t not in (65, 70, 69, 67, 88, 68, 85):
            if t == 82 and by_name.get(buf[start + 13:start + 21]) is not book:
                sys.exit("error: stock locate %d reassigned" % locate)
            continue

        ts = u(buf[start + 7:start + 13], "big")
        if ts < last_ts:
            anomalies["timestamp went backwards"] += 1
        last_ts = ts
        while done < len(times) and ts > times[done]:
            snapshot()

        ref = u(buf[start + 13:start + 21], "big")
        if t == 65 or t == 70:
            if by_name.get(buf[start + 26:start + 34]) is not book:
                anomalies["add symbol does not match stock locate"] += 1
                continue
            add(book, ref, buf[start + 21], u(buf[start + 34:start + 38], "big"),
                u(buf[start + 22:start + 26], "big"))
        elif t == 68:                                          # D
            if book.pop(ref, None) is None:
                anomalies["unknown reference"] += 1
        elif t == 85:                                          # U
            old = book.pop(ref, None)
            if old is None:
                anomalies["unknown reference"] += 1            # side unknown: cannot add
                continue
            add(book, u(buf[start + 21:start + 29], "big"), old[0],
                u(buf[start + 33:start + 37], "big"), u(buf[start + 29:start + 33], "big"))
        else:                                                  # E C X
            reduce(book, ref, u(buf[start + 21:start + 25], "big"))

    if len(buf) > p + 2 or stream.read(1):
        sys.exit("error: data after end-of-session marker")
    while done < len(times):
        snapshot()
    return {chr(t): c for t, c in enumerate(counts) if c}, anomalies


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: ... | python3 -I itch50_independent.py OUT.txt")
    tmp = sys.argv[1] + ".tmp"          # OUT appears only if the whole day parsed
    with open(tmp, "w") as out:
        counts, anomalies = run(sys.stdin.buffer, out)
    os.replace(tmp, sys.argv[1])
    for t, c in sorted(counts.items()):
        print("type %s: %d" % (t, c), file=sys.stderr)
    print("total messages: %d" % sum(counts.values()), file=sys.stderr)
    print("anomalies: %d" % sum(anomalies.values()), file=sys.stderr)
    for k, c in sorted(anomalies.items()):
        print("  %s: %d" % (k, c), file=sys.stderr)


if __name__ == "__main__":
    main()
