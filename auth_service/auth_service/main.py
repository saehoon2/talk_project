"""조립 지점: 앱을 만들어 uvicorn에 넘긴다.

실행: uv run uvicorn --factory auth_service.main:build_app --port 8001
"""

from fastapi import FastAPI

from auth_service.api import create_app


def build_app() -> FastAPI:
    return create_app()
