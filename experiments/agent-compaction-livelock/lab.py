"""模擬LLMを使った圧縮の繰り返し試験の共通部品。"""
import json, os, socket, subprocess, tempfile, time, signal, pathlib
LAB = pathlib.Path(__file__).resolve().parent
W = pathlib.Path(os.environ.get("LAB_DIR", LAB / "scratch")).resolve()  # 各版の導入先と作業場所
(W / "runs").mkdir(parents=True, exist_ok=True)
def port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
def mkfile(path, i, chars):
    head, tail = f"<<BEGIN-{i}>>\n", f"<<END-{i}>>"
    n = chars - len(head) - len(tail)
    body = (("abcdefghi " * 10)[:99] + "\n") * (n // 100 + 1)
    path.write_text(head + body[:n-1] + "\n" + tail)
def rows(log):
    if not log.exists(): return []
    out = []
    for l in log.read_text().splitlines():
        try: out.append(json.loads(l))
        except Exception: pass
    return out
def summarize(rs):
    k = lambda x: [r for r in rs if r["kind"] == x]
    return dict(requests=len(rs), summaries=len(k("summary")), reads=len(k("read")), repeats=max([r.get("repeats", 0) for r in rs] or [0]),
                writes=len(k("write")), overflow=len(k("overflow")), final=len(k("final")),
                prompt_tokens=sum(r["tokens"] for r in rs if r["kind"] != "title"), max_main=max([r["tokens"] for r in rs if r["kind"] in ("read", "write", "final")] or [0]))
class Mock:
    def __init__(s, d, **cfg):
        s.dir = d; s.log = d / "llm.jsonl"; s.port = port(); (d / "cfg.json").write_text(json.dumps(cfg))
        s.p = subprocess.Popen(["node", str(LAB / "mock-llm.mjs"), str(s.port), str(s.log), str(d / "cfg.json")])
        for _ in range(100):
            try: socket.create_connection(("127.0.0.1", s.port), 1).close(); break
            except OSError: time.sleep(.05)
    def close(s): s.p.kill(); s.p.wait()
def drive(cmd, env, cwd, mock, limit, stop):
    """終了、時間切れ、stop(記録) のどれかまで動かす。"""
    out = open(mock.dir / "agent.log", "ab"); t = time.time()
    p = subprocess.Popen(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
    end = None
    while end is None:
        if p.poll() is not None: end = f"exit {p.returncode}"
        elif time.time() - t > limit: end = "time limit"
        elif stop and stop(rows(mock.log)): end = "stopped by rule"
        else: time.sleep(.1)
    if p.poll() is None:
        os.killpg(p.pid, signal.SIGKILL); p.wait()
    return end, round(time.time() - t, 1)
