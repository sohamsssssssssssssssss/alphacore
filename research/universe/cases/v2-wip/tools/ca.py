#!/usr/bin/env python3
"""NSE corporate actions (cached yearly exports, 2011 to 23 Dec 2026). usage: python3 -I tools/ca.py SYMBOL_OR_NAME_REGEX [FROM_YEAR TO_YEAR]"""
import csv, json, pathlib, re, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
q = re.compile(sys.argv[1], re.I); lo, hi = (int(x) for x in sys.argv[2:4]) if len(sys.argv) > 3 else (2011, 2026)
for l in open(ROOT / "sources/MANIFEST.jsonl"):
    r = json.loads(l)
    m = re.search(r"corporateActions.*from_date=01-01-(\d{4})", r["url"])
    if not m or not lo <= int(m[1]) <= hi: continue
    for row in csv.DictReader(open(ROOT / r["file"], encoding="utf-8-sig", errors="replace")):
        if q.fullmatch(row["SYMBOL"]) or (len(q.pattern) > 4 and q.search(row["COMPANY NAME"])):
            print(f'{row["SYMBOL"]} | {row["SERIES"]} | {row["PURPOSE"].strip()} | FV {row["FACE VALUE"]} | ex {row["EX-DATE"]} | rec {row["RECORD DATE"]} | url={r["url"]}')
