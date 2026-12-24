"""圧縮 (会話の要約) の途中と直後で SIGKILL し、再開後に最後まで進むかを記録する。

使い方: python run_compact.py --out scratch/compact [--repeat 10] [--only pi] [--jobs 3]
"""
import argparse, json, os, signal, subprocess, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from run import AGENTS, IDLE, ROOT

# (手数, 1手の文字数)。OpenHands の既定の圧縮は件数で始まるので、手数を多く、出力を短くする
SIZE = {"openhands-sdk": (135, 1000), "openhands-server": (135, 1000)}


def trial(agent, scene, n, out):
    t = AGENTS[agent](agent, scene, n, out)
    steps, chars = SIZE.get(agent, (45, 16000))
    mock = subprocess.Popen(["node", str(ROOT / "mock-llm.mjs"), str(t.port), str(t.dir), scene, str(steps), str(chars)])
    row = {"agent": agent, "scene": scene, "trial": n, "steps": steps}
    try:
        time.sleep(0.5)
        pid = t.start()
        if not t.until(lambda: any(e["event"] == "hold" for e in t.events()), 150):
            raise RuntimeError("scene not reached")
        time.sleep(1)
        os.kill(pid, signal.SIGKILL)
        killed = int(time.time() * 1000)
        time.sleep(6)  # 止めていた応答の期限を過ぎてから開き直す
        row["steps_at_kill"] = sum(x == "end" for x in t.effect())
        moved = lambda: any(e["event"] == "request" and e["t"] >= killed for e in t.events())
        t.open()
        row["resumed_by"] = "open" if t.until(moved, IDLE) else None
        if not row["resumed_by"] and t.resume():
            row["resumed_by"] = "resume" if t.until(moved, 15) else None
        if not row["resumed_by"]:
            t.message()
            row["resumed_by"] = "message" if t.until(moved, 15) else None
        row["finished"] = t.until(lambda: t.finished(killed), 60)
        lines = (t.dir / "effect.log").read_text().splitlines()
        starts = [int(x.split()[1]) for x in lines if x.startswith("start")]
        ends = {int(x.split()[1]) for x in lines if x.startswith("end")}
        after = [e for e in t.events() if e["event"] == "request" and e["t"] >= killed]
        row |= {"steps_done": len(ends), "repeated_steps": sorted({i for i in starts if starts.count(i) > 1}),
                "requests_after_kill": [[e["kind"], e["tokens"], e["last"]] for e in after][:6],
                "compactions": sum(e.get("kind") == "compaction" for e in t.events()),
                "compactions_after_kill": sum(e["kind"] == "compaction" for e in after)}
    except Exception as e:  # 失敗した試行も結果に残す
        row["error"] = repr(e)
    finally:
        if hasattr(t, "close"):
            t.close()
        for p in t.children:
            if p.poll() is None:
                p.kill()
                p.wait()
        mock.kill()
        mock.wait()
    return row


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--repeat", type=int, default=10)
    a.add_argument("--only", action="append", choices=AGENTS)
    a.add_argument("--jobs", type=int, default=3)
    o = a.parse_args()
    out = o.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(g, s, n, out) for n in range(1, o.repeat + 1) for g in (o.only or AGENTS) for s in ("compacting", "compacted")]
    with ThreadPoolExecutor(o.jobs) as pool:
        rows = list(pool.map(lambda j: trial(*j), jobs))
    (out / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
