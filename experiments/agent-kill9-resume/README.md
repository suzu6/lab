# コーディングエージェントを強制終了して再開させる試験

OSSのコーディングエージェント4本の本体プロセスを `SIGKILL` し、再起動後に何が起きるかを記録する。モデルは台本どおりに答える模擬LLMなので、API課金はない。本物のモデルは使っていない。

## 対象と環境

| 対象 | 版 | 動かし方 | セッションの保存先 |
|---|---|---|---|
| pi | 1.11.0 | SDKを組み込んだ1プロセス | JSONL |
| pi-durable | 1.11.0 | ライブラリを組み込んだ1プロセス | SQLite |
| OpenCode | 2.6.7 | `opencode serve` と `opencode service` の2通り | SQLite |
| OpenHands | 1.73.1 | SDKを組み込んだ1プロセスと、agent-server の2通り | イベントごとのJSON |

Linux x86_64、4コア、メモリ15 GB、Node.js 22.24.0、Python 3.13。

## 再現手順

```sh
npm ci
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export OPENHANDS_PYTHON=$PWD/.venv/bin/python

# 短い確認 (約1分)
python3 run.py --out scratch/smoke --repeat 1 --scene tool --only pi --only openhands-sdk

# resume: 3場面 × 6通り × 10回
python3 run.py --out scratch/resume --repeat 10

# compact: 圧縮の途中と直後 × 6通り × 10回
python3 run_compact.py --out scratch/compact --repeat 10

# long: 260手。窓、kill回数、乱数の種を変えて繰り返す
WINDOW=64000 python3 run_long.py --out scratch/long --steps 260 --kills 4 --seed 1 --limit 420
HARD_LIMIT=64000 WINDOW=64000 python3 run_long.py --out scratch/limit --steps 260 --kills 0 --seed 1 --limit 420

# 保存済みの結果を表にする
python3 summarize.py
```

`opencode service` は固定のポートを使う。`run_long.py` を同時に2つ動かすと、起動に失敗する。

## 方法

- 終了させるのは本体プロセスだけ。実行中のシェルコマンドには信号を送らない。
- 再開は、放置(resume と compact は10秒、long は3秒)、公式の再開操作、新しい指示「continue」の順に試し、最初に動いたものを `open`、`resume`、`message` として記録する。
- コマンドは開始と終了を外部のファイルに書く。同じ手を2回実行したかは、エージェントの記録ではなくこのファイルで数える。
- resume の場面は、LLMの応答待ち(`llm`)、5秒かかるコマンドの実行中(`tool`)、コマンド完了後の応答待ち(`after`)。
- compact の場面は、会話を要約する応答の待ち(`compacting`)と、要約後の最初の応答の待ち(`compacted`)。
- long は、1手で約4,000文字を出力するコマンドを260回続ける。killの時点は乱数の種で決める。
- トークンは4文字を1として概算した。入力には会話とツール定義を含む。

## 観測

全項目の表は [results/SUMMARY.md](results/SUMMARY.md) にある。

### 再開に必要だった操作 (各場面10回、すべて同じ結果)

| 対象 | 応答待ち | コマンド実行中 | 完了後の応答待ち |
|---|---|---|---|
| pi | 再開操作 | 新しい指示 | 再開操作 |
| pi-durable | 再開操作 | 再開操作 | 再開操作 |
| opencode serve | 新しい指示 | 新しい指示 | 新しい指示 |
| opencode service | 放置 | 放置 | 放置 |
| OpenHands SDK | 再開操作 | 再開操作 | 再開操作 |
| OpenHands agent-server | 再開操作 | 再開操作 | 再開操作 |

### コマンド実行中に終了した場合 (各10回)

| 対象 | 動いていたコマンド | 同じコマンドの再実行 | 再開後にモデルへ渡った結果 |
|---|---|---|---|
| pi | 最後まで動いた | なし | `No result provided` |
| pi-durable | 最後まで動いた | なし | `Tool bash was interrupted and may have partially run` |
| opencode serve / service | 途中で止まった | なし | `Tool execution interrupted: shell` |
| OpenHands SDK | 最後まで動いた | 10回中10回 | 再実行したコマンドの結果 |
| OpenHands agent-server | 最後まで動いた | なし | `A restart occurred before the tool result was recorded. ...` |

### 圧縮の途中と直後

120回すべてで最後まで進んだ。圧縮の直後に終了した60回では、同じ手の再実行はなかった。圧縮の途中に終了した場合、再実行があった回数は opencode serve が10回中7回、opencode service が3回、pi-durable が8回、pi と OpenHands は0回だった。どの対象も、途中で終わった圧縮を再開後にやり直した。

### 260手の長時間駆動

killなし、各3回の入力合計(100万トークン)と圧縮回数。

| 対象 | 窓128,000 | 圧縮 | 窓64,000 | 圧縮 |
|---|---|---|---|---|
| pi | 16.0 | 3 | 8.6 | 10 |
| pi-durable | 12.0 | 4 | 4.9 | 245 |
| opencode serve / service | 15.8–15.9 | 3 | 7.7 | 8 |
| OpenHands SDK / agent-server | 24.7–24.8 | 3 | 17.6 | 5 |

- killを4回はさんだ60回は、すべて260手を終えた。抜けた手はなく、2回以上実行した手は1回の試行あたり1〜4だった。
- OpenHands の最大入力は、窓64,000でも約100,000、窓128,000で約150,000だった。既定の圧縮はイベントの件数で始まる。
- 窓を超えた要求を400で拒否する設定では、OpenHands は拒否された後に圧縮して続け、終了した。ほかの対象では超過がなかった。
- 最初の指示の原文は、OpenHands ではすべての要求に残った。ほかの対象では圧縮後の要求から消え、残った要求の割合は窓128,000で0.26〜0.37、窓64,000で0.06〜0.16だった。

## 限界

- 模擬LLMは、文脈に見える最後の結果番号の次を頼む。2回以上実行した手の数は、この規則の影響を受ける。
- 本物のモデルが中断の知らせにどう反応するかは測っていない。
- 圧縮の結果は模擬LLMが作る短い要約による。要約の質は測っていない。
- 電源断とディスク障害は試していない。1つの機械、1つの版の結果である。
- 圧縮の設定は各対象の既定のまま。閾値も方式も対象ごとに異なる。

## 結果ファイルについて

- `results/` にあるのは各試行の記録。作業フォルダのパスは `<dir>` に置き換えた。
- long の7行は、固定ポートの衝突で起動に失敗したため、1本ずつ測り直した。`redone` に元の失敗を残した。
- long の `s3-w128000-limit` は、同じフォルダに2つの計測が同時に書き込んでいたため無効とし、6行を測り直した。
