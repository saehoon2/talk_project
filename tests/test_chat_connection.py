"""앱의 실시간 연결 시험. 진짜 메시지 서버를 테스트 안에서 띄워(빈 포트) WebSocket으로 붙는다."""

import socket
import threading
import time
from collections.abc import Iterator

import pytest
import uvicorn
from auth_service.demo_users import DEMO_PASSWORD
from auth_service.tokens import issue_access_token
from fastapi.testclient import TestClient
from message_server.api import create_app
from message_server.store import MemoryChatStore
from messenger_client.auth_client import AuthClient, AuthOfflineError
from messenger_client.chat_connection import ChatConnection, OfflineError
from messenger_client.session import Session
from pytestqt.qtbot import QtBot
from shared.auth_api import TokenResponse
from shared.chat import MessageEvent, ReadyEvent


@pytest.fixture
def live_ws(public_key: bytes) -> Iterator[str]:
    """메시지 서버를 별도 스레드에서 실제로 띄우고 ws:// 주소를 준다. 테스트가 끝나면 끈다."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))  # 0번 = 비어 있는 아무 포트나
    port = sock.getsockname()[1]
    app = create_app(public_key, MemoryChatStore())
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"ws://127.0.0.1:{port}/ws"
    server.should_exit = True
    thread.join(timeout=5)


def make_session(auth_http: TestClient, username: str) -> Session:
    auth = AuthClient(auth_http)
    tokens = auth.login(username, DEMO_PASSWORD)
    return Session(auth, tokens, auth.me(tokens.access_token))


def test_붙으면_ready를_받고_보낸_메시지의_확인이_온다(
    qtbot: QtBot, live_ws: str, auth_http: TestClient
) -> None:
    connection = ChatConnection(live_ws, make_session(auth_http, "kim"))
    with qtbot.waitSignal(connection.event_received, timeout=5000) as ready:
        connection.start()
    assert isinstance(ready.args[0], ReadyEvent)
    with qtbot.waitSignal(connection.event_received, timeout=5000) as confirmed:
        client_id = connection.send_message("lee", "회의실 예약했어요")
    event = confirmed.args[0]
    assert isinstance(event, MessageEvent)
    assert event.client_id == client_id
    connection.stop()


def test_만료된_토큰이면_갱신해서_다시_붙는다(
    qtbot: QtBot, live_ws: str, auth_http: TestClient, private_key: bytes
) -> None:
    auth = AuthClient(auth_http)
    tokens = auth.login("kim", DEMO_PASSWORD)
    expired = issue_access_token("kim", "employee", "영업팀", private_key, now=1_000_000)
    stale = TokenResponse(access_token=expired, expires_in=900, refresh_token=tokens.refresh_token)
    session = Session(auth, stale, auth.me(tokens.access_token))
    connection = ChatConnection(live_ws, session)
    with qtbot.waitSignal(connection.event_received, timeout=5000) as ready:
        connection.start()  # 첫 시도: 4401로 거절 → 갱신 → 두 번째 시도에서 ready
    assert isinstance(ready.args[0], ReadyEvent)
    assert session.access_token != expired
    connection.stop()


def test_서버가_꺼져_있으면_기다렸다_다시_시도한다고_알린다(
    qtbot: QtBot, auth_http: TestClient
) -> None:
    connection = ChatConnection("ws://127.0.0.1:9/ws", make_session(auth_http, "kim"))
    with qtbot.waitSignal(connection.status_changed, timeout=8000) as status:
        connection.start()
    assert status.args[0] == "연결이 끊겼습니다 · 1초 뒤 다시 연결합니다"
    with pytest.raises(OfflineError):
        connection.send_message("lee", "안 갈 메시지")
    started = time.monotonic()
    connection.stop()  # 기다리는 중이어도 바로 멈춘다
    assert time.monotonic() - started < 0.5


class DownAuth(AuthClient):
    """처음 몇 번은 답하지 못하는 인증 서버."""

    def __init__(self, http: TestClient, failures: int) -> None:
        super().__init__(http)
        self.failures = failures

    def refresh(self, refresh_token: str) -> TokenResponse:
        if self.failures:
            self.failures -= 1
            raise AuthOfflineError("서버에 연결할 수 없습니다")
        return super().refresh(refresh_token)


def test_갱신할_때_인증_서버가_잠깐_꺼져도_기다렸다_다시_붙는다(
    qtbot: QtBot, live_ws: str, auth_http: TestClient, private_key: bytes
) -> None:
    auth = DownAuth(auth_http, failures=1)
    tokens = auth.login("kim", DEMO_PASSWORD)
    expired = issue_access_token("kim", "employee", "영업팀", private_key, now=1_000_000)
    stale = TokenResponse(access_token=expired, expires_in=900, refresh_token=tokens.refresh_token)
    connection = ChatConnection(live_ws, Session(auth, stale, auth.me(tokens.access_token)))
    said: list[str] = []
    connection.status_changed.connect(said.append)
    with qtbot.waitSignal(connection.event_received, timeout=6000) as ready:
        connection.start()
    assert isinstance(ready.args[0], ReadyEvent)
    assert said[0] == "연결이 끊겼습니다 · 1초 뒤 다시 연결합니다"
    connection.stop()
