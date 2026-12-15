"""실제 PostgreSQL이 있을 때만 실행한다: HTK_TEST_DSN이 없으면 건너뛴다."""

import os

import psycopg
import pytest
from auth_service.demo_users import DEMO_PASSWORD, seed_demo_users
from auth_service.pg_users import PostgresUserRepository
from auth_service.service import AuthService
from auth_service.users import DuplicateUserError, User

DSN = os.environ.get("HTK_TEST_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="HTK_TEST_DSN이 없어 DB 테스트를 건너뜀")


@pytest.fixture
def repo() -> PostgresUserRepository:
    assert DSN is not None
    with psycopg.connect(DSN) as conn:
        conn.execute("DELETE FROM users")  # 테스트마다 빈 표에서 시작
    return PostgresUserRepository(DSN)


def test_DB에_넣고_다시_읽는다(repo: PostgresUserRepository) -> None:
    repo.add(User("kim", "김민준", "employee", "영업팀", "hash"))
    assert repo.get("kim") == User("kim", "김민준", "employee", "영업팀", "hash", True)
    assert repo.get("ghost") is None


def test_DB도_같은_아이디를_막는다(repo: PostgresUserRepository) -> None:
    repo.add(User("kim", "김민준", "employee", "영업팀", "hash"))
    with pytest.raises(DuplicateUserError):
        repo.add(User("kim", "다른사람", "employee", "영업팀", "hash"))


def test_저장소만_바꿔도_로그인이_그대로_동작한다(
    repo: PostgresUserRepository, private_key: bytes
) -> None:
    seed_demo_users(repo)
    token = AuthService(repo, private_key).login("lee", DEMO_PASSWORD)
    assert token.expires_in == 900
