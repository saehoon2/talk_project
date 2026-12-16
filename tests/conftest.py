"""여러 테스트가 함께 쓰는 준비물(fixture)."""

import os

import pytest
from auth_service.api import create_app
from auth_service.demo_users import seed_demo_users
from auth_service.keys import generate_key_pair
from auth_service.service import AuthService
from auth_service.users import MemoryUserRepository
from fastapi.testclient import TestClient

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # 화 면 테 스 트 는 창 을 띄 우 지 않 는 다

KEYS = generate_key_pair()  # 키 만들기는 느리므로 테스트 전체에서 한 번만


@pytest.fixture
def private_key() -> bytes:
    return KEYS[0]


@pytest.fixture
def public_key() -> bytes:
    return KEYS[1]


@pytest.fixture
def users() -> MemoryUserRepository:
    repo = MemoryUserRepository()
    seed_demo_users(repo)
    return repo


@pytest.fixture
def service(users: MemoryUserRepository, private_key: bytes) -> AuthService:
    return AuthService(users, private_key)


@pytest.fixture
def auth_http(service: AuthService, public_key: bytes) -> TestClient:
    """네트워크 없이 인증 서버 앱에 직접 요청을 보내는 테스트용 클라이언트."""
    return TestClient(create_app(service, public_key))
