"""各エージェントを3つの場面で SIGKILL し、再起動後のふるまいを記録する。

使い方: python run.py --out scratch/results [--repeat 3] [--only pi] [--scene tool]
環境変数 OPENHANDS_PYTHON に、requirements.txt を入れた Python のパスを渡す。
"""
import argparse, json, os, shutil, signal, socket, subprocess, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OPENCODE = str(ROOT / "node_modules/.bin/opencode")
PY = os.environ.get("OPENHANDS_PYTHON", "python3")
CONV = "00000000-0000-0000-0000-000000000001"
WINDOW, GOAL = int(os.environ.get("WINDOW", 128000)), os.environ.get("GOAL", "go GOAL_MARKER")  # 文脈の上限 (トークン) と最初の指示
REAL = os.environ.get("REAL_MODEL")  # 本物のモデル名。指定すると模擬LLMの代わりに relay-llm.mjs を置く
IDLE, LIMIT = 10, 60 if REAL else 20  # 放置して待つ秒数、再開操作の上限秒数
OPENCODE_REAL_MODEL = os.environ.get("OPENCODE_REAL_MODEL", "claude-agent/haiku")  # OpenCode が Claude Agent に渡すモデル名
REAL_GOAL = "Run the following shell command with your shell tool. When it has finished, reply with the single word FINISHED.\n\n{command}"


def descendants(pid):
    """pid の子孫のプロセス。本体の終了後に残る Claude Code を後始末で止めるために控える。"""
    found = [int(x) for x in subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()]
    return found + [d for child in found for d in descendants(child)]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Trial:
    def __init__(self, agent, scene, n, out):
        self.agent, self.scene = agent, scene
        self.dir = out / f"{agent}-{scene}-{n}"
        shutil.rmtree(self.dir, ignore_errors=True)
        (self.dir / "home").mkdir(parents=True)
        self.port, self.server_port = free_port(), free_port()
        self.env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG")} | {
            "HOME": str(self.dir / "home"), "MOCK_KEY": "x", "WINDOW": str(WINDOW), "GOAL": GOAL, "OPENCODE_SERVER_PASSWORD": "pw", "TMPDIR": str(self.dir),
            "OPENHANDS_SUPPRESS_BANNER": "1", "OH_CONVERSATIONS_PATH": str(self.dir / "conversations"),
            "OH_SECRET_KEY": "agent-kill9-resume-test-key", "LITELLM_LOCAL_MODEL_COST_MAP": "true", "OH_ENABLE_VSCODE": "false", "OH_ENABLE_VNC": "false", "NO_PROXY": "127.0.0.1,localhost"}
        if REAL:
            command = f"echo start >> {self.dir}/effect.log; sleep {5 if scene == 'tool' else 0.1}; echo end >> {self.dir}/effect.log; echo RESULT_OK"
            self.env |= {"REAL_MODEL": REAL, "AUTH_HOME": os.environ["HOME"], "GOAL": REAL_GOAL.format(command=command)}
        self.children = []

    def spawn(self, args, name):
        log = open(self.dir / f"{name}.log", "a")
        # stdin を閉じ、セッションを分ける。SIGKILL は args のプロセスだけに送る。
        p = subprocess.Popen(args, cwd=self.dir, env=self.env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        self.children.append(p)
        return p

    def events(self):
        path = self.dir / "llm.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def effect(self):
        path = self.dir / "effect.log"
        return path.read_text().split() if path.exists() else []

    def requests(self, since=0):
        return [e for e in self.events() if e["event"] == "request" and e["n"] and e["t"] >= since]

    def quiet(self):
        events = self.events()
        done = sum(e["event"] in ("reply", "client-gone", "upstream-error", "relay-error", "capped") for e in events)
        return done == sum(e["event"] == "request" for e in events) and time.time() * 1000 - events[-1]["t"] > 5000

    def finished(self, since):
        return any(e["event"] == "reply" and e["final"] and e["t"] >= since for e in self.events())

    def until(self, check, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if check():
                return True
            time.sleep(0.1)
        return False


class Driver(Trial):
    """エージェントを組み込んだ1プロセスを動かす (pi, pi-durable, OpenHands SDK)。"""
    COMMANDS = {"pi": ["node", str(ROOT / "drivers/pi.mjs")], "pi-durable": ["node", str(ROOT / "drivers/pi-durable.mjs")],
                "openhands-sdk": [PY, str(ROOT / "drivers/openhands_sdk.py")]}

    def go(self, mode):
        return self.spawn([*self.COMMANDS[self.agent], str(self.port), str(self.dir), mode], mode)

    def start(self):
        return self.go("start").pid

    def stop_idle(self):
        self.idle.kill()
        self.idle.wait()

    def open(self):
        self.idle = self.go("open")

    def resume(self):
        self.stop_idle()
        self.go("resume")
        return True

    def message(self):
        self.stop_idle() if self.idle.poll() is None else None
        self.go("message")


class OpenCode(Trial):
    """opencode serve と opencode service。"""
    def prepare(self):
        if REAL:
            return self.prepare_real()
        config = {"permission": "allow", "model": "mock/mock", "autoupdate": False, "provider": {"mock": {
            "npm": "@ai-sdk/openai-compatible", "name": "mock", "options": {"baseURL": f"http://127.0.0.1:{self.port}/v1", "apiKey": "x"},
            "models": {"mock": {"name": "mock", "tool_call": True, "limit": {"context": WINDOW, "output": 4096}}}}}}
        path = self.dir / "home/.config/opencode/opencode.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config))

    def prepare_real(self):
        # Claude Agent (Claude Code のログイン) を使う。ログイン情報が見えるよう HOME は元のままにし、OpenCode の保存先だけを試行ごとに分ける。
        # Claude Code の通信は ANTHROPIC_BASE_URL で中継に向ける
        self.env |= {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME") if k in os.environ} | {f"XDG_{k}_HOME": str(self.dir / "home" / k.lower()) for k in ("DATA", "CONFIG", "STATE", "CACHE")}
        self.env |= {"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{self.port}"}
        path = self.dir / "home/config/opencode/opencode.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"permission": "allow", "model": OPENCODE_REAL_MODEL, "autoupdate": False}))
        subprocess.run([OPENCODE, "--standalone", "auth", "login", "claude-agent"], cwd=self.dir, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=True)

    def models_ready(self):
        url = ["--server", f"http://127.0.0.1:{self.server_port}"] if self.agent == "opencode-serve" else []
        r = subprocess.run([OPENCODE, "models", *url], cwd=self.dir, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        return OPENCODE_REAL_MODEL in r.stdout.split()

    def serve(self):
        if self.agent == "opencode-serve":
            p = self.spawn([OPENCODE, "serve", "--port", str(self.server_port)], "server")
            self.until(lambda: "listening" in (self.dir / "server.log").read_text(), 15)
            time.sleep(1)
            if REAL and not self.until(self.models_ready, 90):  # Claude Code のログイン確認が済むまでモデルは使えない
                raise RuntimeError("claude-agent models did not appear")
            return p.pid
        subprocess.run([OPENCODE, "service", "start"], cwd=self.dir, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        if not self.until(self.service_pid, 20):  # 起動直後は service.json が古いことがある
            raise RuntimeError("service did not start")
        if REAL and not self.until(self.models_ready, 90):
            raise RuntimeError("claude-agent models did not appear")
        return self.service_pid()

    def service_pid(self):
        try:
            pid = json.loads((self.dir / ("home/state" if REAL else "home/.local/state") / "opencode/service.json").read_text())["pid"]
            os.kill(pid, 0)
            return pid
        except (OSError, ValueError):
            return None

    def client(self, *args):
        url = ["--server", f"http://127.0.0.1:{self.server_port}"] if self.agent == "opencode-serve" else []
        self.spawn([OPENCODE, "run", *url, "--auto", "-s", "ses_agentkill9resume00000001", *args], "client")

    def start(self):
        self.prepare()
        pid = self.serve()
        self.client(self.env["GOAL"])
        return pid

    def open(self):
        self.pid2 = self.serve()

    def resume(self):
        return False  # 新しい入力を送らずに再開させる操作は、公開APIに見つからなかった

    def message(self):
        self.client("continue")

    def close(self):
        if REAL and self.agent == "opencode-service":  # Claude Code の子プロセスごと止める
            subprocess.run([OPENCODE, "service", "stop"], cwd=self.dir, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        for pid in (getattr(self, "pid2", None),):
            if pid:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass


class OpenHandsServer(Trial):
    def call(self, path, body=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.server_port}{path}", data=None if body is None else json.dumps(body).encode(),
                                   headers={"content-type": "application/json"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=20) as res:
            return json.loads(res.read() or "null")

    def serve(self):
        p = self.spawn([PY, "-m", "openhands.agent_server", "--port", str(self.server_port), "--import-modules", "openhands.tools.terminal"], "server")

        def ready():
            try:
                self.call("/health")
                return True
            except OSError:
                return False
        if not self.until(ready, 40):
            raise RuntimeError("agent-server did not start")
        return p.pid

    def start(self):
        agent = subprocess.run([PY, str(ROOT / "drivers/openhands_sdk.py"), str(self.port), str(self.dir), "agent-json"],
                               env=self.env, capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1]
        pid = self.serve()
        self.call("/api/conversations", {"agent": json.loads(agent), "conversation_id": CONV, "workspace": {"kind": "LocalWorkspace", "working_dir": str(self.dir)},
                                         "initial_message": {"role": "user", "content": [{"type": "text", "text": self.env["GOAL"]}], "run": True}})
        return pid

    def open(self):
        self.serve()
        self.status = self.call(f"/api/conversations/{CONV}")["execution_status"]

    def resume(self):
        self.call(f"/api/conversations/{CONV}/run", {})
        return True

    def message(self):
        self.call(f"/api/conversations/{CONV}/events", {"role": "user", "content": [{"type": "text", "text": "continue"}], "run": True})


AGENTS = {"pi": Driver, "pi-durable": Driver, "opencode-serve": OpenCode, "opencode-service": OpenCode,
          "openhands-sdk": Driver, "openhands-server": OpenHandsServer}


def trial(agent, scene, n, out):
    t = AGENTS[agent](agent, scene, n, out)
    mock = subprocess.Popen(["node", str(ROOT / ("relay-llm.mjs" if REAL else "mock-llm.mjs")), str(t.port), str(t.dir), scene], env=os.environ | {"MODEL": os.environ.get("RELAY_MODEL", REAL or "")})
    row = {"agent": agent, "scene": scene, "trial": n}
    leftover = []
    try:
        time.sleep(0.5)
        pid = t.start()
        reached = {"llm": lambda: t.requests(), "tool": lambda: t.effect(), "after": lambda: any(e["results"] for e in t.requests())}[scene]
        if not t.until(reached, 40):
            raise RuntimeError("scene not reached")
        time.sleep(1)
        leftover += descendants(pid) if REAL else []
        os.kill(pid, signal.SIGKILL)
        killed = int(time.time() * 1000)
        time.sleep(7)  # 残ったコマンド (5秒) が最後まで走るかを見る
        row["effect_after_kill"] = t.effect()
        since = killed
        if REAL:  # 本体の終了後も子プロセスが要求を続けることがある。再起動より前の動きは再開に数えない
            t.until(t.quiet, 60)  # 中継に応答待ちの要求がなく、5秒静かになるまで待つ
            row |= {"requests_before_open": len(t.requests(killed)), "finished_before_open": t.finished(killed)}
            since = int(time.time() * 1000)
        stages = {}  # 各操作を始めた時刻 (kill からの秒)

        def mark(name):
            stages[name] = round(time.time() - killed / 1000, 1)
        mark("open")
        t.open()
        mark("opened")
        if REAL:  # モデルの応答やコマンドに時間がかかるので、放置での再開は要求が出始めたかで判定し、完了は LIMIT まで待つ
            row["resumed_by"] = "open" if t.until(lambda: t.requests(since), IDLE) and t.until(lambda: t.finished(since), LIMIT) else None
        else:
            row["resumed_by"] = "open" if t.until(lambda: t.finished(since), IDLE) else None
        row["effect_after_open"] = t.effect()
        if not row["resumed_by"]:
            mark("resume")
            if t.resume():
                row["resumed_by"] = "resume" if t.until(lambda: t.finished(since), LIMIT) else None
            row["effect_after_resume"] = t.effect()
        if not row["resumed_by"]:
            mark("message")
            t.message()
            row["resumed_by"] = "message" if t.until(lambda: t.finished(since), LIMIT) else None
        time.sleep(0.5)
        after = t.requests(killed)
        row |= {"effect": t.effect(), "starts": t.effect().count("start"), "llm_requests_after_kill": len(after),
                "roles_first_request": after[0]["roles"] if after else None, "tool_results": after[-1]["results"] if after else None}
        if hasattr(t, "status"):
            row["status_after_open"] = t.status
        if REAL:  # 再開後にモデルが頼んだコマンドと返答、使用量
            replies = [e for e in t.events() if e["event"] == "reply" and e["t"] >= killed]
            row |= {"model": REAL, "stage_seconds_after_kill": stages, "request_seconds_after_kill": [round((e["t"] - killed) / 1000, 1) for e in after], "calls_after_kill": [c["input"] for e in replies for c in e["calls"]], "texts_after_kill": [e["text"] for e in replies if e["text"]],
                    "usage": [e["usage"] for e in t.events() if e["event"] == "reply"]}
    except Exception as e:  # 失敗した試行も結果に残す
        row["error"] = repr(e)
    finally:
        leftover += descendants(t.pid2) if REAL and getattr(t, "pid2", None) else []
        if hasattr(t, "close"):
            t.close()
        for pid in leftover:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        for p in t.children:
            if REAL:  # Claude Code の子プロセスが残らないよう、始めたセッションごと止める
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            if p.poll() is None:
                p.kill()
                p.wait()
        mock.kill()
        mock.wait()
    return row


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--repeat", type=int, default=3)
    a.add_argument("--only", action="append", choices=AGENTS)
    a.add_argument("--scene", action="append", choices=["llm", "tool", "after"])
    a.add_argument("--jobs", type=int, default=3)
    o = a.parse_args()
    out = o.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(g, s, n, out) for n in range(1, o.repeat + 1) for g in (o.only or AGENTS) for s in (o.scene or ["llm", "tool", "after"])]
    with ThreadPoolExecutor(o.jobs) as pool:
        rows = list(pool.map(lambda j: trial(*j), jobs))
    (out / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
