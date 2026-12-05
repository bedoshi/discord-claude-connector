"""MCP ツール定義。"""
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

import attachments as files_module
from attachments import Attachment
from discord_api import request

# ID は URL パスに埋め込むので、数字以外を受け付けない
Snowflake = Annotated[str, Field(pattern=r"^[0-9]{15,22}$")]
Content = Annotated[str, Field(max_length=2000)]
Files = Annotated[list[Attachment], Field(max_length=10)]

TEXT_TYPES = (0, 5)  # テキスト、アナウンス
FORUM_TYPES = (15, 16)  # フォーラム、メディア
PUBLIC_THREAD = 11

READ = ToolAnnotations(read_only_hint=True)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False)


def _message(data: dict) -> dict:
    author = data.get("author", {})
    return {
        "id": data["id"],
        "channelId": data["channel_id"],
        "author": author.get("global_name") or author.get("username"),
        "authorId": author.get("id"),
        "content": data.get("content", ""),
        "timestamp": data.get("timestamp"),
        "replyToMessageId": (data.get("message_reference") or {}).get("message_id"),
        "threadId": (data.get("thread") or {}).get("id"),
        "embeds": data.get("embeds", []),
        "attachments": [{"filename": a["filename"], "url": a["url"], "size": a["size"]}
                        for a in data.get("attachments", [])],
    }


def _thread(data: dict) -> dict:
    return {
        "id": data["id"],
        "name": data.get("name"),
        "parentChannelId": data.get("parent_id"),
        "messageCount": data.get("message_count"),
        "archived": data.get("thread_metadata", {}).get("archived"),
    }


def _body(content: str | None, files: list[tuple[str, bytes]]) -> dict:
    if not content and not files:
        raise ToolError("本文か添付ファイルのどちらかが必要です")
    # @everyone やロールへの一斉通知は送らない
    body: dict = {"content": content or "", "allowed_mentions": {"parse": ["users"]}}
    if files:
        body["attachments"] = [{"id": i, "filename": name} for i, (name, _) in enumerate(files)]
    return body


def _post(channel_id: str, body: dict, files: list[tuple[str, bytes]]) -> dict:
    return _message(request("POST", f"/channels/{channel_id}/messages", body=body, files=files))


def register(mcp: MCPServer) -> None:
    @mcp.tool(annotations=READ)
    def list_servers() -> list[dict]:
        """bot が参加しているサーバの一覧。"""
        return [{"id": g["id"], "name": g["name"]} for g in request("GET", "/users/@me/guilds")]

    @mcp.tool(annotations=READ)
    def list_channels(server_id: Snowflake) -> list[dict]:
        """サーバのチャンネル一覧。type は 0=テキスト, 5=アナウンス, 15=フォーラム など。"""
        return [{"id": c["id"], "name": c["name"], "type": c["type"], "parentId": c.get("parent_id")}
                for c in request("GET", f"/guilds/{server_id}/channels")]

    @mcp.tool(annotations=READ)
    def list_threads(channel_id: Snowflake, include_archived: bool = True) -> list[dict]:
        """チャンネルやフォーラムのスレッド一覧。アーカイブ済みは公開スレッドの新しい100件まで。"""
        channel = request("GET", f"/channels/{channel_id}")
        active = request("GET", f"/guilds/{channel['guild_id']}/threads/active")["threads"]
        threads = [t for t in active if t.get("parent_id") == channel_id]
        if include_archived:
            threads += request("GET", f"/channels/{channel_id}/threads/archived/public",
                               params={"limit": 100})["threads"]
        return [_thread(t) for t in threads]

    @mcp.tool(annotations=READ)
    def read_messages(
        channel_id: Snowflake,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
        before_message_id: Snowflake | None = None,
    ) -> list[dict]:
        """チャンネルまたはスレッドのメッセージを古い順で返す。
        さらに遡るには、先頭の id を before_message_id に指定する。"""
        data = request("GET", f"/channels/{channel_id}/messages",
                       params={"limit": limit, "before": before_message_id})
        return [_message(m) for m in reversed(data)]

    @mcp.tool(annotations=WRITE)
    def send_message(
        channel_id: Snowflake,
        content: Content | None = None,
        attachments: Files | None = None,
        reply_to_message_id: Snowflake | None = None,
    ) -> dict:
        """チャンネルまたはスレッドに投稿する。ファイル添付と返信に対応。"""
        files = files_module.load(attachments)
        body = _body(content, files)
        if reply_to_message_id:
            body["message_reference"] = {"message_id": reply_to_message_id}
        return _post(channel_id, body, files)

    @mcp.tool(annotations=WRITE)
    def create_thread(
        channel_id: Snowflake,
        name: Annotated[str, Field(min_length=1, max_length=100)],
        content: Content | None = None,
        attachments: Files | None = None,
        from_message_id: Snowflake | None = None,
    ) -> dict:
        """スレッドを作る。フォーラムでは投稿になり、content か添付が必須。
        テキストチャンネルでは from_message_id を指定するとそのメッセージから派生し、
        省くと単独の公開スレッドになる。content や添付はスレッドの最初の投稿になる。"""
        kind = request("GET", f"/channels/{channel_id}")["type"]
        if kind not in TEXT_TYPES + FORUM_TYPES:
            raise ToolError("このチャンネルにはスレッドを作れません")
        # 添付の失敗で空のスレッドが残らないよう、作成前に読み込む
        files = files_module.load(attachments)
        body = _body(content, files) if content or files else None

        if kind in FORUM_TYPES:
            if from_message_id or body is None:
                raise ToolError("フォーラムでは content か添付が必要で、from_message_id は使えません")
            return _thread(request("POST", f"/channels/{channel_id}/threads",
                                   body={"name": name, "message": body}, files=files))

        if from_message_id:
            thread = request("POST", f"/channels/{channel_id}/messages/{from_message_id}/threads",
                             body={"name": name})
        else:
            # アナウンスチャンネルはメッセージからしかスレッドを作れない
            if kind != 0:
                raise ToolError("このチャンネルでは from_message_id が必要です")
            thread = request("POST", f"/channels/{channel_id}/threads",
                             body={"name": name, "type": PUBLIC_THREAD})
        result = _thread(thread)
        if body:
            try:
                result["firstMessage"] = _post(thread["id"], body, files)
            except ToolError as e:
                raise ToolError(
                    f"スレッド {thread['id']} は作成済みですが投稿に失敗しました。"
                    f"send_message で再投稿してください: {e}") from e
        return result
