"""Deterministic mutant list for the lines of backend/experiments/pit that HEAD changes against main. gen.py REPO OUT"""
import ast, copy, json, re, subprocess, sys
from pathlib import Path
repo, out = Path(sys.argv[1]), sys.argv[2]
BASE = "origin/main"
PAIRS = [("old", "new"), ("effective", "suspended"), ("security", "acquirer"), ("start", "end"), ("before", "after"),
         ("mapped", "logged"), ("min", "max"), ("any", "all"), ("bisect_left", "bisect_right"), ("part", "row"),
         ("settled", "end"), ("rest", "purpose"), ("due", "records"), ("dark", "paid"), ("on", "day"), ("share_date", "effective"),
         ("terms_dated", "effective"), ("cash_date", "share_date"), ("ends", "day"), ("quoted", "unquoted"), ("sessions", "days"),
         ("s", "who"), ("first", "last"), ("symbol", "security"), ("found", "fits"), ("words", "purpose"), ("among", "found"),
         ("said", "means"), ("source", "purpose"), ("record", "claim"), ("listing_date", "effective"), ("typed", "exported")]
SWAP = {}
for a, b in PAIRS:
    SWAP.setdefault(a, []).append(b); SWAP.setdefault(b, []).append(a)
CMP = {ast.Lt: [ast.LtE, ast.GtE], ast.LtE: [ast.Lt, ast.Gt], ast.Gt: [ast.GtE, ast.LtE], ast.GtE: [ast.Gt, ast.Lt],
       ast.Eq: [ast.NotEq], ast.NotEq: [ast.Eq], ast.In: [ast.NotIn], ast.NotIn: [ast.In], ast.Is: [ast.IsNot], ast.IsNot: [ast.Is]}
BIN = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult}

def changed(path):
    d = subprocess.run(["git", "-C", repo, "diff", "-U0", BASE + "...HEAD", "--", path], capture_output=True, text=True, check=True).stdout
    s = set()
    for m in re.finditer(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", d, re.M):
        a, n = int(m[1]), int(m[2] or 1)
        s |= set(range(a, a + n))
    return s

result = []
for path in sorted(subprocess.run(["git", "-C", repo, "diff", "--name-only", BASE + "...HEAD", "--", "backend/experiments/pit"],
                                  capture_output=True, text=True, check=True).stdout.split()):
    src = (repo / path).read_text(); lines = changed(path); tree = ast.parse(src)
    enc = [l.encode() for l in src.splitlines(keepends=True)]; off = [0]
    for l in enc: off.append(off[-1] + len(l))
    raw = src.encode(); original = ast.dump(tree); seen = {}
    pos = lambda n: (off[n.lineno - 1] + n.col_offset, off[n.end_lineno - 1] + n.end_col_offset)
    scopes = [(n.lineno, n.end_lineno, n.name) for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
    def names_in(line):  # names known in the function around the line: a swap to an unknown one only crashes
        spans = [s for s in scopes if s[0] <= line <= s[1]]
        inside = min(spans, key=lambda s: s[1] - s[0]) if spans else (1, 10**9, "")
        return inside, spans
    known = {}
    def visible(line):
        inside, _ = names_in(line)
        outer = [s for s in scopes if s[0] <= line <= s[1]]
        top = max(outer, key=lambda s: s[1] - s[0]) if outer else (1, 10**9, "")
        if top not in known:
            known[top] = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and top[0] <= n.lineno <= top[1]} | \
                         {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg) and top[0] <= n.lineno <= top[1]}
        return known[top] | {"min", "max", "any", "all"}
    def add(kind, node, new, line=None, paren=True, stmt=False):
        line = line or node.lineno
        if line not in lines: return
        a, b = pos(node)
        text = new if isinstance(new, str) else ast.unparse(ast.fix_missing_locations(new))
        text = text.replace("\n", " ") if not stmt else text
        if paren and not stmt and not isinstance(node, (ast.Name, ast.Attribute, ast.Constant)): text = f"({text})"
        body = raw[:a] + text.encode() + raw[b:]
        try: d = ast.dump(ast.parse(body))
        except (SyntaxError, ValueError): return
        if d == original or d in seen: return
        seen[d] = 1
        name = next((s[2] for s in sorted(scopes, key=lambda s: s[1] - s[0]) if s[0] <= line <= s[1]), "<module>")
        result.append({"file": path, "line": line, "end_line": node.end_lineno, "func": name, "kind": kind, "a": a, "b": b,
                       "old": raw[a:b].decode(), "new": text, "span": [node.lineno, node.end_lineno], "stmt": bool(stmt)})
    parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    notes = set()  # annotations are never evaluated (from __future__ import annotations)
    for x in ast.walk(tree):
        for y in (getattr(x, "annotation", None), getattr(x, "returns", None)):
            if y is not None: notes |= set(ast.walk(y))
    for n in sorted((x for x in ast.walk(tree) if hasattr(x, "lineno")), key=lambda x: (x.lineno, x.col_offset, -(x.end_lineno), -x.end_col_offset, type(x).__name__)):
        if any(isinstance(p, ast.JoinedStr) for p in iter(lambda q=[n]: q.__setitem__(0, parents.get(q[0])) or q[0], None)): continue
        if n in notes: continue
        if isinstance(n, ast.Compare):
            for i, op in enumerate(n.ops):
                for new in CMP.get(type(op), []):
                    m = copy.deepcopy(n); m.ops[i] = new(); add("compare", n, m, n.comparators[i].lineno)
        elif isinstance(n, ast.BoolOp):
            m = copy.deepcopy(n); m.op = ast.Or() if isinstance(n.op, ast.And) else ast.And()
            add("and/or", n, m, next((v.lineno for v in n.values if v.lineno in lines), n.lineno))
            for i, v in enumerate(n.values):
                vals = [copy.deepcopy(x) for j, x in enumerate(n.values) if j != i]
                add("drop condition", n, vals[0] if len(vals) == 1 else ast.BoolOp(copy.deepcopy(n.op), vals), v.lineno)
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not): add("not", n, copy.deepcopy(n.operand))
        elif isinstance(n, ast.BinOp):
            if type(n.op) in BIN:
                m = copy.deepcopy(n); m.op = BIN[type(n.op)](); add("plus/minus", n, m, n.right.lineno)
            if isinstance(n.op, (ast.BitOr, ast.BitAnd)) or isinstance(n.op, ast.Sub) and not isinstance(n.right, ast.Constant):
                add("drop operand", n, copy.deepcopy(n.left), n.right.lineno)
                if not isinstance(n.op, ast.Sub): add("drop operand", n, copy.deepcopy(n.right), n.left.lineno)
        elif isinstance(n, ast.Constant) and type(n.value) in (int, bool):
            if type(n.value) is bool: add("flip constant", n, str(not n.value))
            else:
                neg = isinstance(parents[n], ast.UnaryOp) and isinstance(parents[n].op, ast.USub)
                add("off by one", n, str(n.value + 1))
                if not neg and n.value > 0: add("off by one", n, str(n.value - 1))
        elif isinstance(n, (ast.If, ast.While)):
            if not isinstance(n, ast.While): add("condition true", n.test, "True")
            add("condition false", n.test, "False")
        elif isinstance(n, ast.IfExp):
            add("condition true", n.test, "True"); add("condition false", n.test, "False")
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            for new in SWAP.get(n.id, []):
                if new in visible(n.lineno) or new.startswith("bisect"): add("swap name", n, new)
        elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load):
            for new in SWAP.get(n.attr, []):
                if new in ("old", "new", "effective", "suspended", "security", "acquirer", "share_date", "cash_date", "terms_dated", "listing_date", "part", "row"):
                    m = copy.deepcopy(n); m.attr = new; add("swap name", n, m, n.end_lineno)
        elif isinstance(n, ast.Call):
            for i in range(len(n.args) - 1):
                if all(isinstance(x, (ast.Name, ast.Attribute)) for x in n.args[i:i + 2]):
                    m = copy.deepcopy(n); m.args[i], m.args[i + 1] = m.args[i + 1], m.args[i]; add("swap arguments", n, m)
            if isinstance(parents[n], ast.Expr): add("remove statement", n, "None")
        elif isinstance(n, (ast.Raise, ast.Continue, ast.Break, ast.AugAssign)): add("remove statement", n, "pass", stmt=True)
        elif isinstance(n, ast.Return) and n.value is not None:
            if isinstance(parents[n], (ast.If, ast.For, ast.Try)): add("remove statement", n, "pass", stmt=True)
        elif isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store) and isinstance(parents[n], ast.Assign):
            add("remove statement", parents[n], "pass", stmt=True)
        if hasattr(n, "generators"):
            for g in n.generators:
                for t in g.ifs: add("drop filter", t, "True")
result.sort(key=lambda m: (m["file"], m["line"], m["a"], m["b"], m["kind"], m["new"]))
for i, m in enumerate(result): m["id"] = i
Path(out).write_text("".join(json.dumps(m) + "\n" for m in result))
from collections import Counter
print(len(result), Counter(m["kind"] for m in result), Counter(m["file"].split("/")[-1] for m in result))
