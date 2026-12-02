"""비밀번호는 저장하지 않는다. 되돌릴 수 없는 해시(Argon2id)만 저장한다."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_hasher = PasswordHasher()  # 기본값: Argon2id, 해시할 때마다 새 솔트


def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


def verify_password(stored_hash: str, plain: str) -> bool:
    try:
        return _hasher.verify(stored_hash, plain)
    except VerifyMismatchError, InvalidHashError:  # 3.14부터 괄호 없이 여러 개를 쓸 수 있다
        return False
