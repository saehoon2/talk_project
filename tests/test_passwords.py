from auth_service.passwords import hash_password, verify_password


def test_해시에는_원래_비밀번호가_보이지_않는다() -> None:
    hashed = hash_password("harness-demo-1234")
    assert "harness-demo-1234" not in hashed
    assert hashed.startswith("$argon2id$")


def test_같은_비밀번호도_해시할_때마다_다르다() -> None:
    assert hash_password("harness-demo-1234") != hash_password("harness-demo-1234")


def test_맞는_비밀번호만_통과한다() -> None:
    hashed = hash_password("harness-demo-1234")
    assert verify_password(hashed, "harness-demo-1234") is True
    assert verify_password(hashed, "harness-demo-1235") is False


def test_망가진_해시는_예외_대신_False() -> None:
    assert verify_password("not-a-hash", "harness-demo-1234") is False
