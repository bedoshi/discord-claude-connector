"""Discord REST API の最小クライアント (Gateway 接続は使わない)。"""
import json
import os
import time
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

BASE_URL = "https://discord.com/api/v10"
USER_AGENT = "DiscordBot (https://example.invalid/discord-mcp, 0.1.0)"
MAX_RETRY_WAIT = 5.0

_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(base_url=BASE_URL, timeout=15.0, headers={"User-Agent": USER_AGENT})
    return _client


def request(method: str, path: str, *, params: dict | None = None, body: dict | None = None,
            files: list[tuple[str, bytes]] | None = None) -> Any:
    kwargs: dict[str, Any] = {
        "headers": {"Authorization": f"Bot {os.environ['DISCORD_BOT_TOKEN']}"}
    }
    if params:
        kwargs["params"] = {k: v for k, v in params.items() if v is not None}
    if files:
        kwargs["data"] = {"payload_json": json.dumps(body)}
        kwargs["files"] = [(f"files[{i}]", f) for i, f in enumerate(files)]
    elif body is not None:
        kwargs["json"] = body

    for attempt in range(3):
        res = client().request(method, path, **kwargs)
        if res.status_code != 429 or attempt == 2:
            break
        wait = float(res.headers.get("Retry-After", "1"))
        if wait > MAX_RETRY_WAIT:
            break
        time.sleep(wait)

    if res.status_code >= 400:
        raise ToolError(f"Discord API error {res.status_code}: {res.text[:1000]}")
    return res.json() if res.content else None
