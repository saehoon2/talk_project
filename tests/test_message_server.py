from auth_service.demo_users import DEMO_PASSWORD
from fastapi.testclient import TestClient
from message_server.api import create_app
from message_server.store import MemoryChatStore


def test_메시지_서버는_인증_서버가_준_토큰을_알아본다(
    auth_http: TestClient, public_key: bytes
) -> None:
    token = auth_http.post(
        "/auth/login", json={"username": "kim", "password": DEMO_PASSWORD}
    ).json()["access_token"]
    message_http = TestClient(create_app(public_key, MemoryChatStore()))  # 공개키만 받았다
    resp = message_http.get("/whoami", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"username": "kim", "role": "employee", "dept": "영업팀"}


def test_메시지_서버도_토큰이_없으면_401(public_key: bytes) -> None:
    resp = TestClient(create_app(public_key, MemoryChatStore())).get("/whoami")
    assert resp.status_code == 401


def test_메시지_서버는_엉터리_토큰을_거절(public_key: bytes) -> None:
    resp = TestClient(create_app(public_key, MemoryChatStore())).get(
        "/whoami", headers={"Authorization": "Bearer a.b.c"}
    )
    assert resp.json() == {"detail": "토큰이 올바르지 않습니다"}


def test_메시지_서버_health(public_key: bytes) -> None:
    assert (
        TestClient(create_app(public_key, MemoryChatStore())).get("/health").json()["service"]
        == "message"
    )
