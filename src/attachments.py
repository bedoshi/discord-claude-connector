"""投稿に添付するファイルの組み立て。"""
import base64
import binascii
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

# Lambda Function URL のリクエスト上限 (6MB) より小さくする
MAX_TOTAL_BYTES = 4 * 1024 * 1024


class Attachment(BaseModel):
    """text, base64, url のどれか1つを指定する。"""

    filename: str = Field(min_length=1, max_length=200)
    text: str | None = Field(None, description="テキストファイルの中身 (UTF-8 で保存)")
    base64: str | None = Field(None, description="バイナリの base64")
    url: str | None = Field(None, description="公開されている https の URL")


def _download(url: str) -> bytes:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ToolError("添付の URL は https のみ指定できます")
    addresses = socket.getaddrinfo(parts.hostname, parts.port or 443)
    if not all(ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ToolError("内部ネットワーク宛ての URL は指定できません")
    buffer = bytearray()
    with httpx.stream("GET", url, timeout=10.0, follow_redirects=False) as res:
        if res.status_code != 200:
            raise ToolError(f"添付を取得できません: HTTP {res.status_code}")
        for chunk in res.iter_bytes():
            buffer += chunk
            if len(buffer) > MAX_TOTAL_BYTES:
                raise ToolError("添付が大きすぎます")
    return bytes(buffer)


def _content(item: Attachment) -> bytes:
    if sum(v is not None for v in (item.text, item.base64, item.url)) != 1:
        raise ToolError("添付には text, base64, url のどれか1つを指定してください")
    if item.text is not None:
        return item.text.encode()
    if item.url is not None:
        return _download(item.url)
    try:
        return base64.b64decode(item.base64, validate=True)
    except binascii.Error as e:
        raise ToolError("base64 の形式が正しくありません") from e


def load(items: list[Attachment] | None) -> list[tuple[str, bytes]]:
    files = [(item.filename, _content(item)) for item in items or []]
    if sum(len(data) for _, data in files) > MAX_TOTAL_BYTES:
        raise ToolError("添付の合計が大きすぎます (上限 4MB)")
    return files
