from collections.abc import Callable

from agent_server.api import create_app
from fastapi.testclient import TestClient


def test_업무도우미_서버_health(public_key: bytes) -> None:
    resp = TestClient(create_app(public_key)).get("/health")
    assert resp.json() == {"status": "ok", "service": "agent"}


def test_업무도우미_서버도_인증_서버의_토큰을_알아본다(
    public_key: bytes, token_for: Callable[[str], str]
) -> None:
    http = TestClient(create_app(public_key))
    headers = {"Authorization": f"Bearer {token_for('park')}"}
    assert http.get("/whoami", headers=headers).json()["username"] == "park"
    assert http.get("/whoami").status_code == 401
