from lab import *
def oc_run(version="1.18.33", context=30000, output=4096, inp=None, compaction=None, chars=(30000,)*3, summary=1600, limit=60, stop=None, textOnly=False, hard=None):
    d = pathlib.Path(tempfile.mkdtemp(prefix="oc-", dir=W / "runs")); proj = d / "p"; proj.mkdir()
    files = [str(proj / f"in{i}.txt") for i in range(len(chars))]
    for i, c in enumerate(chars): mkfile(pathlib.Path(files[i]), i, c)
    m = Mock(d, files=files, out="result.txt", summaryChars=summary, pathKey="filePath" if version.startswith("1.") else "path", textOnly=textOnly, **({"hardLimit": hard} if hard else {}))
    lim = {"context": context, "output": output, **({"input": inp} if inp else {})}
    conf = {"permission": "allow", "model": "mock/mock", "small_model": "mock/mock", "autoupdate": False, "provider": {"mock": {"npm": "@ai-sdk/openai-compatible", "name": "mock",
        "options": {"baseURL": f"http://127.0.0.1:{m.port}/v1", "apiKey": "x"}, "models": {"mock": {"name": "mock", "tool_call": True, "limit": lim}}}}, **({"compaction": compaction} if compaction else {})}
    c = d / ".config/opencode/opencode.json"; c.parent.mkdir(parents=True); c.write_text(json.dumps(conf))
    env = {"PATH": os.environ["PATH"], "HOME": str(d), "TMPDIR": str(d), "OPENCODE_DISABLE_MODELS_FETCH": "1", "OPENCODE_DISABLE_AUTOUPDATE": "1", "NO_PROXY": "127.0.0.1,localhost"}
    b = str(W / f"oc-{version}/node_modules/.bin/opencode")
    cmd = [b, "run", *(["--standalone"] if version.startswith("2") else ["--print-logs"]), "--auto", "Say hello." if textOnly else "Read all the input files, then write result.txt."]
    try: end, sec = drive(cmd, env, proj, m, limit, stop)
    finally: m.close()
    rs = rows(m.log); r = dict(version=version, context=context, output=output, input=inp, compaction=compaction, chars=list(chars), summary=summary, hard=hard, textOnly=textOnly, end=end, sec=sec, **summarize(rs))
    r["written"] = (proj / "result.txt").exists()
    r["outcome"] = "loop" if r["repeats"] >= 20 or (textOnly and r["summaries"] >= 20) else "completed" if (r["written"] or textOnly) else "other"; r["dir"] = str(d)
    return r
OCLOOP = lambda rs: len([r for r in rs if r["kind"] == "summary"]) >= 25
