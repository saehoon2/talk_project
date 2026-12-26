"""웹 포털 시험. 진짜 인증 서버 앱을 네트워크 없이 붙이고, 브라우저처럼 폼을 보낸다."""

import httpx
import pytest
from fastapi.testclient import TestClient
from web_portal.app import create_app
from web_portal.backend import Backend


@pytest.fixture
def portal(auth_http: TestClient, public_key: bytes) -> TestClient:
    agent = httpx.Client(base_url="http://agent.invalid")  # 이 STEP에서는 쓰지 않는다
    return TestClient(create_app(Backend(auth_http, agent), public_key))


def login(portal: TestClient, username: str) -> None:
    form = {"username": username, "password": "harness-demo-1234"}
    resp = portal.post("/login", data=form, follow_redirects=False)
    assert (resp.status_code, resp.headers["location"]) == (303, "/chat")


def test_로그인하면_HttpOnly_쿠키를_주고_채팅_화면으로(portal: TestClient) -> None:
    assert portal.get("/chat", follow_redirects=False).headers["location"] == "/login"
    resp = portal.post(
        "/login", data={"username": "kim", "password": "harness-demo-1234"}, follow_redirects=False
    )
    cookie = resp.headers["set-cookie"]
    assert "htk_token=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    page = portal.get("/chat")
    assert "kim님, 로그인했어요" in page.text
    assert "kim · 직원 · 영업팀" in page.text


def test_틀린_비밀번호는_이유를_보여_준다(portal: TestClient) -> None:
    resp = portal.post("/login", data={"username": "kim", "password": "wrong-password"})
    assert resp.status_code == 401
    assert "아이디 또는 비밀번호가 올바르지 않습니다" in resp.text
