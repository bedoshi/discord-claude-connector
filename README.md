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

## 2. デプロイ (GitHub Actions)

`main` への push (コードの変更時) か、Actions 画面の手動実行で、ソウルリージョン (ap-northeast-2)にデプロイします。

### 初回だけ: AWS 側の準備

AWS コンソール (ソウルリージョン (ap-northeast-2)) の CloudFormation で `infra/github-oidc.yaml` からスタックを作ります。
スタック名は `discord-claude-connector-bootstrap` など、`discord-claude-connector` 以外にしてください。
GitHub の OIDC プロバイダが登録済みのアカウントでは `CreateOidcProvider` を `false` にします。

### 初回だけ: GitHub 側の準備

1. Settings → Environments で `production` を作り、Deployment branches and tags を `main` だけにする
2. その Environment の **Secrets** (Variables ではない) に次を登録する

| 名前 | 値 |
|---|---|
| `DISCORD_BOT_TOKEN` | Discord の Bot トークン |
| `MCP_API_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(32))"` の出力 |
| `AWS_DEPLOY_ROLE_ARN` | スタック出力の `DeployRoleArn` |
| `LAMBDA_ROLE_ARN` | スタック出力の `LambdaRoleArn` |
| `ARTIFACT_BUCKET` | スタック出力の `ArtifactBucketName` |

値に空白は含めないでください。

### 接続先 URL

Actions のログは公開されるので URL は伏せています。AWS コンソールの CloudFormation で
`discord-claude-connector` スタックの出力 `McpUrl` を確認してください。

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
