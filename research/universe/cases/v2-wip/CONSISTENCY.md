# Consistency pass: one rule per field, applied to all 147 cases
Follow PROTOCOL.md (hard rules, tools, all Conventions). Read only PROTOCOL.md, this file, tmp/consistency/, tools/, sources/. No claude-mem, no memory search.
Input tmp/consistency/in.jsonl: per case, the current value and source of a few fields and the dated events. Different referees applied the conventions differently; make each of YOUR fields follow them in every case.
- announced_date: date of the earliest official document announcing the event named in event_type (not a later procedural step). A notice that only proposes or shows cause is not an announcement of the event; an announcement that the company itself decided or a tribunal/regulator ordered is. State in why which document you took.
- event_type: official documents support both a delisting and a liquidation/insolvency label and none ranks them -> DISPUTED (then announced_date is DISPUTED too).
Write one line ONLY where the value must change (or must become DISPUTED), to the output file you were given:
{"id","field","verdict":"settled"|"DISPUTED","value","url","page","quote","why"}
The quote must be on the cited page. Never infer, compute or guess; "not found" stays a valid value. Append immediately as you go, and append each finished case id to the progress file you were given (skip ids already there). Then run tools/venv/bin/python -I tools/quotecheck.py <output>.
