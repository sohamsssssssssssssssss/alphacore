# Case document swarm: progress (lead reads this first on "continue")
Source: origin/main c05b0b8, research/universe/cases (copied to input/). PR #58 Amendment 9 read via API for terms_dated meaning.
Restart: read this, PROTOCOL.md; finder/checker outputs are out/<stage>/B??.jsonl (append per case; skip ids already there).
Per batch: finder -> `tools/venv/bin/python -I tools/validate.py out/finder/BNN.jsonl` -> `python3 -I tools/checker_input.py BNN` -> checker -> validate -> compare -> referee. Then hunters, auditor, build outputs.
Max 6 agents at once. All network via tools/fetch.py. Prefetch of old source URLs: out/prefetch.log.

| batch | finder | checker | referee |
|---|---|---|---|
| B01-B07 | done | done | done |
| B08-B12 | partial (see RESUME.md) | | |
| B13-B15 | not started | | |

STOPPED by the user 2026-12-25. No agents or background runs left. RESUME.md has the counts.

2026-12-25: usage limit hit while B02-B07 finders ran (51 cases on disk incl. B01). After reset, finders resumed by message; they skip ids already written.

After all referees: ONE consistency agent re-judges announced_date and event_type across all batches (referees differed: B01 disputed an ambiguous announced_date, B03 picked the first announcement).
 announced_date = date of the earliest official document announcing the event named in event_type (not a later procedural step). event_type: if official documents support both a delisting and a liquidation/insolvency label and none ranks them, DISPUTED.
 Consistency pass also covers shares_available_date = date the new shares were admitted to dealings (credit date goes in `why`).
