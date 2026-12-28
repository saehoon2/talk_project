"""WebSocket 채팅 시험. TestClient로 네트워크 없이 여러 연결을 동시에 연다."""

import time
from collections.abc import Callable

import pytest
from auth_service.tokens import ACCESS_TTL_SECONDS, issue_access_token
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

Socket = WebSocketTestSession


def login(socket: Socket, token: str) -> None:
    """토큰을 보내고 ready를 받는다."""
    socket.send_json({"type": "auth", "token": token})
    assert socket.receive_json()["type"] == "ready"


def send(socket: Socket, to: str, body: str, client_id: str) -> None:
    socket.send_json({"type": "send", "to": to, "body": body, "client_id": client_id})


def test_토큰이_없으면_4401로_닫는다(message_http: TestClient) -> None:
    with message_http.websocket_connect("/ws") as socket:
        send(socket, "lee", "안녕", "c-1")  # 토큰 없이 바로 메시지
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    assert closed.value.code == 4401


def test_엉터리_토큰도_4401(message_http: TestClient) -> None:
    with message_http.websocket_connect("/ws") as socket:
        socket.send_json({"type": "auth", "token": "a.b.c"})
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    assert closed.value.code == 4401


def test_보낸_메시지가_상대에게_실시간으로_간다(
    message_http: TestClient, token_for: Callable[[str], str]
) -> None:
    with message_http.websocket_connect("/ws") as kim:
        login(kim, token_for("kim"))
        with message_http.websocket_connect("/ws") as lee:
            login(lee, token_for("lee"))
            assert kim.receive_json() == {"type": "presence", "username": "lee", "online": True}

            send(kim, "lee", "회의 3시로 옮겨요", "c-1")
            mine = kim.receive_json()  # 보낸 사람에게는 '저장됨' 확인 (client_id 포함)
            theirs = lee.receive_json()  # 받는 사람에게는 새 메시지
            assert mine["client_id"] == "c-1"
            assert theirs["client_id"] is None
            assert theirs["message"]["body"] == "회의 3시로 옮겨요"
            assert theirs["message"]["sender"] == "kim"
            assert mine["message"]["id"] == theirs["message"]["id"]
        # with를 빠져나옴 = 이서연이 앱을 닫음
        assert kim.receive_json() == {"type": "presence", "username": "lee", "online": False}


def test_같은_메시지를_다시_보내도_상대는_한_번만_받는다(
    message_http: TestClient, token_for: Callable[[str], str]
) -> None:
    with message_http.websocket_connect("/ws") as kim, message_http.websocket_connect("/ws") as lee:
        login(kim, token_for("kim"))
        login(lee, token_for("lee"))
        kim.receive_json()  # lee 접속 알림
        send(kim, "lee", "한 번만", "same-id")
        send(kim, "lee", "한 번만", "same-id")  # 확인을 못 받아 다시 보낸 상황
        first, second = kim.receive_json(), kim.receive_json()
        assert first["message"]["id"] == second["message"]["id"]
        assert lee.receive_json()["message"]["body"] == "한 번만"
        send(kim, "lee", "다음 메시지", "next-id")
        kim.receive_json()
        assert lee.receive_json()["message"]["body"] == "다음 메시지"  # 사이에 중복이 없음


def test_읽음_표시는_상대에게_알려_준다(
    message_http: TestClient, token_for: Callable[[str], str]
) -> None:
    with message_http.websocket_connect("/ws") as kim, message_http.websocket_connect("/ws") as lee:
        login(kim, token_for("kim"))
        login(lee, token_for("lee"))
        kim.receive_json()
        send(kim, "lee", "확인 부탁드려요", "c-1")
        kim.receive_json()
        message = lee.receive_json()["message"]
        conversation_id, up_to = message["conversation_id"], message["id"]
        lee.send_json({"type": "read", "conversation_id": conversation_id, "up_to": up_to})
        assert kim.receive_json() == {
            "type": "read_receipt",
            "conversation_id": conversation_id,
            "reader": "lee",
            "up_to": up_to,
        }


def test_잘못된_요청에는_error로_답하고_연결은_유지한다(
    message_http: TestClient, token_for: Callable[[str], str]
) -> None:
    with message_http.websocket_connect("/ws") as kim:
        login(kim, token_for("kim"))
        kim.send_text("이건 JSON이 아님")
        assert kim.receive_json() == {"type": "error", "detail": "형식이 맞지 않는 메시지입니다"}
        send(kim, "kim", "나에게", "c-1")
        assert kim.receive_json()["detail"] == "자기 자신에게는 보낼 수 없습니다"
        kim.send_json({"type": "read", "conversation_id": 999, "up_to": 1})
        assert kim.receive_json()["detail"] == "참여하지 않은 대화입니다"


def test_토큰이_끝나면_연결도_끊는다(message_http: TestClient, private_key: bytes) -> None:
    almost_over = int(time.time()) - ACCESS_TTL_SECONDS + 1
    token = issue_access_token("kim", "employee", "영업팀", private_key, now=almost_over)
    with message_http.websocket_connect("/ws") as socket:
        login(socket, token)
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    assert closed.value.code == 4401
