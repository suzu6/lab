"""模擬LLMで長い手数を続けさせ、途中で SIGKILL と再開を繰り返す。

使い方: python run_long.py --out scratch/long [--steps 200] [--kills 0] [--seed 1] [--only pi]
"""
import argparse, json, os, random, signal, subprocess, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from run import AGENTS, ROOT, WINDOW


def rss_mb(pid):
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS"):
                return int(line.split()[1]) // 1024
    except OSError:
        return None


def store_bytes(t):
    places = {"pi": "sessions", "pi-durable": "session.sqlite*", "openhands-sdk": "state", "openhands-server": "conversations"}
    found = list(t.dir.glob(places.get(t.agent, "home/.local/share/opencode/opencode.db*")))
    files = [f for p in found for f in ([p] if p.is_file() else p.rglob("*")) if f.is_file()]
    return sum(f.stat().st_size for f in files)


def run(agent, steps, kills, seed, out, limit):
    t = AGENTS[agent](agent, f"long-k{kills}", seed, out)
    mock = subprocess.Popen(["node", str(ROOT / "mock-llm.mjs"), str(t.port), str(t.dir), "long", str(steps)])
    row = {"agent": agent, "steps": steps, "kills": kills, "seed": seed, "resumes": [], "rss_mb": [], "window": WINDOW, "hard_limit": os.environ.get("HARD_LIMIT")}
    rng = random.Random(seed)
    points = sorted(rng.sample(range(5, steps - 5), kills))
    done = lambda: sum(x == "end" for x in t.effect())
    begin = time.time()
    try:
        time.sleep(0.5)
        pid = t.start()
        for point in [*points, None]:
            next_rss = 0
            while time.time() - begin < limit and not t.finished(0) and (point is None or done() < point):
                if time.time() > next_rss:
                    row["rss_mb"].append([done(), rss_mb(pid)])
                    next_rss = time.time() + 5
                time.sleep(0.05)
            if point is None or t.finished(0) or time.time() - begin >= limit:
                break
            time.sleep(rng.random() * 0.4)
            os.kill(pid, signal.SIGKILL)
            time.sleep(1.5)
            opened = int(time.time() * 1000)  # kill 直前に送られた要求を、再開と数えない
            moved = lambda: len(t.requests(opened)) > 0
            t.open()
            how = "open" if t.until(moved, 3) else None
            if not how and t.resume():
                how = "resume" if t.until(moved, 15) else None
            if not how:
                t.message()
                how = "message" if t.until(moved, 15) else None
            row["resumes"].append([point, how])
            pid = getattr(t, "pid2", None) or t.children[-1].pid
            if agent == "openhands-server":
                pid = t.children[-1].pid
            if not how:
                break
    except Exception as e:
        row["error"] = repr(e)
    finally:
        row["finished"], row["seconds"] = t.finished(0), round(time.time() - begin, 1)
        if hasattr(t, "close"):
            t.close()
        if not kills and agent == "opencode-service":
            os.kill(pid, signal.SIGKILL)
        for p in t.children:
            if p.poll() is None:
                p.kill()
                p.wait()
        mock.kill()
        mock.wait()
    lines = (t.dir / "effect.log").read_text().splitlines() if (t.dir / "effect.log").exists() else []
    ends = [int(x.split()[1]) for x in lines if x.startswith("end")]
    starts = [int(x.split()[1]) for x in lines if x.startswith("start")]
    main = t.requests()
    aux = [e for e in t.events() if e["event"] == "request" and not e["n"]]
    row |= {"steps_done": len(set(ends)), "repeated_steps": sorted({i for i in starts if starts.count(i) > 1}),
            "missing_steps": sorted(set(range(1, steps + 1)) - set(ends)), "llm_requests": len(main), "compaction_requests": sum(e["kind"] == "compaction" for e in aux), "other_requests": sum(e["kind"] == "other" for e in aux),
            "input_tokens_work": sum(e["tokens"] for e in main), "input_tokens_aux": sum(e["tokens"] for e in aux),
            "max_tokens": max((e["tokens"] for e in main), default=0), "tokens_series": [e["tokens"] for e in main],
            "overflows": sum(e["event"] == "overflow" for e in t.events()), "store_bytes": store_bytes(t), "shrinks": sum(b["tokens"] < a["tokens"] * 0.8 for a, b in zip(main, main[1:])),
            "requests_with_first_instruction": sum(e["goal"] for e in main)}
    return row


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--steps", type=int, default=200)
    a.add_argument("--kills", type=int, default=0)
    a.add_argument("--seed", type=int, action="append")
    a.add_argument("--only", action="append", choices=AGENTS)
    a.add_argument("--jobs", type=int, default=3)
    a.add_argument("--limit", type=int, default=1200)
    o = a.parse_args()
    out = o.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(g, o.steps, o.kills, s, out, o.limit) for s in (o.seed or [1]) for g in (o.only or AGENTS)]
    with ThreadPoolExecutor(o.jobs) as pool:
        rows = list(pool.map(lambda j: run(*j), jobs))
    (out / f"results-k{o.kills}.json").write_text(json.dumps(rows, ensure_ascii=False) + "\n")
    for r in rows:
        print(json.dumps({k: v for k, v in r.items() if k not in ("tokens_series", "rss_mb")}, ensure_ascii=False), "tokens", r["tokens_series"][::15], "rss", r["rss_mb"][::3])
