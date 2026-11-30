"""인증 서버의 HTTP 창구. 지금은 '살아 있니?'에 답하는 길 하나만 있다."""

from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="하네스톡 인증 서버")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "auth"}

    return app
