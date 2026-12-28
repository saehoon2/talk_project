import pytest
from auth_service.attempts import MAX_FAILURES, WINDOW_SECONDS, LoginAttempts
from auth_service.demo_users import DEMO_PASSWORD
from auth_service.passwords import hash_password
from auth_service.service import (
    AuthService,
    LoginFailedError,
    TooManyAttemptsError,
    UnknownUserError,
)
from auth_service.users import MemoryUserRepository, User


def test_로그인은_HTTP_없이도_시험할_수_있다(service: AuthService) -> None:
    token = service.login("park", DEMO_PASSWORD)
    assert token.access_token.count(".") == 2  # 헤더.내용.서명


def test_비활성_계정은_비밀번호가_맞아도_실패(private_key: bytes) -> None:
    repo = MemoryUserRepository()
    repo.add(User("gone", "퇴사자", "employee", "영업팀", hash_password(DEMO_PASSWORD), False))
    with pytest.raises(LoginFailedError):
        AuthService(repo, private_key).login("gone", DEMO_PASSWORD)


def test_없는_사용자의_정보는_볼_수_없다(service: AuthService) -> None:
    with pytest.raises(UnknownUserError):
        service.profile("ghost")


def test_여러_번_틀리면_맞는_비밀번호도_잠시_막고_시간이_지나면_푼다(
    users: MemoryUserRepository, private_key: bytes
) -> None:
    now = [0.0]
    service = AuthService(users, private_key, attempts=LoginAttempts(clock=lambda: now[0]))
    for name in ("kim", "nobody"):  # 없는 아이디도 똑같이 군다
        for _ in range(MAX_FAILURES):
            with pytest.raises(LoginFailedError):
                service.login(name, "wrong-password")
        with pytest.raises(TooManyAttemptsError):
            service.login(name, DEMO_PASSWORD)
    assert service.login("lee", DEMO_PASSWORD)  # 다른 사람은 그대로 된다
    now[0] = WINDOW_SECONDS + 1.0
    assert service.login("kim", DEMO_PASSWORD)
