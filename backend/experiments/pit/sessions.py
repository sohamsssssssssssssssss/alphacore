"""The common session calendar (PIT Amendment 2 §5)."""
from __future__ import annotations

from datetime import timedelta

from .aborts import PitAbort, Problem, Reason


def build_sessions(file_days, holidays, start, end):
    """Weekdays with an official file. A weekday with neither a file nor a sourced circular stops the run."""
    sessions, missing, day = [], [], start
    while day <= end:
        if day.weekday() < 5:
            if day in file_days:
                sessions.append(day)
            elif not holidays.get(day):
                missing.append(day)
        day += timedelta(days=1)
    if missing:
        raise PitAbort([Problem(Reason.MISSING_FILE, f"no bhavcopy and no holiday circular for {d}", on=d)
                        for d in missing])
    return sessions


def check_coverage(closes, sessions, explained):
    """closes: symbol -> dates with a close. 'Listed' is first to last observed close (protocol §3)."""
    spans = {s: (min(d), max(d)) for s, d in closes.items() if d}
    low = []
    for day in sessions:
        listed = [s for s, (first, last) in spans.items() if first <= day <= last]
        present = sum(day in closes[s] for s in listed)
        if 2 * present < len(listed) and day not in explained:
            low.append(Problem(Reason.LOW_COVERAGE, f"{present} of {len(listed)} listed names have a close", on=day))
    if low:
        raise PitAbort(low)




def weekend_file_between(file_days, after, before):
    """A weekend special-session file between two sessions (A2 does not say whether its close counts)."""
    return any(after < d < before and d.weekday() >= 5 for d in file_days)
