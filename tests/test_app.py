import json
import os
import sys

import httpx
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import app  # noqa: E402
import discord_api  # noqa: E402

KEY = "k" * 40
CHANNEL = "123456789012345678"
THREAD = "223456789012345678"
MESSAGE = {"id": "1", "channel_id": CHANNEL, "content": "hi", "author": {"id": "2", "username": "u"}}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", KEY)
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "dummy")


@pytest.fixture
def discord(monkeypatch):
    """Discord を模擬する。kind はチャンネル種別、sent は送られたリクエスト。"""
    state = {"kind": 0, "sent": []}

    def respond(request):
        state["sent"].append(request)
        path = request.url.path.removeprefix("/api/v10")
        if request.method == "GET" and path == f"/channels/{CHANNEL}":
            return httpx.Response(200, json={"id": CHANNEL, "type": state["kind"]})
        if request.method == "GET":
            return httpx.Response(200, json=[MESSAGE])
        if path.endswith("/threads"):
            return httpx.Response(201, json={"id": THREAD, "name": "t", "parent_id": CHANNEL})
        return httpx.Response(200, json=MESSAGE)

    monkeypatch.setattr(discord_api, "_client", httpx.Client(
        base_url=discord_api.BASE_URL, transport=httpx.MockTransport(respond)))
    return state


def invoke(method, params=None, key=KEY):
    """Function URL 形式のイベントでハンドラを呼ぶ。"""
    event = {
        "version": "2.0", "routeKey": "$default", "rawPath": "/mcp", "rawQueryString": "",
        "headers": {"host": "x.lambda-url.ap-northeast-1.on.aws",
                    "authorization": f"Bearer {key}", "content-type": "application/json",
                    "accept": "application/json, text/event-stream"},
        "requestContext": {"http": {"method": "POST", "path": "/mcp", "sourceIp": "127.0.0.1",
                                    "protocol": "HTTP/1.1"}},
        "body": json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}),
        "isBase64Encoded": False,
    }
    res = app.handler(event, None)
    return res["statusCode"], res["body"]


def call(tool, **arguments):
    status, body = invoke("tools/call", {"name": tool, "arguments": arguments})
    assert status == 200, body
    return json.loads(body)["result"]


def test_rejects_wrong_key():
    assert invoke("tools/list", key="wrong")[0] == 401


def test_initialize_and_list_tools_repeatedly():
    status, body = invoke("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "t", "version": "1"}})
    assert status == 200, body
    for _ in range(2):  # warm start でも動くこと
        status, body = invoke("tools/list")
        assert {t["name"] for t in json.loads(body)["result"]["tools"]} == {
            "list_servers", "list_channels", "list_threads", "read_messages",
            "send_message", "create_thread"}


def test_read_messages(discord):
    assert not call("read_messages", channel_id=CHANNEL).get("isError")
    assert discord["sent"][0].headers["authorization"] == "Bot dummy"


def test_send_with_file(discord):
    result = call("send_message", channel_id=CHANNEL,
                  attachments=[{"filename": "a.md", "text": "本文"}])
    assert not result.get("isError"), result
    request = discord["sent"][0]
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert "本文".encode() in request.content


def test_create_thread_then_post(discord):
    result = call("create_thread", channel_id=CHANNEL, name="t", content="first")
    assert not result.get("isError"), result
    assert [r.url.path.removeprefix("/api/v10") for r in discord["sent"][1:]] == [
        f"/channels/{CHANNEL}/threads", f"/channels/{THREAD}/messages"]


def test_create_forum_post(discord):
    discord["kind"] = 15
    result = call("create_thread", channel_id=CHANNEL, name="t",
                  attachments=[{"filename": "a.bin", "base64": "AAE="}])
    assert not result.get("isError"), result
    assert len(discord["sent"]) == 2
    assert b'"message"' in discord["sent"][1].content


def test_rejects_path_injection(discord):
    assert call("read_messages", channel_id="1/../../users/@me")["isError"]
    assert not discord["sent"]


@pytest.mark.parametrize("url", ["http://example.com/a", "https://127.0.0.1:9001/a"])
def test_rejects_unsafe_url(discord, url):
    result = call("send_message", channel_id=CHANNEL, attachments=[{"filename": "a", "url": url}])
    assert result["isError"]
    assert not discord["sent"]
