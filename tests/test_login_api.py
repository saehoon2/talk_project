from typing import Any

from auth_service.demo_users import DEMO_PASSWORD
from fastapi.testclient import TestClient

FAIL = "아이디 또는 비밀번호가 올바르지 않습니다"


def login(http: TestClient, username: str, password: str) -> tuple[int, Any]:
    resp = http.post("/auth/login", json={"username": username, "password": password})
    return resp.status_code, resp.json()


def test_맞는_비밀번호면_토큰을_받는다(auth_http: TestClient) -> None:
    status, body = login(auth_http, "lee", DEMO_PASSWORD)
    assert status == 200
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900


def test_틀린_비밀번호와_없는_아이디는_같은_답을_받는다(auth_http: TestClient) -> None:
    wrong_password = login(auth_http, "lee", "wrong-password")
    no_such_user = login(auth_http, "ghost", DEMO_PASSWORD)
    assert wrong_password == no_such_user == (401, {"detail": FAIL})


def test_형식이_틀린_요청은_422(auth_http: TestClient) -> None:
    status, body = login(auth_http, "LEE", "x")
    assert status == 422
    assert {err["loc"][-1] for err in body["detail"]} == {"username", "password"}


def test_토큰으로_내_정보를_본다(auth_http: TestClient) -> None:
    _, body = login(auth_http, "lee", DEMO_PASSWORD)
    resp = auth_http.get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert resp.status_code == 200
    assert resp.json() == {
        "username": "lee",
        "display_name": "이서연",
        "role": "team_lead",
        "dept": "영업팀",
    }


def test_토큰_없이는_내_정보를_볼_수_없다(auth_http: TestClient) -> None:
    resp = auth_http.get("/auth/me")
    assert resp.status_code == 401
    assert resp.json() == {"detail": "토큰이 필요합니다"}


def test_엉터리_토큰은_401(auth_http: TestClient) -> None:
    resp = auth_http.get("/auth/me", headers={"Authorization": "Bearer abc.def.ghi"})
    assert resp.status_code == 401
    assert resp.json() == {"detail": "토큰이 올바르지 않습니다"}
