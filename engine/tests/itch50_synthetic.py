"""A random, valid, made-up ITCH 5.0 day on stdout (BinaryFILE framing). No NASDAQ data.

Used to compare the C++ book with the independent Python one: python3 itch50_synthetic.py [seed] [messages]
"""
import random
import struct
import sys

# Some of the symbols itch50_check snapshots, and one it does not.
SYMBOLS = ["AAPL", "MSFT", "SPY", "SNAP", "F", "ZZZZ"]


def header(kind, locate, ts):
    return kind.encode() + struct.pack(">HH", locate, 0) + ts.to_bytes(6, "big")


def main(seed=1, count=50000):
    rng = random.Random(seed)
    out = sys.stdout.buffer

    def emit(message):
        out.write(struct.pack(">H", len(message)) + message)

    for locate, name in enumerate(SYMBOLS, 1):
        stock = name.ljust(8).encode()
        directory = bytearray(header("R", locate, 1) + stock + b" " * 20)
        directory[29:30] = b"P"
        emit(bytes(directory))
        emit(header("H", locate, 1) + stock + b"T     ")

    live = {}  # reference -> [locate, side, shares]
    next_ref = 1
    # Spread over 09:30:00-16:00:00 so every snapshot time has something before it.
    start, end = 34_200_000_000_000, 57_600_000_000_000
    for i in range(count):
        ts = start + (end - start) * i // count
        choice = rng.random()
        if choice < 0.45 or len(live) < 50:
            locate = rng.randrange(1, len(SYMBOLS) + 1)
            side = rng.choice("BS")
            shares = rng.randrange(1, 500)
            price = (rng.randrange(990, 1001) if side == "B" else rng.randrange(1000, 1011)) * 100
            kind = rng.choice("AAAF")
            message = header(kind, locate, ts) + struct.pack(">Q", next_ref) + side.encode()
            message += struct.pack(">I", shares) + SYMBOLS[locate - 1].ljust(8).encode() + struct.pack(">I", price)
            emit(message + (b"MPID" if kind == "F" else b""))
            live[next_ref] = [locate, side, shares]
            next_ref += 1
            continue
        ref = rng.choice(list(live)) if len(live) < 2000 else next(iter(live))
        locate, side, shares = live[ref]
        part = rng.randrange(1, shares + 1)
        if choice < 0.65:
            kind = rng.choice("EEC")
            message = header(kind, locate, ts) + struct.pack(">QIQ", ref, part, i)
            if kind == "C":
                message += rng.choice(b"YN").to_bytes(1, "big") + struct.pack(">I", 100000)
            emit(message)
        elif choice < 0.75:
            emit(header("X", locate, ts) + struct.pack(">QI", ref, part))
        elif choice < 0.90:
            part = shares
            emit(header("D", locate, ts) + struct.pack(">Q", ref))
        else:
            new_shares = rng.randrange(1, 500)
            price = (rng.randrange(990, 1001) if side == "B" else rng.randrange(1000, 1011)) * 100
            emit(header("U", locate, ts) + struct.pack(">QQII", ref, next_ref, new_shares, price))
            del live[ref]
            live[next_ref] = [locate, side, new_shares]
            next_ref += 1
            continue
        live[ref][2] -= part
        if live[ref][2] == 0:
            del live[ref]
    out.write(b"\x00\x00")


if __name__ == "__main__":
    main(*(int(a) for a in sys.argv[1:]))
