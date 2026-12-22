"""실제 PostgreSQL이 있을 때만 실행한다: HTK_TEST_DSN(auth_user)이 없으면 건너뛴다."""

import os

import psycopg
import pytest
from auth_service.demo_users import DEMO_PASSWORD, seed_demo_users
from auth_service.pg_refresh import PostgresRefreshStore
from auth_service.pg_users import PostgresUserRepository
from auth_service.service import AuthService, RefreshFailedError

DSN = os.environ.get("HTK_TEST_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="HTK_TEST_DSN이 없어 DB 테스트를 건너뜀")


@pytest.fixture
def service(private_key: bytes) -> AuthService:
    assert DSN is not None
    with psycopg.connect(DSN) as conn:
        conn.execute("DELETE FROM refresh_tokens")
        conn.execute("DELETE FROM users")
    users = PostgresUserRepository(DSN)
    seed_demo_users(users)
    return AuthService(users, private_key, PostgresRefreshStore(DSN))


def test_DB에서도_회전과_재사용_차단(service: AuthService) -> None:
    first = service.login("kim", DEMO_PASSWORD)
    second = service.refresh(first.refresh_token)
    with pytest.raises(RefreshFailedError):
        service.refresh(first.refresh_token)
    assert service.refresh(second.refresh_token).access_token


def test_DB에는_토큰_글자가_아니라_해시만_있다(service: AuthService) -> None:
    tokens = service.login("lee", DEMO_PASSWORD)
    assert DSN is not None
    with psycopg.connect(DSN) as conn:
        stored = [row[0] for row in conn.execute("SELECT token_hash FROM refresh_tokens")]
    assert tokens.refresh_token not in stored
    assert len(stored) == 1 and len(stored[0]) == 64  # SHA-256 해시 = 16진수 64글자
