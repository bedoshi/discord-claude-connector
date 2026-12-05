"""Lambda Function URL 向けのステートレス MCP サーバ。"""
import hmac
import os

from mangum import Mangum
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

import tools

mcp = MCPServer("discord", instructions="Discord のメッセージとスレッドを bot 権限で読み書きする。")
tools.register(mcp)


def _authorized(headers: dict[bytes, bytes]) -> bool:
    key = os.environ.get("MCP_API_KEY", "")
    given = headers.get(b"authorization", b"")
    return bool(key) and hmac.compare_digest(given, f"Bearer {key}".encode())


def create_app():
    inner = mcp.streamable_http_app(
        stateless_http=True,
        json_response=True,
        # Host ヘッダは Function URL ごとに変わる。認証は API キーで行う
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    async def app(scope, receive, send):
        if scope["type"] == "http" and not _authorized(dict(scope["headers"])):
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"text/plain")]})
            await send({"type": "http.response.body", "body": b"Unauthorized"})
            return
        await inner(scope, receive, send)

    return app


def handler(event, context):
    # SDK のセッションマネージャは1回しか起動できないため、呼び出しごとに作る
    return Mangum(create_app(), lifespan="on")(event, context)
