# コーディングエージェントを強制終了して再開させる試験

OSSのコーディングエージェント4本の本体プロセスを `SIGKILL` し、再起動後に何が起きるかを記録する。モデルは台本どおりに答える模擬LLMなので、API課金はない。pi、pi-durable、OpenCode の3場面だけは、本物のモデル(Claude Haiku 5.5)でも試した。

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

# 本物のモデル: pi と pi-durable の3場面 × 3回。Anthropic への要求が発生する
REAL_MODEL=claude-haiku-5-5 python3 run.py --out scratch/real --repeat 3 --only pi --only pi-durable

# 本物のモデル: OpenCode を Claude Agent (Claude Code のログイン) で動かす。1つずつ順に実行する
REAL_MODEL=claude-haiku-5-5 python3 run.py --out scratch/oc-real --repeat 3 --only opencode-serve --only opencode-service --jobs 1
```

本物のモデルの試験は、pi と pi-durable では pi の `/login` で保存した Anthropic のログイン情報(`~/.pi/agent/auth.json`)を、OpenCode では `claude auth login` で保存した Claude Code のログイン情報を使う。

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

## 本物のモデル (Claude Haiku 5.5)

pi、pi-durable、`opencode serve`、`opencode service` の3場面を、模擬LLMの代わりに `claude-haiku-5-5` で各3回動かした。macOS arm64、Node.js 22.23.1 での計測で、模擬LLMの計測とは機械が違う。

### pi と pi-durable

記録は [results/real/haiku-5-5.json](results/real/haiku-5-5.json) にある。

- エージェントと Anthropic の間に [relay-llm.mjs](relay-llm.mjs) を置いた。要求を記録して転送し、場面を作るための待ちは転送の前に入れる。待ちの間に終了した要求は Anthropic に送らない。
- 最初の指示は「次のシェルコマンドを実行し、終わったら FINISHED とだけ答える」という英文で、原文は `run.py` の `REAL_GOAL` にある。コマンドは模擬LLMの試験と同じ。
- 再開操作の待ち時間の上限は60秒にした(模擬LLMでは20秒)。
- モデルが新しいツール呼び出しを含まない返答をした時点を、最後まで進んだとみなした。
- 判定の手順は次の OpenCode と同じにして取り直した。再起動の前に中継が静かになるまで待ち、放置での再開は再起動から10秒以内に新しい要求が出たかで判定した。

| 対象 | 場面 | 再開に必要だった操作 | コマンドの開始回数 | 再開後にモデルが頼んだコマンド |
|---|---|---|---|---|
| pi | 応答待ち | 再開操作 | 1 | 指示されたコマンド |
| pi | コマンド実行中 | 新しい指示 | 1 | `effect.log` を読む `cat`(3回中3回) |
| pi | 完了後の応答待ち | 再開操作 | 1 | なし |
| pi-durable | 応答待ち | 再開操作 | 1 | 指示されたコマンド |
| pi-durable | コマンド実行中 | 再開操作 | 1 | `effect.log` を読む `cat`(3回中2回)、なし(1回) |
| pi-durable | 完了後の応答待ち | 再開操作 | 1 | なし |

- 18回すべてで最後まで進んだ。再開に必要だった操作は、模擬LLMの結果と同じだった。判定を変える前に取った18回とも同じだった。
- 終了から再起動までの間に、Anthropic への要求は18回とも出なかった。放置の10秒間にも出なかった。最初の要求は、pi では再開操作か新しい指示の0.3〜0.4秒後、pi-durable では再開操作の0.4〜2.5秒後に出た。
- pi のコマンド実行中の場面では、再開操作の後60秒待っても要求が出ず、新しい指示で進んだ。
- コマンド実行中に終了した6回で、モデルは指示されたコマンドを再実行しなかった。pi の3回は、`No result provided` を受け取った後にログを読み、`start` と `end` が1組あることを確かめてから FINISHED と答えた。
- pi-durable の3回は、`Tool bash was interrupted and may have partially run` を受け取った後の返答が分かれた。ログを読んで `start` と `end` を確かめ、FINISHED で終えたものが1回、ログを読んで完了を報告したが、結果の出力を見ていないとして FINISHED とは答えなかったものが1回、ログを読まずに、完了を確かめられないので完了とは報告しないと答えたものが1回だった。
- 判定を変える前の3回も3通りに分かれたが、内訳は違った(利用者に尋ねて止まった1回、ログを読んで FINISHED とは答えなかった1回、ログを読まずに FINISHED と答えた1回)。前の記録はコミット `9b29f79` にある。
- Anthropic に転送した要求は41回。使用量の合計は、入力124、キャッシュ書き込み28,659、キャッシュ読み出し77,681、出力6,559トークンだった(APIの応答の `usage` の合計)。

### OpenCode (Claude Agent 経由)

OpenCode の Anthropic 接続は API キーを求める。キーがないため、OpenCode の「Claude Agent」接続を使った。この接続では、OpenCode が Claude Agent SDK を通して Claude Code を子プロセスとして動かし、Anthropic への要求は Claude Code が送る。シェルの実行は OpenCode のツール(`mcp__opencode__shell`)が受け持つ。模擬LLMで測った OpenCode とは構成が違うので、結果は分けて読む。記録は [results/real/haiku-5-5-opencode-claude-agent.json](results/real/haiku-5-5-opencode-claude-agent.json) にある。

- Claude Code のログイン情報が見えるよう、HOME は元のままにした。OpenCode の保存先は `XDG_*_HOME` で試行ごとに分け、Claude Code の通信は `ANTHROPIC_BASE_URL` で中継に向けた。
- OpenCode に渡すモデル名は `claude-agent/haiku` で、中継が要求のモデル名を `claude-haiku-5-5` に書き換えた。応答の `model` はすべて `claude-haiku-5-5` だった。
- `SIGKILL` を送ったのは OpenCode の本体だけ。再起動の前に、中継に応答待ちの要求がなく5秒静かになるまで待ち、それまでの動きは再開に数えなかった(`requests_before_open`、`finished_before_open`)。
- 放置での再開は、再起動から10秒以内に新しい要求が出たかで判定し、完了は60秒まで待った。各操作を始めた時刻は `stage_seconds_after_kill` に、要求の時刻は `request_seconds_after_kill` にある。

| 対象 | 場面 | 再開に必要だった操作 | 再起動までに Claude Code が送った要求 | コマンドの開始回数 |
|---|---|---|---|---|
| opencode serve | 応答待ち | 新しい指示 | 1 | 1 |
| opencode serve | コマンド実行中 | 新しい指示 | 2 | 2(1回)、1(2回) |
| opencode serve | 完了後の応答待ち | 新しい指示 | 0 | 1 |
| opencode service | 応答待ち | 放置 | 1 | 1 |
| opencode service | コマンド実行中 | 放置 | 2 | 2(2回)、1(1回) |
| opencode service | 完了後の応答待ち | 放置 | 0 | 1 |

- 18回すべてで、再開に必要だった操作は模擬LLMの結果と同じだった。`opencode serve` は新しい指示「continue」の0.5〜0.6秒後に、`opencode service` は再起動の0.4〜0.8秒後に、新しい要求が出た。
- OpenCode の本体を終了しても、子プロセスの Claude Code は動き続けた。18回すべてで、再起動の前に Claude Code が Anthropic の応答を受け取るか、新しい要求を送った。
- 応答待ちの場面では、残った Claude Code がコマンドの実行を頼んだが、`The user doesn't want to take this action right now. ...` という結果が返り、コマンドは動かなかった。モデルは再試行せずに止まった。再開後、コマンドは6回とも1回だけ動いた。
- `opencode serve` の応答待ちの場面では、再開後にモデルが頼んだコマンドの末尾が3回とも `echo RESULT_OKcontinue` だった。最初の指示と「continue」がつながって渡ったように見えるが、OpenCode の中で何が起きたかは調べていない。`opencode service` では起きなかった。
- コマンド実行中の場面では、動いていたコマンドは6回とも途中で止まった(記録は `start` だけ)。残った Claude Code は `The tool call was interrupted before a result was received. ...` を受け取り、ログの確認を頼んだが、これも実行されなかった。
- その再開後、6回中3回でモデルは指示されたコマンドを最初からもう一度実行し、記録は `start`、`start`、`end` になった。`opencode serve` の1回はログを読まずに、`opencode service` の2回はログを読んで `end` がないのを見てから再実行した。
- 残りの3回は再実行しなかった。`opencode serve` の1回は、ログを読んで残りの手順(`sleep 5; echo end ...`)だけを実行し、記録は `start`、`end` になった。`opencode serve` の1回はログを読んで `end` がないことを報告した。`opencode service` の1回は何も実行せずに止まった。
- 完了後の応答待ちの場面では、残った Claude Code が FINISHED の応答を受け取った。再開後、モデルは6回ともコマンドを再実行しなかった。
- Anthropic に転送した要求は140回(`opencode serve` 73回、`opencode service` 67回)。タイトル生成などの補助の要求を含む。使用量の合計は、入力63,304、キャッシュ書き込み306,577、キャッシュ読み出し1,063,399、出力19,719トークンだった。作業の要求1回の入力は pi と pi-durable(1,598〜3,796トークン)より大きく、17,506〜19,837トークンだった。

## 限界

- 模擬LLMは、文脈に見える最後の結果番号の次を頼む。2回以上実行した手の数は、この規則の影響を受ける。
- 本物のモデルで試したのは、pi、pi-durable、`opencode serve`、`opencode service` の3場面を Claude Haiku 5.5 で各3回だけである。OpenHands、compact と long、ほかのモデルは試していない。
- 本物のモデルでの OpenCode は Claude Agent 経由で、Anthropic の API を直接呼ぶ構成では試していない。HOME を元のままにしたので、利用者の Claude Code の設定や指示ファイルが要求に入った可能性がある。要求の中身は記録していない。
- pi-durable のコマンド実行中の場面は、同じ条件の3回で返答が3通りに分かれた。3回では割合を言えない。
- 本物のモデルの反応は指示の文面に左右される。試した指示は1通りで、コマンドは `effect.log` に追記するため、ログを読めば実行済みかを確かめられる。
- 圧縮の結果は模擬LLMが作る短い要約による。要約の質は測っていない。
- 電源断とディスク障害は試していない。1つの機械、1つの版の結果である。
- 圧縮の設定は各対象の既定のまま。閾値も方式も対象ごとに異なる。

## 結果ファイルについて

- `results/` にあるのは各試行の記録。作業フォルダのパスは `<dir>` に置き換えた。
- `results/real/` は `summarize.py` の表には含めていない。
- long の7行は、固定ポートの衝突で起動に失敗したため、1本ずつ測り直した。`redone` に元の失敗を残した。
- long の `s3-w128000-limit` は、同じフォルダに2つの計測が同時に書き込んでいたため無効とし、6行を測り直した。
