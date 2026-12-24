"""予測を先にファイルへ書き、そのあと測る。較正に使うのは版ごとに1回の実行だけ。"""
from pi import *
import random, sys, math
from concurrent.futures import ThreadPoolExecutor
v, seed = sys.argv[1], int(sys.argv[2])
cal = pi_run(version=v, window=200000)
p0 = [x for x in rows(pathlib.Path(cal["dir"]) / "llm.jsonl") if x["kind"] == "read"][0]["tokens"]   # 固定部 + 依頼文
rnd = random.Random(seed); cfgs = []
while len(cfgs) < 30:
    n = rnd.randint(2, 6); tok = [rnd.randint(1500, 11000) for _ in range(n)]
    R = rnd.randint(4000, 20000); keep = rnd.randint(4000, 40000)
    work = sum(t + 6 for t in tok); E = p0 + work
    W = R + int(E * rnd.uniform(0.6, 1.3))
    kept = work - 6   # 最初の読み取り結果から後ろまで
    if W - R < p0 + 400 + 200 + max(tok) + 1500: continue   # 1ファイルも入らない窓は対象外
    cfgs.append(dict(window=W, reserve=R, keep=keep, chars=[t * 4 for t in tok], pred="completed" if W >= R + E or keep > kept else "loop"))
json.dump(cfgs, open(W / f"pi-pred-{v}-{seed}.json", "w"), indent=1)
def one(c):
    r = pi_run(version=v, window=c["window"], reserve=c["reserve"], keep=c["keep"], chars=c["chars"], stop=LOOP); r["pred"] = c["pred"]; return r
with ThreadPoolExecutor(2) as ex: res = list(ex.map(one, cfgs))
json.dump(res, open(W / f"pi-obs-{v}-{seed}.json", "w"), indent=1)
print(v, "hit", sum(r["pred"] == r["outcome"] for r in res), "/", len(res), "loop predicted", sum(r["pred"] == "loop" for r in res))
for r in res:
    if r["pred"] != r["outcome"]: print({k: r[k] for k in ("window", "reserve", "keep", "chars", "pred", "outcome", "summaries", "repeats", "reads", "end", "dir")})
