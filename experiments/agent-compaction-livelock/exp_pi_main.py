from pi import *
import sys
v = sys.argv[1]; r = pi_run(version=v, limit=180); json.dump(r, open(W / f"pi-main-{v}.json", "w"), indent=1); print(r)
