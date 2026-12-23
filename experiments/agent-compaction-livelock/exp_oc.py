"""使い方: python exp_oc.py <版> <window|hard|text|context> [窓]"""
from oc import *
import sys
v, what = sys.argv[1:3]
def bis(lo, hi, **k):
    f = lambda c: oc_run(version=v, context=c, limit=40, stop=OCLOOP, **k)
    a, b = f(lo), f(hi); h = [a, b]
    ok = lambda r: r["outcome"] == "completed"
    if ok(a) or not ok(b): return None, h
    while hi - lo > 1:
        mid = (lo + hi) // 2; r = f(mid); h.append(r); lo, hi = (lo, mid) if ok(r) else (mid, hi)
    return hi, h
if what == "window": t, h = bis(26000, 29000)
if what == "hard": h = [oc_run(version=v, context=30000, hard=30000, limit=25)]; t = None
if what == "text": h = [oc_run(version=v, context=c, output=8000, textOnly=True, limit=20, stop=OCLOOP) for c in (8000, 200000)]; t = None
if what == "context": what = sys.argv[3]; h = [oc_run(version=v, context=int(what), limit=60, stop=OCLOOP)]; t = None
json.dump(dict(test=what, version=v, observed=t, hist=h), open(W / f"oc-{v}-{what}.json", "w"), indent=1)
print(v, what, t, [(r["context"], r["outcome"], r["requests"], r["summaries"], r["reads"], r["repeats"], r["writes"], r["overflow"], r["end"]) for r in h], h[0]["dir"], flush=True)
