"""여러 테스트가 함께 쓰는 준비물(fixture)."""

import os
from collections.abc import Callable, Iterator

import pytest
from auth_service.api import create_app
from auth_service.demo_users import seed_demo_users
from auth_service.keys import generate_key_pair
from auth_service.service import AuthService
from auth_service.tokens import issue_access_token
from auth_service.users import MemoryUserRepository
from fastapi.testclient import TestClient
from message_server.api import create_app as create_message_app
from message_server.store import MemoryChatStore

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # 화면 테스트는 창을 띄우지 않는다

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


@pytest.fixture
def token_for(private_key: bytes) -> Callable[[str], str]:
    """token_for("kim")처럼 부르면 그 사람의 액세스 토큰을 바로 만들어 준다(로그인 생략)."""
    roles = {"kim": "employee", "lee": "team_lead", "park": "finance", "choi": "admin"}

    def make(username: str) -> str:
        return issue_access_token(username, roles[username], "영업팀", private_key)  # type: ignore[arg-type]

    return make


@pytest.fixture
def message_http(public_key: bytes) -> Iterator[TestClient]:
    """메모리 저장소를 쓰는 메시지 서버. 테스트마다 빈 대화에서 시작한다."""
    # with로 열어야 실제 서버처럼 모든 연결이 이벤트 루프 하나를 함께 쓴다
    with TestClient(create_message_app(public_key, MemoryChatStore())) as http:
        yield http
