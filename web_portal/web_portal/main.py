"""조립 지점: 다른 서버의 주소와 공개키를 읽어 웹 포털을 만든다.

실행: uv run uvicorn --factory web_portal.main:build_app --port 8004
"""

import os
from pathlib import Path

import httpx
from fastapi import FastAPI

from web_portal.app import create_app
from web_portal.backend import Backend


def build_app() -> FastAPI:
    public_key = Path(os.environ.get("HTK_PUBLIC_KEY", ".keys/public.pem")).read_bytes()
    auth_url = os.environ.get("HTK_AUTH_URL", "http://127.0.0.1:8001")
    agent_url = os.environ.get("HTK_AGENT_URL", "http://127.0.0.1:8003")
    backend = Backend(
        httpx.Client(base_url=auth_url, timeout=httpx.Timeout(10.0, connect=3.0)),
        httpx.Client(base_url=agent_url, timeout=httpx.Timeout(30.0, connect=3.0)),
    )
    secure = os.environ.get("HTK_SECURE_COOKIE", "") == "1"  # 배포(HTTPS)에서는 1
    return create_app(backend, public_key, secure_cookie=secure)
