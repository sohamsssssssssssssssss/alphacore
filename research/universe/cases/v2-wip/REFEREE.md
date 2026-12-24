# Referee
Follow PROTOCOL.md (hard rules, tools, conventions). You may read ONLY PROTOCOL.md, this file, out/referee/<batch>_in.json, tools/ and sources/.
Each item gives unlabelled readings of one field (reading_A, reading_B, sometimes reading_C which is a bare value without a source). Open the documents, find the line that settles it, and quote it. If no document line settles it, verdict "DISPUTED" (value null) and say what each side rests on. Never pick by majority, never guess or compute.
Append one JSON line per ITEM to out/referee/<batch>.jsonl:
{"id","field", "verdict": "settled"|"DISPUTED", "value": final value (or "not found"/"not applicable"), "url","page","quote", "equivalent": true if the readings say the same thing in different words, "why": one sentence, including why any of the readings is wrong}
For share_events_listed_by_only_one, one line each with "field": "share_event", "value": the event object if a document shows it falls in the protocol's window and type, else "not applicable".
For field "basis": value = the official statement about the face value / share count, merged only if one quote supports it, else "not found".
