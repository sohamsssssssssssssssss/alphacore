"""instrument.py TREE MUTANTS: rewrite the files so that each mutated expression is evaluated beside the original, and
each test in which the two ever differ is recorded. A mutant whose expression never differs in a test cannot change it."""
import ast, json, sys
from pathlib import Path
tree, muts = Path(sys.argv[1]), [json.loads(l) for l in open(sys.argv[2])]
MUTATORS = {"pop", "append", "add", "extend", "setdefault", "update", "discard", "remove", "clear", "insert", "add_id", "own", "sort", "read", "open", "write_text", "__next__", "_append"}
report = {"compared": 0, "reached only": 0}
for file in sorted({m["file"] for m in muts}):
    path = tree / file; raw = path.read_bytes(); here = [m for m in muts if m["file"] == file]
    mod = ast.parse(raw); lines = raw.decode().splitlines(keepends=True); off = [0]
    for l in lines: off.append(off[-1] + len(l.encode()))
    nested = {}  # functions defined in functions: do they act on their surroundings?
    for f in ast.walk(mod):
        if isinstance(f, ast.FunctionDef):
            nested[f.name] = nested.get(f.name, False) or any(isinstance(x, (ast.Expr, ast.AugAssign, ast.Nonlocal)) and not (isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant)) or isinstance(x, ast.Subscript) and isinstance(x.ctx, ast.Store) for x in ast.walk(f))
    def impure(e):
        for x in ast.walk(e):
            if isinstance(x, (ast.NamedExpr, ast.Yield, ast.Await)): return True
            if isinstance(x, ast.Call):
                f = x.func; name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
                if name in MUTATORS or name == "next" and x.args and isinstance(x.args[0], ast.Name) or name == "attempt" or nested.get(name): return True
        return False
    by = {}
    for m in here: by.setdefault((m["a"], m["b"]), []).append(m)
    # wrap from the inside out; `piece` renders raw[a:b] with the wrappers inside it
    spans = sorted(by); starts = {}
    def piece(a, b, skip=None):
        out, i = b"", a
        for s in [s for s in spans if a <= s[0] and s[1] <= b and s != skip and not any(t != s and t != skip and a <= t[0] and t[1] <= b and t[0] <= s[0] and s[1] <= t[1] for t in spans)]:
            out += raw[i:s[0]] + wrapped(s); i = s[1]
        return out + raw[i:b]
    def wrapped(s):
        ms, inner = by[s], piece(*s, skip=s); st = [m for m in ms if m["stmt"]]; ex = [m for m in ms if not m["stmt"]]
        if st:
            report["reached only"] += len(st)
            assert not ex
            return b"_W_.hit(" + repr([m["id"] for m in st]).encode() + b"); " + inner
        e = ast.parse("(" + raw[s[0]:s[1]].decode() + ")", mode="eval").body
        pure = [m for m in ex if not impure(e) and not impure(ast.parse("(" + m["new"] + ")", mode="eval").body)] if not isinstance(e, ast.Call) or not impure(e) else []
        rest = [m for m in ex if m not in pure]
        if any(isinstance(x, ast.Starred) for x in ast.walk(e)) and isinstance(e, ast.Starred): pure, rest = [], ex
        report["compared"] += len(pure); report["reached only"] += len(rest)
        code = b"(" + inner + b")"
        if pure:
            code = (b"_W_.cmp(" + repr([(m["id"], m["kind"] in ("drop operand", "swap name")) for m in pure]).encode() + b", lambda: " + code
                    + b"".join(b", lambda: (" + m["new"].encode() + b")" for m in pure) + b")")
        if rest: code = b"(_W_.hit(" + repr([m["id"] for m in rest]).encode() + b") or " + code + b")"
        return code
    new = piece(0, len(raw)).decode()
    head = "from __future__ import annotations\n"
    new = new.replace(head, head + "import weakwatch as _W_\n", 1) if head in new else None
    if new is None:  # after the docstring
        t = piece(0, len(raw)); end = off[mod.body[0].end_lineno] if isinstance(mod.body[0], ast.Expr) else 0
        new = (t[:end] + b"import weakwatch as _W_\n" + t[end:]).decode()
    ast.parse(new); path.write_text(new)
print(report)
