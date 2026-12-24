"""opencode の境界を4分割で同時に絞る。"""
from oc import *
from concurrent.futures import ThreadPoolExecutor
import sys
v, lo, hi, hard = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4] == "hard"
hist = []
f = lambda c: oc_run(version=v, context=c, limit=40, stop=lambda rs: len([r for r in rs if r["kind"] == "summary"]) >= 8, hard=c if hard else None)
ok = lambda r: r["written"]
with ThreadPoolExecutor(3) as ex:
    while hi - lo > 1:
        pts = sorted({lo + (hi - lo) * i // 4 for i in (1, 2, 3)} - {lo, hi}); rs = list(ex.map(f, pts)); hist += rs
        for p, r in zip(pts, rs):
            print(p, r["outcome"], r["summaries"], r["repeats"], r["written"], r["end"], flush=True)
        good = [p for p, r in zip(pts, rs) if ok(r)]; hi = min(good + [hi]); lo = max([p for p in pts if p < hi] + [lo])
json.dump(dict(version=v, hard=hard, observed=hi, hist=hist), open(W / f"oc-{v}-window{'-hard' if hard else ''}.json", "w"), indent=1); print("OBS", v, hi)
