from auth_service.demo_users import DEMO_PASSWORD
from auth_service.users import MemoryUserRepository, User
from fastapi.testclient import TestClient


def test_로그인한_사람은_사내_사람_목록을_받는다(auth_http: TestClient) -> None:
    token = auth_http.post(
        "/auth/login", json={"username": "kim", "password": DEMO_PASSWORD}
    ).json()["access_token"]
    resp = auth_http.get("/auth/users", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    people = resp.json()
    assert [p["username"] for p in people] == ["choi", "kim", "lee", "park"]
    assert people[2] == {
        "username": "lee",
        "display_name": "이서연",
        "role": "team_lead",
        "dept": "영업팀",
    }
    assert "password_hash" not in people[0]  # 비밀번호 해시는 절대 내보내지 않는다


def test_토큰_없이는_사람_목록을_볼_수_없다(auth_http: TestClient) -> None:
    assert auth_http.get("/auth/users").status_code == 401


def test_비활성_계정은_목록에서_빠진다() -> None:
    repo = MemoryUserRepository()
    repo.add(User("kim", "김민준", "employee", "영업팀", "hash"))
    repo.add(User("old", "퇴사자", "employee", "영업팀", "hash", is_active=False))
    assert [u.username for u in repo.list_active()] == ["kim"]
