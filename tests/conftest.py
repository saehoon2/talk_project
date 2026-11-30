"""여러 테스트가 함께 쓰는 준비물(fixture)."""

import pytest
from auth_service.api import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def auth_http() -> TestClient:
    """네트워크 없이 인증 서버 앱에 직접 요청을 보내는 테스트용 클라이언트."""
    return TestClient(create_app())
