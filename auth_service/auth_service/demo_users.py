"""가상회사 연습용 계정. 실제 서비스 계정이 아니며, 비밀번호는 모두 같은 연습용 값이다."""

from shared.claims import Role

from auth_service.passwords import hash_password
from auth_service.users import DuplicateUserError, User, UserRepository

DEMO_PASSWORD = "harness-demo-1234"

DEMO_USERS: list[tuple[str, str, Role, str]] = [
    ("kim", "김민준", "employee", "영업팀"),
    ("lee", "이서연", "team_lead", "영업팀"),
    ("park", "박지호", "finance", "재무팀"),
    ("choi", "최유나", "admin", "경영지원팀"),
]


def seed_demo_users(users: UserRepository) -> int:
    """연습용 계정을 넣고, 새로 넣은 개수를 돌려준다. 이미 있으면 건너뛴다."""
    added = 0
    for username, display_name, role, dept in DEMO_USERS:
        user = User(username, display_name, role, dept, hash_password(DEMO_PASSWORD))
        try:
            users.add(user)
            added += 1
        except DuplicateUserError:
            continue
    return added
