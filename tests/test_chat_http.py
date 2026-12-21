"""대화 목록·이전 대화 HTTP API 시험. WebSocket으로 메시지를 만든 뒤 HTTP로 조회한다."""

from collections.abc import Callable

from fastapi.testclient import TestClient


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def chat(http: TestClient, sender_token: str, to: str, bodies: list[str]) -> None:
    with http.websocket_connect("/ws") as socket:
        socket.send_json({"type": "auth", "token": sender_token})
        socket.receive_json()  # ready
        for n, body in enumerate(bodies):
            socket.send_json({"type": "send", "to": to, "body": body, "client_id": f"{to}-{n}"})
            socket.receive_json()  # 저장 확인을 받아야 다음으로


def test_대화_목록에_마지막_메시지와_안_읽은_수가_있다(
    message_http: TestClient, token_for: Callable[[str], str]
) -> None:
    chat(message_http, token_for("kim"), "lee", ["안녕하세요", "자료 보냈습니다"])
    resp = message_http.get("/conversations", headers=bearer(token_for("lee")))
    assert resp.status_code == 200
    [conversation] = resp.json()
    assert conversation["peer"] == "kim"
    assert conversation["unread"] == 2
    assert conversation["last_message"]["body"] == "자료 보냈습니다"


def test_이전_대화를_before로_나눠_받는다(
    message_http: TestClient, token_for: Callable[[str], str]
) -> None:
    chat(message_http, token_for("kim"), "lee", [f"메시지 {n}" for n in range(1, 6)])
    lee = bearer(token_for("lee"))
    conversation_id = message_http.get("/conversations", headers=lee).json()[0]["id"]
    url = f"/conversations/{conversation_id}/messages"
    latest = message_http.get(url, params={"limit": 2}, headers=lee).json()
    assert [m["body"] for m in latest] == ["메시지 4", "메시지 5"]
    older = message_http.get(url, params={"limit": 2, "before": latest[0]["id"]}, headers=lee)
    assert [m["body"] for m in older.json()] == ["메시지 2", "메시지 3"]


def test_남의_대화는_404_토큰이_없으면_401(
    message_http: TestClient, token_for: Callable[[str], str]
) -> None:
    chat(message_http, token_for("kim"), "lee", ["둘만의 대화"])
    kim, park = bearer(token_for("kim")), bearer(token_for("park"))
    conversation_id = message_http.get("/conversations", headers=kim).json()[0]["id"]
    url = f"/conversations/{conversation_id}/messages"
    assert message_http.get(url, headers=park).status_code == 404  # 박지호는 참여자가 아님
    assert message_http.get(url).status_code == 401
    assert message_http.get(url, params={"limit": 500}, headers=kim).status_code == 422
