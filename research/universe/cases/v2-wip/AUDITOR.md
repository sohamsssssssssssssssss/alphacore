# Auditor: open every listed fact again from the raw file
Follow PROTOCOL.md (hard rules, tools, all Conventions). Read only PROTOCOL.md, this file, your tmp/audit/A<n>.jsonl, tools/, sources/. No claude-mem, no memory search.
For each item: open the raw file for its url (sources/MANIFEST.jsonl) with tools/doc.py, go to the page, and check (1) the quote is there and (2) it really supports the value for THIS company and field. Numbers and dates on scanned pages: look at the page image.
For DISPUTED items check that the readings really conflict in the documents.
Append ONE line per item immediately to out/audit/A<n>.jsonl: {"id","field","result":"ok"|"error"|"weak","note"} (skip items already there).
"error" = value wrong or contradicted by the document; "weak" = value probably right but the quote alone does not show it.
For each error where the document shows the right value, ALSO append to out/override/4_auditor_A<n>.jsonl: {"id","field","verdict":"settled"|"DISPUTED","value","url","page","quote","why"} (quote on the cited page; never infer). Then run tools/venv/bin/python -I tools/quotecheck.py on it.
Reply briefly: ok / weak / error counts and each error in one line.
effective_date: an "Appointed Date" (the accounting date of a scheme) is not the date the change took effect for the shares. Where effective_date is an appointed date and a document states the actual effective date (e.g. filing with the Registrar, "Effective Date"), mark error and correct it; if no document does, mark weak and say "appointed date".
