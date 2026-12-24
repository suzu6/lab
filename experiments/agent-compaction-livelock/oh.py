from lab import *
def oh_run(version="1.50.0", window=25000, chars=(14000,)*4, summary=1600, limit=170, stop=None, pad=0):
    d = pathlib.Path(tempfile.mkdtemp(prefix="oh-", dir=W / "runs")); proj = d / "p"; proj.mkdir()
    files = [str(proj / f"in{i}.txt") for i in range(len(chars))]
    for i, c in enumerate(chars): mkfile(pathlib.Path(files[i]), i, c)
    m = Mock(d, files=files, out=str(proj / "result.txt"), summaryChars=summary)
    env = {"PATH": os.environ["PATH"], "HOME": str(d), "OPENHANDS_SUPPRESS_BANNER": "1", "LITELLM_LOCAL_MODEL_COST_MAP": "true", "NO_PROXY": "127.0.0.1,localhost"}
    try: end, sec = drive([str(W / f"oh-{version}/bin/python"), str(LAB / "oh_driver.py"), str(m.port), str(proj), str(window), str(pad)], env, proj, m, limit, stop)
    finally: m.close()
    r = dict(version=version, window=window, chars=list(chars), summary=summary, pad=pad, end=end, sec=sec, **summarize(rows(m.log)))
    r["written"] = (proj / "result.txt").exists(); r["outcome"] = "completed" if r["written"] else "loop"
    r["log"] = [l[:600] for l in (d / "agent.log").read_text(errors="replace").splitlines() if l.startswith(("STATUS", "EVENTS", "LAST", "ERR"))]; r["dir"] = str(d); return r
