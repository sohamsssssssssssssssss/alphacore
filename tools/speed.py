"""Writes the same archive bytes faster: the previous close is found by bisection, not by a scan of every day. Test helper only."""
import sys
for p in sys.argv[1:]:
    s=open(p).read(); o='''            earlier = [d for d in by_day if d < day]
            prev = by_day[max(earlier)] if earlier else by_day[day]
'''
    assert s.count(o)==1
    s=s.replace(o,'''            hit = _DAYS.get(id(by_day))
            if hit is None or hit[0] is not by_day or len(hit[1]) != len(by_day):
                if len(_DAYS) > 300: _DAYS.clear()
                hit = _DAYS[id(by_day)] = by_day, sorted(by_day)
            k = bisect_left(hit[1], day)
            prev = by_day[hit[1][k - 1]] if k else by_day[day]
''').replace("import hashlib\n","import hashlib\nfrom bisect import bisect_left\n_DAYS = {}\n",1)
    open(p,"w").write(s)
