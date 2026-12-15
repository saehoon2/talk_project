import pytest
from auth_service.demo_users import DEMO_PASSWORD
from auth_service.passwords import hash_password
from auth_service.service import AuthService, LoginFailedError, UnknownUserError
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
