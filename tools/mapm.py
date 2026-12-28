"""Move a mutant of 7d7f894 to the same expression in the fixed code; None if the fix rewrote that line."""
import difflib, functools, subprocess
R = "/home/user/alphacore"
show = functools.lru_cache(None)(lambda rev, f: subprocess.run(["git", "-C", R, "show", f"{rev}:{f}"], capture_output=True, check=True).stdout)
@functools.lru_cache(None)
def blocks(f, rev):
    o, n = show("7d7f894", f).splitlines(keepends=True), show(rev, f).splitlines(keepends=True)
    def off(ls):
        out = [0]
        for l in ls: out.append(out[-1] + len(l))
        return out
    po, pn = off(o), off(n)
    return [(po[i], po[i + k], pn[j] - po[i]) for i, j, k in difflib.SequenceMatcher(None, o, n, autojunk=False).get_matching_blocks()]
def move(m, rev="HEAD"):
    for lo, hi, d in blocks(m["file"], rev):
        if lo <= m["a"] and m["b"] <= hi:
            x = {**m, "a": m["a"] + d, "b": m["b"] + d}
            assert show(rev, m["file"])[x["a"]:x["b"]].decode() == m["old"]; return x
    return None
if __name__ == "__main__":
    import json
    ms = [json.loads(l) for l in open("core.jsonl")]
    print("rewritten by a fix:", [m["id"] for m in ms if move(m) is None])
