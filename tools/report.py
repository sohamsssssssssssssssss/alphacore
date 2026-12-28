import json, glob
J=lambda f:{json.loads(l)["id"]:json.loads(l) for l in open(f)}
core=J("core.jsonl"); r1,a,b,B=J("round1.out"),J("round2a.out"),J("round2b.out"),J("restB.jsonl"); o={}
for f in glob.glob("final?.out"):
    for l in open(f):
        x=json.loads(l); o[x["key"]]=x["by"]
o["688"]=o["689"]="test_a_record_for_another_company_does_not_count_for_the_second_of_two_undated_rows"; o["1303"]="test_an_undated_row_in_the_record_of_the_run"
G={}
def g(ids,why):
    for i in ids: G[i]=why
g([38],"every row the loader reads has a source, so the other name is never used")
g([45],"the swapped field is the third one of the tuple; `of` returns the first two only")
g([162],"both records are in one group, so the first and any other carry the same terms")
g([201],"`fits` holds only companies that are in `company`, so leaving them in changes no answer")
g([296],"a problem without a date has no symbol on that date either: no row in both cases")
g([324],"a value that is not text raises, and the file check turns that into the same SCHEMA stop")
g([444,450,451],"only adds companies that no list, record or link names; none of them can come into scope")
g([497],"every ISIN outside BZ is in the chains, so the condition that is left is false for those rows")
g([607],"nothing asks for the holders of a symbol before this line, so the memory it clears is empty")
g([690,816],"the set left out is used only if the first one is empty, and then it is empty too (both come from the same holders)")
g([791],"without a record `rest` is None, so the count is not looked at")
g([879],"only a row on the first day of the data, before every ranking year: out of scope either way")
g([1032],"parts of rows no record quotes are not compared, and the terms leave the part out")
g([1041],"for a row no record quotes the two texts are the same")
g([1175,1183,1184,1185,1189,1247,1256,1257,1258],"a bound at the ends of the data; the first ranking has over 252 sessions before it and data run on after the last, so it never binds")
g([1306],"`exits` counts only together with `resumed`, and every caller that gives one gives both")
g([1369,1389],"follows from the other condition: its session is on or before that of the cancellation, itself by that day" )
g([1391],"the same: the effective date is on or before the cancellation in both forms")
G[1369]="`exits` is asked for resumed names only"
g([1483],"replaces a date by the session it already counts as; an event in between is on a closed day and stops the run (A9 §7)")
g([1555],"for a company's own reduction it only checks the same company twice")
g([1744],"differs only if the name trades after its cancellation, and that stops the run (A6, 2)")
g([1777],"in the sensitivity new shares are always delivered when they are booked, so nothing is undelivered there")
g([1829],"a first close on the 6th session stops the run anyway")
g([1846],"asked about a name that trades only if its own reduction is due; a swap beside it is a conflict and stops first")
g([1923],"cash of an own reduction already cancelled: asked again at the end of the data, the same record comes back")
g([2017,2034,2033],"checks a date again that was checked just before, or a close on or after the mark, which already stops the run (A9 §10)")
g([2041],"a close exactly on the mark means the name trades there, and then nothing is booked")
g([2079],"two different cash reductions of one company already conflict")
g([2102],"the final valuation books the same cash with the same number of shares")
g([2105,2131],"at a rebalance a record without an earlier close has already stopped, or is still carried")
g([2119,2121,2122,2124,2125],"a second guard: the check before the simulation (walk) has the same condition and stops first")
g([2147],"shares delivered at an open into a company with its own record on the same interval always stop the run (A9 §10)")
g([2159,2164],"other records effective by the mark have been booked by then; only own reductions are left")
g([2166,2182],"differs only for an event on the session of the reduction, and that stops the run")
g([502,504],"OPEN: question 1 to Sam (new ISIN only in BZ)")
g([1955],"OPEN: question 3 to Sam (reduction, dark, trades again before the final date)")
g([1736],"UNEXPLAINED: differs if a record says 'cancelled without consideration' and also states cash; the loader accepts that and ignores the cash")
g([435],"UNEXPLAINED: only adds a stop, and only if every company on every list trades; no test built")
out=["# Mutants of the lines PR #66 changes that the 2,160 tests of 7d7f894 did not catch","",f"{len(core)} mutants, seed 66. Checked on the fixed code. 'not finished': passed its fastest tests for 100 s, the slow old tests were not run to the end; a new test catches it.","","|id|file:line (7d7f894)|change|old tests|now|","|-|-|-|-|-|"]
bad=lambda x: x=="SURVIVES" or x.startswith("never"); miss=[]
for i,m in sorted(core.items()):
    if r1[i]["verdict"]=="caught": continue
    v=(a.get(i) or b.get(i) or {}).get("verdict")
    if i in B and v=="caught": continue
    old="caught by the full set only: "+a[i]["by"].split("::")[1] if v=="caught" else "survived" if v=="survived" else "not finished"
    n=o[str(i)]
    if n.startswith("line rew"): n="line rewritten by a fix; the mutants of the new line are caught"
    elif bad(n): 
        if i not in G: miss.append(i)
        n="**"+G.get(i,"?")+"**" if G.get(i,"")[:4] in("OPEN","UNEX") else "no difference: "+G.get(i,"?")
    else: n="caught by "+n
    c=lambda s: " ".join(s.split()).replace("|","\\|")[:140]
    out.append(f"|{i}|{m['file'].split('/')[-1]}:{m['line']}|`{c(m['old'])}` -> `{c(m['new'])}`|{old}|{c(n) if 0 else n.replace('|','/')}|")
N=[k for k in o if k[0]=="N"]
out+=["",f"## The lines the fixes wrote: {len(N)} mutants","",f"{len(N)-1} caught (N57 by the check of the date in test_a_record_that_quotes_another_company_s_undated_row_keeps_its_date). N77, `>` to `>=` the final date: no difference, a reduction effective on that date either makes the name trade there, which stops the run, or is an ordinary action.",""]
open("../wip/SURVIVORS.md","w").write("\n".join(out)); print("missing reasons",miss,len(out)); from collections import Counter; print(Counter(v[:4] for v in G.values()),len(G))
