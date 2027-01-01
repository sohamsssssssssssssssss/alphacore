# Forward plan, amendment 3

Written 2027-01-01, after the December 2026 mark. Applies to publishing only.

## What happened on 31 December 2026

After `log` wrote `2026-12.json` and updated `MANIFEST.jsonl`, `publish` refused because `git()` stripped the leading space from `git status --porcelain`, turning `" M research/..."` into `"M research/..."` so `mark_guard` read the path as `esearch/...` and rejected the month's own `MANIFEST.jsonl`. Workaround: `git add research/momentum/forward/MANIFEST.jsonl`, then `log --publish 2026-12`. Log content and lateness were unaffected (receipt `2026-12-31T16:33:00Z`).

## Retry rule for `publish`

In `publish` only, `HEAD` may be ahead of `origin/main` if every extra commit (`origin/main..HEAD`) changes nothing outside that month's three allowed files (`YYYY-MM.json`, `YYYY-MM.receipt.json`, `MANIFEST.jsonl`). Behind or diverged `HEAD` still refuses. Retrying `log --publish` after a failed commit or failed push (log or receipt) must succeed without rewriting the log or duplicating commits. `log` (before writing) and `mark` keep the strict `HEAD == origin/main` check. Selection, prices, fills, costs, lateness, and accounts are unchanged.
