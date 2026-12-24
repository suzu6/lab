"""強制終了の時点だけを変え、同じ窓で再開した後を比べる。使い方: python exp_pi_kill.py <版> [<版> ...]

llm: 圧縮が済み、次の応答を待つ間に終了する。summary: 要約の応答を待つ間に終了する。
"""
from pi import *
rs = [pi_run(version=v, resume_window=40000, kill_at=k, stop=LOOP) for _ in range(3) for v in sys.argv[1:] for k in ("llm", "summary")]
json.dump(rs, open(W / "pi-kill.json", "w"), indent=1)
for r in rs: print(r["version"], r["kill_at"], r["outcome"], r["summaries"], r["reads"], r["writes"], r["end"])
