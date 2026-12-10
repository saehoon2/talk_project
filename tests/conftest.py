"""여러 테스트가 함께 쓰는 준비물(fixture)."""

import pytest
from auth_service.api import create_app
from auth_service.keys import generate_key_pair
from fastapi.testclient import TestClient

KEYS = generate_key_pair()  # 키 만들기는 느리므로 테스트 전체에서 한 번만


@pytest.fixture
def private_key() -> bytes:
    return KEYS[0]


@pytest.fixture
def public_key() -> bytes:
    return KEYS[1]


@pytest.fixture
def auth_http() -> TestClient:
    """네트워크 없이 인증 서버 앱에 직접 요청을 보내는 테스트용 클라이언트."""
    return TestClient(create_app())
