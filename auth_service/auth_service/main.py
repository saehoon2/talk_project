"""조립 지점: 설정(환경 변수)을 읽어 저장소·서비스·앱을 만들어 끼운다.

실행: uv run uvicorn --factory auth_service.main:build_app --port 8001
"""

import os
from pathlib import Path

from fastapi import FastAPI

from auth_service.api import create_app
from auth_service.demo_users import seed_demo_users
from auth_service.pg_refresh import PostgresRefreshStore
from auth_service.pg_users import PostgresUserRepository
from auth_service.refresh import MemoryRefreshStore, RefreshStore
from auth_service.service import AuthService
from auth_service.users import MemoryUserRepository, UserRepository


def build_app() -> FastAPI:
    private_key = Path(os.environ.get("HTK_PRIVATE_KEY", ".keys/private.pem")).read_bytes()
    public_key = Path(os.environ.get("HTK_PUBLIC_KEY", ".keys/public.pem")).read_bytes()

    dsn = os.environ.get("HTK_AUTH_DSN")  # 있으면 PostgreSQL, 없으면 메모리
    users: UserRepository
    refresh: RefreshStore
    if dsn:
        users = PostgresUserRepository(dsn)
        refresh = PostgresRefreshStore(dsn)
    else:
        users = MemoryUserRepository()
        seed_demo_users(users)
        refresh = MemoryRefreshStore()

    service_key = os.environ.get("HTK_NOTIFY_KEY", "")  # 비어 있으면 /staff는 닫힌다
    return create_app(AuthService(users, private_key, refresh), public_key, service_key)
