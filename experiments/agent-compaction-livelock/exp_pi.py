"""pi の境界を二分探索で測る。予測は模擬LLMの記録から先に計算し、測定と別に残す。"""
from pi import *
from concurrent.futures import ThreadPoolExecutor
import sys, math
v = sys.argv[1]
def bisect(f, lo, hi):   # f(lo)=loop, f(hi)=completed。完了する最小値を返す
    a, b = f(lo), f(hi); assert a["outcome"] == "loop" and b["outcome"] == "completed", (a, b)
    hist = [a, b]
    while hi - lo > 1:
        mid = (lo + hi) // 2; r = f(mid); hist.append(r)
        assert r["outcome"] in ("loop", "completed"), r
        if r["outcome"] == "completed": hi = mid
        else: lo = mid
    return hi, hist
def main_tokens(r, kind):
    return [x for x in rows(pathlib.Path(r["dir"]) / "llm.jsonl") if x["kind"] == kind]
def fresh():
    base = pi_run(version=v, window=200000)
    rd = main_tokens(base, "read")[-1]; E = rd["tokens"] + rd["out"] + math.ceil(32070 / 4)
    t, h = bisect(lambda w: pi_run(version=v, window=w, stop=LOOP), 40000, 46000)
    return dict(test="fresh window", predicted=E + 16384, observed=t, runs=len(h), hist=h)
def resumed(S):
    t, h = bisect(lambda w: pi_run(version=v, summary=S, resume_window=w, stop=LOOP), 40000, 60000)
    return dict(test=f"resumed window S={S}", observed=t, runs=len(h), hist=h)
def tail():
    t, h = bisect(lambda k: pi_run(version=v, keep=k, stop=LOOP), 20000, 26000)
    w = 3 * (math.ceil(32070 / 4) + 6)
    return dict(test="keepRecentTokens at 40k", three_files_and_calls=w, observed=t, runs=len(h), hist=h)
if __name__ == "__main__":
    which = sys.argv[2:]
    jobs = {"fresh": fresh, "tail": tail, **{f"r{s}": (lambda s=s: resumed(s)) for s in (800, 1600, 3200, 6400)}}
    def one(k):
        try: r = jobs[k]()
        except Exception as e: r = dict(error=repr(e)[:900])
        json.dump(r, open(W / f"pi-bounds-{v}-{k}.json", "w"), indent=1)
        print(v, k, {a: b for a, b in r.items() if a != "hist"}, flush=True)
    with ThreadPoolExecutor(2) as ex: list(ex.map(one, which))
