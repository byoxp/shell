# Build Your Own Shell

C11 と POSIX API で小さなシェルを作る学習用リポジトリです。コマンド実行から始め、引数の解析、シェルの状態管理、ファイルディスクリプタとパイプによるプロセス間通信を順に学びます。`src/main.c` には雛形が入っています。

## 動作環境とビルド

基準環境は Ubuntu 24.04 です。GNU Make、GCC、Python 3（3.10 以上）、Linux の標準コマンドを使います。

```sh
sudo apt-get install build-essential python3
make build
printf 'uname\n' | ./build/byosh
```

`make build` は `build/byosh` を生成します。例の `uname` は Stage 1 の実装後に `Linux` を出力します。

## 教材

1. [Command Execution](docs/01-execution.md)
2. [Argument Parsing](docs/02-arguments.md)
3. [Built-in Commands](docs/03-builtins.md)
4. [Redirection](docs/04-redirection.md)
5. [Pipeline](docs/05-pipelines.md)

各ステージでは、仕様、必要な仕組み、実装の進め方、手元での確認方法と振り返りを説明します。順番に読み、`src/main.c` を編集してください。C の関数、ポインタ、配列、動的メモリ確保、基本的なコマンド操作を前提にします。各 API の詳細は Ubuntu の `man 2 fork`、`man 3 execvp`、`man 2 pipe` のように節番号を指定して参照できます。

`make test` は毎回全ステージを採点するので、実装中は取り組んでいるステージまでの合否を確認します。手元の例はシェルに送る入力と、作業用ディレクトリで実行するコマンドを区別してください。ファイルを作る例は空の作業用ディレクトリで試せます。

## ローカル採点

```sh
make test
```

採点はビルドし直してから、ケースごとに一時ディレクトリでシェルを実行します。各ケースの制限は2秒、ビルドの制限は30秒です。端末に合否と理由を表示し、リポジトリ直下に [result.json](docs/result-json.md) を生成します。初期雛形ではビルドが成功し、採点は不合格になります。

失敗した場合は、端末のステージ名、テスト名、期待値と実測値を確認します。ビルド失敗の場合は冒頭のコンパイラ診断を確認します。個別の入力は [tests/grade.py](tests/grade.py) の `Case` から調べられます。ファイルや作業ディレクトリに依存するケースは、手元でも空の一時ディレクトリに同じファイルを用意して再現できます。パイプのタイムアウトが起きたら、親と子それぞれで使わなくなったFDを閉じる箇所と、全段の起動前に待機していないかを確認してください。

## GitHub で Fork して採点

1. GitHub のリポジトリ画面で **Fork** を選び、自分のアカウントに作成します。
2. Fork の **Actions** タブを開き、ワークフローを有効化する案内が表示されたら承認します。無効のままなら **Settings → Actions → General** の許可設定を確認します。
3. Fork をクローンし、実装をコミットして Fork へ Push すると、**Grade Shell** が実行されます。既定ブランチにワークフローファイルがあれば、**Actions → Grade Shell → Run workflow** から手動実行もできます。[GitHub の手動実行ガイド](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)
4. 実行画面の **Summary** で全ステージの合否を確認します。採点に失敗した場合も、採点スクリプトが結果を生成できれば **Artifacts** の `byosh-result` から JSON をダウンロードできます。

## 対象範囲

雛形から実装する範囲は、非対話的な行入力と上記5ステージです。プロンプト、行編集、エスケープ、展開、コマンド置換、ジョブ制御、制御演算子（`&&`、`;` など）は対象外です。

自分で書いた信頼できる実装を採点してください。採点時は子に渡す環境変数を限定し、タイムアウト時に同じプロセスグループを終了します。ローカル実行も GitHub Actions も、第三者のコードを隔離する用途には使えません。独自のプロセスグループへ移動した子孫にはこの終了処理が届きません。

## PoC の評価項目

- 雛形からステージを順に実装でき、失敗した入出力契約を診断から特定できるか。
- 一時的な参照実装が全件合格し、引数・引用符・作業ディレクトリ・追記・パイプの終了・終了コードの不具合を検出できるか。
- ローカルと CI が同じコマンドを使い、ビルド失敗を含む全ステージの結果を、同じ JSON 形式で読み取れるか。
