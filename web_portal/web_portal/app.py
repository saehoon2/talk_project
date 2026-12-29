"""웹 포털: 브라우저용 체험 화면과 관리자 화면.

HTML은 서버가 템플릿(Jinja2)으로 만들고, 브라우저의 HTMX가 폼을 보낸 뒤 받은 조각만 화면에 끼운다.
토큰은 HttpOnly 쿠키에 둔다 — 브라우저의 자바스크립트가 읽을 수 없다.
"""

import contextlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote, urlencode

from fastapi import FastAPI, File, Form, Query, Request, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from shared.admin_api import DocumentQuery
from shared.auth_api import TokenResponse
from shared.claims import APPROVER_ROLES, TokenClaims

from web_portal.backend import Backend, BackendError
from web_portal.renewal import Renewer
from web_portal.security import InvalidTokenError, verify_access_token

TEMPLATES = Jinja2Templates(directory=Path(__file__).parent / "templates")
STATIC = Path(__file__).parent / "static"  # HTMX를 함께 둔다: 인터넷이 막힌 사내망에서도 켜진다
COOKIE = "htk_token"
REFRESH_COOKIE = "htk_refresh"
NO_RENEWAL = {"/health", "/login", "/logout"}  # 로그인이 필요 없는 주소
ROLE_NAMES = {"employee": "직원", "team_lead": "팀장", "finance": "재무", "admin": "관리자"}
ADMIN_ONLY = {"admin"}
DOCUMENT_ROLES = {"finance", "admin"}
MAX_RECEIPT = 5 * 1024 * 1024


@dataclass(frozen=True)
class Viewer:
    """지금 화면을 보는 사람: 쿠키의 토큰과, 그 토큰에서 꺼낸 정보."""

    token: str
    claims: TokenClaims


def create_app(backend: Backend, public_key_pem: bytes, secure_cookie: bool = False) -> FastAPI:
    app = FastAPI(title="하네스톡 웹")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    renewer = Renewer(backend.refresh)

    def viewer(request: Request) -> Viewer | None:
        token = getattr(request.state, "token", "") or request.cookies.get(COOKIE, "")
        try:
            return Viewer(token, verify_access_token(token, public_key_pem))
        except InvalidTokenError:  # 쿠키가 없거나, 위조됐거나, 15분이 지나 만료됨
            return None

    def keep_tokens(response: Response, tokens: TokenResponse) -> None:
        """토큰 둘을 쿠키에 담는다. 리프레시 쿠키는 브라우저를 닫으면 사라진다."""
        lives = [
            (COOKIE, tokens.access_token, tokens.expires_in),
            (REFRESH_COOKIE, tokens.refresh_token, None),
        ]
        for name, value, max_age in lives:
            response.set_cookie(
                name,
                value,
                max_age=max_age,
                httponly=True,  # 자바스크립트가 읽지 못하게 (토큰을 훔쳐 가는 스크립트 방지)
                samesite="lax",  # 다른 사이트에서 보낸 POST에는 쿠키를 붙이지 않음
                secure=secure_cookie,  # 배포(HTTPS)에서는 True: 암호화된 연결에서만 보냄
            )

    @app.middleware("http")
    async def stay_signed_in(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """토큰이 끝났으면 요청을 처리하기 전에 새로 받는다. 쓰던 사람은 끊긴 줄 모른다."""
        tokens = None
        refresh_token = request.cookies.get(REFRESH_COOKIE, "")
        if refresh_token and request.url.path not in NO_RENEWAL and viewer(request) is None:
            tokens = await run_in_threadpool(renewer.renew, refresh_token)
            if tokens is not None:
                request.state.token = tokens.access_token
        response = await call_next(request)
        if tokens is not None:
            keep_tokens(response, tokens)
        return response

    def page(request: Request, name: str, who: Viewer | None, **values: object) -> HTMLResponse:
        context = {"me": who.claims if who else None, "role_names": ROLE_NAMES, **values}
        context["approver"] = who is not None and who.claims.role in APPROVER_ROLES
        if who is not None and not name.startswith("_"):  # 조각이 아닌 전체 화면에만 이름이 있다
            context["display_name"] = display_name(who)
        return TEMPLATES.TemplateResponse(request, name, context)

    def forbidden(request: Request, who: Viewer) -> HTMLResponse:
        blocked = page(request, "forbidden.html", who)
        blocked.status_code = status.HTTP_403_FORBIDDEN
        return blocked

    def display_name(who: Viewer) -> str:
        try:
            return backend.me(who.token).display_name
        except BackendError:  # 이름을 못 받아도 화면은 보여 준다
            return who.claims.sub

    def to_login(message: str = "") -> RedirectResponse:
        url = f"/login?message={message}" if message else "/login"
        return RedirectResponse(url, status_code=303)

    @app.exception_handler(BackendError)
    def backend_down(request: Request, exc: BackendError) -> Response:
        """다른 서버가 꺼졌거나 거절했을 때. 500 대신 이유를 보여 준다."""
        if exc.status == 401:  # 화면을 여는 사이 로그인이 끝남
            return to_login("로그인이 만료됐어요")
        shown = page(request, "error.html", viewer(request), message=str(exc))
        shown.status_code = exc.status or 503
        return shown

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "web"}

    @app.get("/")
    def home(request: Request) -> RedirectResponse:
        return RedirectResponse("/chat" if viewer(request) else "/login", status_code=303)

    @app.get("/login")
    def login_page(request: Request, message: str = "") -> HTMLResponse:
        return page(request, "login.html", None, message=message)

    @app.post("/login", response_model=None)
    def login(
        request: Request,
        username: Annotated[str, Form()],
        password: Annotated[str, Form()],
    ) -> Response:
        try:
            tokens = backend.login(username, password)
        except BackendError as exc:
            reply = page(request, "login.html", None, message=str(exc), username=username)
            reply.status_code = 401
            return reply
        redirect = RedirectResponse("/chat", status_code=303)
        keep_tokens(redirect, tokens)
        return redirect

    @app.post("/logout")
    def logout(request: Request) -> RedirectResponse:
        if refresh_token := request.cookies.get(REFRESH_COOKIE):
            with contextlib.suppress(BackendError):  # 인증 서버가 꺼져 있어도 쿠키는 지운다
                backend.logout(refresh_token)
        redirect = to_login("로그아웃했어요")
        redirect.delete_cookie(COOKIE)
        redirect.delete_cookie(REFRESH_COOKIE)
        return redirect

    @app.get("/chat", response_model=None)
    def chat_page(request: Request) -> Response:
        who = viewer(request)
        if who is None:
            return to_login()
        return page(request, "chat.html", who)

    @app.post("/chat/send", response_model=None)
    def send(
        request: Request,
        text: Annotated[str, Form()] = "",
        receipt: Annotated[UploadFile | None, File()] = None,
    ) -> Response:
        who = viewer(request)
        if who is None:
            return page(request, "_expired.html", None)
        attached = receipt.filename if receipt is not None else ""
        text = text.strip() or ("이 영수증을 확인해 줘" if attached else "")
        if not text:
            return Response(status_code=204)
        try:
            receipt_id = None
            if receipt is not None and attached:
                content = receipt.file.read(MAX_RECEIPT + 1)
                receipt_id = backend.upload(who.token, content)
            reply = backend.chat(who.token, text, receipt_id)
        except BackendError as exc:
            return page(request, "_turn.html", who, text=text, attached=attached, error=str(exc))
        return page(request, "_turn.html", who, text=text, attached=attached, reply=reply)

    @app.post("/chat/actions/{action_id}/{kind}", response_model=None)
    def act(request: Request, action_id: str, kind: str) -> Response:
        who = viewer(request)
        if who is None:
            return page(request, "_expired.html", None)
        try:
            if kind == "confirm":
                result = backend.confirm(who.token, action_id)
                return page(request, "_result.html", who, result=result)
            backend.reject(who.token, action_id)
        except BackendError as exc:
            return page(request, "_result.html", who, error=str(exc))
        return page(request, "_result.html", who, rejected=True)

    @app.get("/claims", response_model=None)
    def my_claims(request: Request, message: str = "") -> Response:
        who = viewer(request)
        if who is None:
            return to_login()
        claims = list(reversed(backend.claims(who.token, "mine")))
        return page(request, "claims.html", who, claims=claims, message=message)

    @app.get("/inbox", response_model=None)
    def inbox(request: Request, no: str = "", message: str = "") -> Response:
        who = viewer(request)
        if who is None:
            return to_login()
        if who.claims.role not in APPROVER_ROLES:
            return forbidden(request, who)
        claims = backend.claims(who.token, "inbox")
        chosen = next((c for c in claims if c.claim_no == no), claims[0] if claims else None)
        return page(request, "inbox.html", who, claims=claims, chosen=chosen, message=message)

    @app.post("/claims/{claim_no}/{action}", response_model=None)
    def decide(
        request: Request,
        claim_no: str,
        action: Literal["approve", "reject", "fix", "answer"],
        version: Annotated[int, Form()],
        comment: Annotated[str, Form()] = "",
    ) -> Response:
        who = viewer(request)
        if who is None:
            return to_login()
        try:
            message = backend.decide(who.token, claim_no, action, version, comment).message
        except BackendError as exc:
            message = str(exc)
        back = "/claims" if action == "answer" else "/inbox"
        return RedirectResponse(f"{back}?{urlencode({'message': message})}", status_code=303)

    @app.get("/claims/{claim_no}/receipt", response_model=None)
    def receipt(request: Request, claim_no: str) -> Response:
        return passthrough(request, f"/agent/claims/{quote(claim_no)}/receipt", None)

    @app.get("/policies", response_model=None)
    def policy_list(request: Request) -> Response:
        who = viewer(request)
        if who is None:
            return to_login()
        return page(request, "policies.html", who, policies=backend.policies(who.token))

    @app.get("/policies/{title}.pdf", response_model=None)
    def policy_pdf(request: Request, title: str) -> Response:
        return passthrough(request, f"/agent/policies/{quote(title)}.pdf", None)

    @app.get("/admin/audit", response_model=None)
    def audit_page(request: Request, user_id: str = "", decision: str = "") -> Response:
        who = viewer(request)
        if who is None:
            return to_login()
        if who.claims.role not in ADMIN_ONLY:
            return forbidden(request, who)
        rows = backend.audit(who.token, user_id, decision)
        return page(request, "audit.html", who, rows=rows, user_id=user_id, decision=decision)

    @app.get("/admin/documents", response_model=None)
    def documents_page(request: Request, query: Annotated[DocumentQuery, Query()]) -> Response:
        who = viewer(request)
        if who is None:
            return to_login()
        if who.claims.role not in DOCUMENT_ROLES:
            return forbidden(request, who)
        rows = backend.documents(who.token, query)
        params = request.url.query  # 같은 검색 조건으로 내려받기 링크를 만든다
        kinds = backend.categories(who.token)
        return page(
            request, "documents.html", who, rows=rows, query=query, params=params, kinds=kinds
        )

    @app.get("/admin/documents/export", response_model=None)
    def export(request: Request) -> Response:
        return passthrough(request, "/admin/documents/export", dict(request.query_params))

    @app.get("/documents/{doc_no}.pdf", response_model=None)
    def document_pdf(request: Request, doc_no: str) -> Response:
        return passthrough(request, f"/documents/{doc_no}.pdf", None)

    def passthrough(request: Request, url: str, params: dict[str, str] | None) -> Response:
        """업무도우미 서버가 만든 파일(PDF·CSV)을 그대로 넘긴다. 권한 검사는 그 서버가 한다."""
        who = viewer(request)
        if who is None:
            return to_login()
        try:
            resp = backend.download(who.token, url, params)
        except BackendError as exc:
            return Response(str(exc), status_code=exc.status or 502, media_type="text/plain")
        headers = {"X-Content-Type-Options": "nosniff"}
        if name := resp.headers.get("content-disposition"):
            headers["Content-Disposition"] = name
        return Response(resp.content, media_type=resp.headers["content-type"], headers=headers)

    return app
