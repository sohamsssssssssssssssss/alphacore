import datetime, enum, json, os
from pathlib import Path
seen, ctx, evals = {}, "", {}
STILL = (bool, int, float, str, type(None), datetime.date, enum.Enum)
def start(name):
    global ctx, current
    ctx = name; current = seen.setdefault(name, set())
start("")
def hit(ids): current.update(ids)
def same(a, b, alias):
    if a is b: return True
    if type(a) is not type(b): return False
    if isinstance(a, STILL): return a == b or a != a and b != b
    if type(a) is tuple: return len(a) == len(b) and all(same(x, y, alias) for x, y in zip(a, b))
    return False  # a mutable value that is not the same object: count it as different
def cmp(ids, orig, *others):
    todo = [(i, al, f) for (i, al), f in zip(ids, others) if i not in current]
    if not todo: return orig()
    try: value, exc = orig(), None
    except Exception as x: value, exc = None, x
    for i, al, f in todo:
        try: ok = exc is None and same(value, f(), al)
        except Exception as x: ok = exc is not None and type(x) is type(exc) and str(x) == str(exc)
        if not ok: current.add(i)
    if exc is not None: raise exc
    return value
def save(out): Path(out + "." + str(os.getpid())).write_text(json.dumps({k: sorted(v) for k, v in seen.items()}))
