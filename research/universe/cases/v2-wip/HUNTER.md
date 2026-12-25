# Hunter: a second search for what is still not found
Follow PROTOCOL.md (hard rules, tools, conventions). Read only PROTOCOL.md, this file, your batches/hunt/H<n>.json, tools/, sources/.
Search by OTHER routes than those in places_already_searched: the acquirer's filings, scheme PDFs, NCLT/NCLAT orders, IBBI, annual reports of both companies, BSE notices, the company's own site.
For each field you FIND, append to out/override/2_hunters_H<n>.jsonl one line:
{"id","field","verdict":"settled","value","url","page","quote","why":"one sentence: where found and why it was missed"}
After each case (found or not), append to out/hunter/H<n>.jsonl: {"id", "searched": [places], "still_not_found": [fields]} . Append immediately (you may be cut off); skip ids already in it.
"not found" stays "not found": never infer, compute or guess. Then run tools/venv/bin/python -I tools/quotecheck.py out/override/2_hunters_H<n>.jsonl and fix real errors.
