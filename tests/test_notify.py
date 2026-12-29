"""/notify 시험: 업무도우미 서버가 메시지 서버를 통해 사람에게 알림을 전한다."""

from collections.abc import Callable, Iterator

import pytest
from agent_server.core.notify import NotifyError
from agent_server.notifier_http import HttpNotifier
from fastapi.testclient import TestClient
from message_server.api import create_app
from message_server.store import MemoryChatStore

KEY = "test-service-key"


@pytest.fixture
def message_http(public_key: bytes) -> Iterator[TestClient]:
    with TestClient(create_app(public_key, MemoryChatStore(), notify_key=KEY)) as http:
        yield http


def test_알림은_받는_사람에게_실시간으로_간다(
    message_http: TestClient, token_for: Callable[[str], str]
) -> None:
    with message_http.websocket_connect("/ws") as lee:
        lee.send_json({"type": "auth", "token": token_for("lee")})
        lee.receive_json()  # ready
        message_id = HttpNotifier(message_http, KEY).notify("lee", "[kim님의 전달] 3시 회의")
        event = lee.receive_json()
    assert event["type"] == "message"
    assert event["message"]["sender"] == "assistant"
    assert event["message"]["body"] == "[kim님의 전달] 3시 회의"
    assert event["message"]["id"] == message_id


def test_같은_notice_id는_한_번만_저장한다(message_http: TestClient) -> None:
    body = {"to": "lee", "body": "알림", "notice_id": "n-1"}
    headers = {"X-Service-Key": KEY}
    first = message_http.post("/notify", json=body, headers=headers).json()
    again = message_http.post("/notify", json=body, headers=headers).json()
    assert first == again


def test_열쇠가_없거나_틀리면_401(message_http: TestClient) -> None:
    body = {"to": "lee", "body": "가짜 알림", "notice_id": "n-1"}
    assert message_http.post("/notify", json=body).status_code == 401
    wrong = message_http.post("/notify", json=body, headers={"X-Service-Key": "guess"})
    assert wrong.status_code == 401
    with pytest.raises(NotifyError, match="401"):
        HttpNotifier(message_http, "guess").notify("lee", "가짜 알림")


def test_열쇠를_정하지_않은_서버는_notify를_닫아_둔다(public_key: bytes) -> None:
    closed = TestClient(create_app(public_key, MemoryChatStore()))  # notify_key 없음
    body = {"to": "lee", "body": "알림", "notice_id": "n-1"}
    assert closed.post("/notify", json=body, headers={"X-Service-Key": ""}).status_code == 401
