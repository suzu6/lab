from oc import *
from concurrent.futures import ThreadPoolExecutor as T
def go(k):
    n, kw = k; r = oc_run(limit=180, **kw); json.dump(r, open(W / f"{n}.json", "w"), indent=1); print(n, r, flush=True)
with T(2) as ex: list(ex.map(go, [("oc-1.18.33-hard180", dict(context=30000, hard=30000)), ("oc-1.18.33-text180", dict(context=8000, output=8000, textOnly=True))]))
