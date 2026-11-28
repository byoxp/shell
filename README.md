# Build Your Own Shell

C11 と POSIX API を使い、コマンドを実行する小さなシェルを作る教材です。入力の読み取りから始め、引数、組み込みコマンド、リダイレクト、パイプを順番に実装します。採点はローカルと GitHub Actions の両方で利用できます。

## 対象読者と準備

C の変数、条件分岐、ループ、関数、配列、ポインタの基本を学び、Linux の基本的なコマンドを少し使ったことがある人を対象とします。POSIX API やプロセスの知識は準備編から説明します。

基準環境は Ubuntu 24.04 です。GNU Make、GCC、Python 3（3.10 以上）を使います。Ubuntu では次のコマンドでインストールできます。

```sh
sudo apt-get install build-essential python3
```

## 学習の進め方

[Stage 0 — 準備編](docs/00-introduction.md) を読んだら、Stage 1 から順番に仕様と説明を読み、`src/main.c` を自分で編集します。各ステージの小さな実装ステップごとに動作を確認し、最後に採点します。

| ステージ | 作る機能 |
| --- | --- |
| [Stage 1](docs/01-execution.md) | 外部コマンドの実行 |
| [Stage 2](docs/02-arguments.md) | 引数と引用符の解析 |
| [Stage 3](docs/03-builtins.md) | `cd`、`pwd`、`exit` |
| [Stage 4](docs/04-redirection.md) | 入出力リダイレクト |
| [Stage 5](docs/05-pipelines.md) | パイプライン |

## ビルドとテスト

リポジトリのルートで実行します。

```sh
make build
make test
```

`make build` は `build/byosh` を作ります。`make test` はビルドし直し、全ステージを採点して、結果を表示し `result.json` に保存します。初期雛形では多くのテストが不合格になります。未着手のステージも毎回採点されるため、まず取り組んでいるステージの結果を見てください。

## GitHub の Fork から始める

1. GitHub のリポジトリ画面で **Fork** を選び、自分のアカウントにコピーします。
2. Fork の **Actions** タブを開き、有効化の案内が出たら承認します。無効の場合は **Settings → Actions → General** の設定も確認します。
3. Fork の **Code** ボタンから URL をコピーし、手元で `git clone <コピーしたURL>` を実行します。作成されたディレクトリに移動し、上記の手順で学習します。
4. 変更をコミットして Fork に Push すると **Grade Shell** が実行されます。実行画面の **Summary** にステージごとの結果が表示され、生成できた JSON は **Artifacts** の `byosh-result` から取得できます。既定ブランチにワークフローがある場合、**Actions → Grade Shell → Run workflow** から手動実行もできます。[GitHub の手動実行ガイド](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)

## 困ったとき

- コンパイルエラー、`perror`、`man`、終了コード、採点結果の読み方は [Stage 0](docs/00-introduction.md) を参照してください。
- 各ステージの「うまく動かないとき」には、症状ごとの確認点があります。
- 個々の採点入力は [tests/grade.py](tests/grade.py) の `Case`、JSON の項目は [結果形式](docs/result-json.md) で確認できます。

## 対象範囲

非対話的な行入力と5ステージの機能を扱います。プロンプト、行編集、エスケープ、変数展開、コマンド置換、ジョブ制御、`&&` や `;` などの制御演算子は対象外です。

採点は自分で書いた信頼できる実装向けです。テストは一時ディレクトリと制限時間を使い、タイムアウト時には同じプロセスグループを終了します。ローカル実行と GitHub Actions は第三者のコードを安全に隔離する仕組みではありません。独自のプロセスグループへ移動した子孫には終了処理が届きません。
