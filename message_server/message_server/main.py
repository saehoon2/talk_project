"""조립 지점. 메시지 서버는 공개키만 읽는다 — 개인키는 없다.

실행: uv run uvicorn --factory message_server.main:build_app --port 8002
"""

import os
from pathlib import Path

from fastapi import FastAPI

from message_server.api import create_app
from message_server.pg_store import PostgresChatStore
from message_server.store import ChatStore, MemoryChatStore


def build_app() -> FastAPI:
    public_key = Path(os.environ.get("HTK_PUBLIC_KEY", ".keys/public.pem")).read_bytes()

    dsn = os.environ.get("HTK_MESSAGING_DSN")  # 있으면 PostgreSQL, 없으면 메모리
    store: ChatStore = PostgresChatStore(dsn) if dsn else MemoryChatStore()

    notify_key = os.environ.get("HTK_NOTIFY_KEY", "")  # 비어 있으면 /notify는 닫힌다
    return create_app(public_key, store, notify_key)
