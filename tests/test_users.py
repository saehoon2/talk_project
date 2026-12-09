import pytest
from auth_service.demo_users import DEMO_USERS, seed_demo_users
from auth_service.users import DuplicateUserError, MemoryUserRepository, User


def make_user(username: str = "kim") -> User:
    return User(username, "김민준", "employee", "영업팀", "hash")


def test_넣은_사용자를_아이디로_찾는다() -> None:
    repo = MemoryUserRepository()
    repo.add(make_user())
    found = repo.get("kim")
    assert found is not None
    assert found.display_name == "김민준"


def test_없는_아이디는_None() -> None:
    assert MemoryUserRepository().get("nobody") is None


def test_같은_아이디는_두_번_넣을_수_없다() -> None:
    repo = MemoryUserRepository()
    repo.add(make_user())
    with pytest.raises(DuplicateUserError):
        repo.add(make_user())


def test_연습용_계정은_여러_번_넣어도_한_번만_들어간다() -> None:
    repo = MemoryUserRepository()
    assert seed_demo_users(repo) == len(DEMO_USERS)
    assert seed_demo_users(repo) == 0
