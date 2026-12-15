"""PostgreSQL auth 스키마에 연습용 계정 4개를 넣는다. 여러 번 실행해도 중복으로 들어가지 않는다.

실행: HTK_AUTH_DSN=... uv run python scripts/seed_users.py
"""

import os

from auth_service.demo_users import seed_demo_users
from auth_service.pg_users import PostgresUserRepository


def main() -> None:
    repo = PostgresUserRepository(os.environ["HTK_AUTH_DSN"])
    added = seed_demo_users(repo)
    print(f"새로 넣은 계정: {added}개")


if __name__ == "__main__":
    main()
