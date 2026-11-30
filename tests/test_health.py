from fastapi.testclient import TestClient


def test_health는_200과_상태를_돌려준다(auth_http: TestClient) -> None:
    resp = auth_http.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "service": "auth"}


def test_없는_경로는_404(auth_http: TestClient) -> None:
    assert auth_http.get("/nothing").status_code == 404
