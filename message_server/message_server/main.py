"""조립 지점. 메시지 서버는 공개키만 읽는다 — 개인키는 없다.

실행: uv run uvicorn --factory message_server.main:build_app --port 8002
"""

import os
from pathlib import Path

from fastapi import FastAPI

from message_server.api import create_app
from message_server.store import MemoryChatStore


def build_app() -> FastAPI:
    public_key = Path(os.environ.get("HTK_PUBLIC_KEY", ".keys/public.pem")).read_bytes()
    return create_app(public_key, MemoryChatStore())  # 2권 STEP 24에서 PostgreSQL로 바꾼다
