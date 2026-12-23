# lab

Zennの原稿と、記事の結果を再現するためのコードを管理します。

## 記事を書く

Node.js 24 と npm を使います。初回は `npm ci`、プレビューは `npm run preview` で起動します。

1. `npm run article -- --slug <slug>` で下書きを作成します。山括弧を含めて、半角英小文字・数字・ハイフン・アンダースコアからなる12〜50文字のIDに置き換えます。
2. `articles/<slug>.md` を編集し、図は `images/<slug>/` に置きます。本文からは `![](/images/<slug>/figure.png)` の形式で参照します。
3. 実験があれば `experiments/<slug>/` に置き、記事から `https://github.com/suzu6/lab/tree/main/experiments/<slug>` にリンクします。公開後はslugを維持します。
4. `npm run check` と [プレビュー](http://localhost:8000) で確認します。

## 実験を残す

実験ごとに依存関係を固定し、READMEに目的、実行環境、入力、再現コマンド、検証方法、結果と限界を記録します。集計値と作図コードを保存し、大きな中間生成物は各実験の `scratch/` に置きます。実験の追加時に、必要に応じて短時間のテストをCIに追加します。

## 公開する

[Zennの設定](https://zenn.dev/dashboard/deploys?tab=repo_settings)でこのリポジトリの main を連携します。公開する記事だけ `published: true` にしてマージします。公開リポジトリでは下書きやブランチもGitHubから読めます。

CIはslug、記事冒頭の設定、Markdown内のローカル画像、対応する実験へのリンクを確認します。公開前にZennの表示とデプロイ結果も確認してください。

[Zenn CLI](https://zenn.dev/zenn/articles/zenn-cli-guide) · [GitHub連携](https://zenn.dev/zenn/articles/connect-to-github)
