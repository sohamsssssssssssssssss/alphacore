"""Feasibility sample check for a point-in-time Nifty 500 universe (read-only).

Reads only the raw official files in data_snapshots/pit-universe/raw/ and prints the
numbers quoted in FEASIBILITY.md. No backtest, no strategy code.
Run: python3.11 research/universe/check_sample.py   (needs pypdf; 7.0.1 was used)
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

import pypdf

RAW = Path(__file__).resolve().parents[2] / "data_snapshots" / "pit-universe" / "raw"
ROW = re.compile(r"^([A-Z0-9][A-Z0-9&\-]*)\s+\S.*\s[\d.]+$")  # symbol, name..., trailing number
NOTICE_ROW = re.compile(r"^\s*\d+\s+.*?\s([A-Z0-9&\-]{2,})\s*$", re.M)  # "1 Company Ltd. SYMBOL"


def pdf_text(data: bytes) -> str:
    return "\n".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(data)).pages)


def monthly_list(month: str) -> tuple[str, list[str]]:
    """Symbols of the CNX/Nifty 500 file inside indices_data<month>.zip, with its as-of date."""
    z = zipfile.ZipFile(RAW / f"indices_data{month}.zip")
    name = next(n for n in z.namelist() if re.search(r"(cnx|nifty)_?500_", n, re.I))
    data = z.read(name)
    if name.endswith(".csv"):
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
        return ",".join(sorted({r["Date"] for r in rows})), [r["Symbol"].strip() for r in rows]
    lines = [l.strip() for l in pdf_text(data).splitlines()]
    asof = next(l for l in lines if re.match(r"^[A-Z][a-z]+ \d\d?, \d{4}$", l))
    syms = [m.group(1) for l in lines if not l.startswith(("Symbol", "Constituents")) and (m := ROW.match(l))]
    return asof, syms


def notice_changes(date: str, header: str) -> tuple[set[str], set[str]]:
    """(excluded, included) symbols in the section of press release ind_prs<date>.pdf that starts with header."""
    t = pdf_text((RAW / f"ind_prs{date}.pdf").read_bytes())
    sec = re.search(r"\d+\)\s*" + re.escape(header) + r"[^\n]*\n(.*?)(?=\n\s*\d+\)\s*(?:NIFTY|Nifty)|\Z)", t, re.S)
    out, inc = re.split(r"being included", sec.group(1))
    return set(NOTICE_ROW.findall(out)), set(NOTICE_ROW.findall(inc))


def symbol_changes() -> dict[str, tuple[str, str]]:
    with open(RAW / "symbolchange.csv", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))[1:]
    return {r[1].strip(): (r[2].strip(), r[3].strip()) for r in rows if len(r) >= 4}


def main() -> None:
    lists = {}
    for m in ["Apr2013", "May2013", "Aug2017", "Sep2017", "Feb2022", "Mar2022"]:
        asof, syms = monthly_list(m)
        lists[m] = set(syms)
        print(f"{m}: as of {asof}: {len(syms)} rows, {len(set(syms))} unique")

    a, b = lists["Apr2013"], lists["May2013"]
    print(f"\nApr2013 -> May2013: common {len(a & b)}, out {sorted(a - b)}, in {sorted(b - a)}")

    print("\nConsistency check: Aug2017 list + notices 28082017 and 29082017 (Nifty 500 section) vs Sep2017 list")
    out1, in1 = notice_changes("28082017", "NIFTY 500 Index")
    out2, in2 = notice_changes("29082017", "NIFTY 500 Index")
    out, inc = out1 | out2, in1 | in2
    aug, sep = lists["Aug2017"], lists["Sep2017"]
    print(f"  notice 28082017: {len(out1)} out, {len(in1)} in; notice 29082017: {out2} out, {in2} in")
    print(f"  excluded but not in Aug list: {sorted(out - aug)}; included but already in Aug list: {sorted(inc & aug)}")
    pred = (aug - out) | inc
    print(f"  predicted {len(pred)}, actual {len(sep)}, matching {len(pred & sep)}")
    print(f"  predicted not actual: {sorted(pred - sep)}; actual not predicted: {sorted(sep - pred)}")
    sc = symbol_changes()
    renamed = {sc[s][0] if s in sc and sc[s][1].endswith("-SEP-2017") else s for s in pred}
    for s in sorted(pred - sep):
        print(f"  symbolchange.csv: {s} -> {sc.get(s)}")
    print(f"  after official symbol changes: matching {len(renamed & sep)} of {len(sep)}")

    feb, mar = lists["Feb2022"], lists["Mar2022"]
    print(f"\nFeb2022 -> Mar2022 (no Nifty 500 notice found): common {len(feb & mar)}, out {len(feb - mar)}, in {len(mar - feb)}")
    print(f"  out: {sorted(feb - mar)}\n  in:  {sorted(mar - feb)}")
    print(f"  symbolchange.csv CADILAHC: {sc.get('CADILAHC')}")

    o26, i26 = notice_changes("23022026", "Nifty 500")
    print(f"\nNotice 23022026 Nifty 500 section: {len(o26)} out, {len(i26)} in (symbols present)")


if __name__ == "__main__":
    main()
