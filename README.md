# discord_mcp

AWS Lambda (Python 3.14) で動く、claude.ai のカスタムコネクタ用 Discord MCP サーバ。

| ツール | 内容 |
|---|---|
| `list_servers` / `list_channels` / `list_threads` | ID を調べる |
| `read_messages` | チャンネル、スレッドのメッセージを読む |
| `send_message` | 投稿、返信、ファイル添付 |
| `create_thread` | スレッド、フォーラム投稿の作成 (添付可) |

## 1. Discord bot の準備

1. [Developer Portal](https://discord.com/developers/applications) でアプリを作り、Bot のトークンを控える
2. Bot の Privileged Gateway Intents で **Message Content Intent** を有効にする
3. OAuth2 の URL Generator で scope `bot` と次の権限を選び、サーバに招待する:
   View Channels, Read Message History, Send Messages, Send Messages in Threads,
   Create Public Threads, Attach Files

## 2. デプロイ

必要なもの: AWS CLI (認証設定済み)、SAM CLI、Docker。

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"  # API キーを作る
sam build --use-container
sam deploy --guided
```

`DiscordBotToken` と `McpApiKey` を聞かれます。出力の `McpUrl` が接続先です。
Windows では `--use-container` が必要です (付けないと依存の `pywin32` の解決に失敗します)。

## 3. claude.ai に接続

コネクタ設定でカスタムコネクタを追加し、URL に `McpUrl`、リクエストヘッダに
`Authorization: Bearer <McpApiKey>` を指定します。
ヘッダの入力欄がないアカウントではこの方式は使えず、OAuth 対応の追加が必要です。

## ファイル添付

`text` (テキストの中身)、`base64`、`url` (公開 https、リダイレクト不可) のいずれかで指定します。
合計 4MB まで。claude.ai の会話にアップロードした画像や PDF は、そのままでは渡せないことがあります。

## 注意

- API キーを知る人は bot の権限で読み書きできます
- Discord のメッセージは第三者の文章です。投稿ツールは実行前の確認を有効にしてください

## テスト

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```
