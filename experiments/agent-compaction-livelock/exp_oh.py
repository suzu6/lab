from oh import *
import sys
v, w = sys.argv[1], int(sys.argv[2]); pad = int(sys.argv[3]) if len(sys.argv) > 3 else 0  # pad: 依頼文に足す文字数
r = oh_run(version=v, window=w, limit=100, pad=pad); json.dump(r, open(W / f"oh-{v}-{w}{'-pad' if pad else ''}.json", "w"), indent=1); print(r, flush=True)
