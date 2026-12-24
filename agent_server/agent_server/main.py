"""조립 지점. 업무도우미 서버도 공개키만 읽는다 — 개인키는 없다.

실행: uv run uvicorn --factory agent_server.main:build_app --port 8003
"""

import os
from pathlib import Path

from fastapi import FastAPI

from agent_server.api import create_app


def build_app() -> FastAPI:
    public_key = Path(os.environ.get("HTK_PUBLIC_KEY", ".keys/public.pem")).read_bytes()
    return create_app(public_key)
