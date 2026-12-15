"""조립 지점: 설정(환경 변수)을 읽어 저장소·서비스·앱을 만들어 끼운다.

실행: uv run uvicorn --factory auth_service.main:build_app --port 8001
"""

import os
from pathlib import Path

from fastapi import FastAPI

from auth_service.api import create_app
from auth_service.demo_users import seed_demo_users
from auth_service.service import AuthService
from auth_service.users import MemoryUserRepository


def build_app() -> FastAPI:
    private_key = Path(os.environ.get("HTK_PRIVATE_KEY", ".keys/private.pem")).read_bytes()
    public_key = Path(os.environ.get("HTK_PUBLIC_KEY", ".keys/public.pem")).read_bytes()

    users = MemoryUserRepository()
    seed_demo_users(users)  # 메모리 저장소는 켤 때마다 비어 있으므로 연습용 계정을 넣는다

    return create_app(AuthService(users, private_key), public_key)
