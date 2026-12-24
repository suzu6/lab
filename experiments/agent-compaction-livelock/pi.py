import json, os, tempfile, pathlib, sys
from lab import *
def pi_run(version="0.99.1", window=40000, reserve=16384, keep=20000, chars=(32070,)*3, summary=1600, limit=60, stop=None, resume_window=None, resume_after=1, kill_at='llm', prompt="Read all the input files, then write result.txt.", maxTokens=4096):
    d = pathlib.Path(tempfile.mkdtemp(prefix="pi-", dir=W / "runs")); proj = d / "p"; proj.mkdir(); agent = d / "agent"; agent.mkdir()
    files = [f"in{i}.txt" for i in range(len(chars))]
    for i, c in enumerate(chars): mkfile(proj / files[i], i, c)
    m = Mock(d, files=files, out="result.txt", summaryChars=summary, **({"holdAfterSummaries" if kill_at == "llm" else "holdSummary": resume_after} if resume_window else {}))
    def conf(w):
        (agent / "models.json").write_text(json.dumps({"providers": {"mock": {"baseUrl": f"http://127.0.0.1:{m.port}/v1", "api": "openai-completions", "apiKey": "x",
            "models": [{"id": "mock", "contextWindow": w, "maxTokens": maxTokens}]}}}))
    (agent / "settings.json").write_text(json.dumps({"compaction": {"reserveTokens": reserve, "keepRecentTokens": keep}}))
    env = {"PATH": os.environ["PATH"], "HOME": str(d), "PI_CODING_AGENT_DIR": str(agent), "PI_OFFLINE": "1"}
    cmd = ["node", str(W / f"pi-{version}/node_modules/@earendil-works/pi-coding-agent/dist/cli.js"), "-p", "--mode", "json", "--provider", "mock", "--model", "mock", "--session-dir", str(d / "sessions")]
    r = dict(version=version, window=window, reserve=reserve, keep=keep, chars=list(chars), summary=summary, kill_at=kill_at if resume_window else None)
    try:
        conf(window)
        if resume_window:
            # 1回圧縮したところで止め、窓だけ変えて同じセッションを続ける
            drive(cmd + [prompt], env, proj, m, limit, lambda rs: any(x["kind"] == "held" for x in rs))
            r["before"] = summarize(rows(m.log)); nb = len(rows(m.log)); conf(resume_window); r["resume_window"] = resume_window
            end, sec = drive(cmd + ["--continue", "continue"], env, proj, m, limit, stop)
            rs = rows(m.log)[nb:]
        else:
            end, sec = drive(cmd + [prompt], env, proj, m, limit, stop); rs = rows(m.log)
    finally: m.close()
    r.update(end=end, sec=sec, **summarize(rs)); r["written"] = (proj / "result.txt").exists()
    r["outcome"] = "completed" if r["written"] else ("loop" if r["repeats"] >= 20 else "other"); r["dir"] = str(d)
    return r
LOOP = lambda rs: bool(rs) and rs[-1].get("repeats", 0) >= 30
