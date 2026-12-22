import pytest
from auth_service.demo_users import DEMO_PASSWORD
from auth_service.refresh import REFRESH_TTL_SECONDS, MemoryRefreshStore, hash_refresh_token
from auth_service.service import AuthService, RefreshFailedError
from auth_service.users import MemoryUserRepository
from fastapi.testclient import TestClient


def test_리프레시_토큰으로_새_토큰_묶음을_받는다(service: AuthService) -> None:
    first = service.login("kim", DEMO_PASSWORD)
    second = service.refresh(first.refresh_token)
    assert second.access_token.count(".") == 2
    assert second.refresh_token != first.refresh_token  # 새 리프레시 토큰으로 바뀐다(회전)


def test_한_번_쓴_리프레시_토큰은_다시_못_쓴다(service: AuthService) -> None:
    first = service.login("kim", DEMO_PASSWORD)
    service.refresh(first.refresh_token)
    with pytest.raises(RefreshFailedError):
        service.refresh(first.refresh_token)  # 훔친 표를 나중에 쓰려는 상황


def test_만료된_리프레시_토큰은_거절한다(service: AuthService) -> None:
    tokens = service.login("kim", DEMO_PASSWORD)
    later = 2_000_000_000 + REFRESH_TTL_SECONDS  # 아주 먼 미래
    with pytest.raises(RefreshFailedError):
        service.refresh(tokens.refresh_token, now=later)


def test_저장소에는_해시만_남는다(users: MemoryUserRepository, private_key: bytes) -> None:
    store = MemoryRefreshStore()
    tokens = AuthService(users, private_key, store).login("kim", DEMO_PASSWORD)
    assert store.take(tokens.refresh_token) is None  # 원래 글자로는 찾을 수 없다
    assert store.take(hash_refresh_token(tokens.refresh_token)) is not None


def test_로그아웃하면_리프레시_토큰이_사라진다(service: AuthService) -> None:
    tokens = service.login("kim", DEMO_PASSWORD)
    service.logout(tokens.refresh_token)
    with pytest.raises(RefreshFailedError):
        service.refresh(tokens.refresh_token)


def test_HTTP로_갱신과_로그아웃(auth_http: TestClient) -> None:
    login = auth_http.post("/auth/login", json={"username": "lee", "password": DEMO_PASSWORD})
    refresh_token = login.json()["refresh_token"]
    renewed = auth_http.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert renewed.status_code == 200
    again = auth_http.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert again.status_code == 401
    assert again.json() == {"detail": "다시 로그인해 주세요"}
    new_token = renewed.json()["refresh_token"]
    assert auth_http.post("/auth/logout", json={"refresh_token": new_token}).status_code == 204
    assert auth_http.post("/auth/refresh", json={"refresh_token": new_token}).status_code == 401
