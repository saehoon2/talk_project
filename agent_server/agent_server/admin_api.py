"""관리 창구: 감사 로그 보기(관리자), 결재 문서 내려받기(본인·같은 부서 팀장·재무·관리자).

에이전트(AI)를 거치지 않는 보통 HTTP 창구다. 역할 검사는 토큰의 role로 여기서 한다.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from shared.admin_api import AuditRow
from shared.claims import TokenClaims

from agent_server.core.audit import AuditReader
from agent_server.security import InvalidTokenError, verify_access_token
from agent_server.slices.documents.service import (
    DocumentAccessError,
    DocumentService,
)

bearer = HTTPBearer(auto_error=False)


def create_admin_router(
    public_key_pem: bytes, audit: AuditReader, documents: DocumentService
) -> APIRouter:
    router = APIRouter()

    def current_claims(
        cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> TokenClaims:
        if cred is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "토큰이 필요합니다")
        try:
            return verify_access_token(cred.credentials, public_key_pem)
        except InvalidTokenError as exc:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "토큰이 올바르지 않습니다") from exc

    Claims = Annotated[TokenClaims, Depends(current_claims)]

    @router.get("/admin/audit")
    def audit_log(
        claims: Claims,
        user_id: str = "",
        decision: str = "",
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> list[AuditRow]:
        if claims.role != "admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "감사 로그는 관리자만 볼 수 있습니다")
        records = audit.recent(limit, user_id, decision)
        return [AuditRow(**{k: getattr(r, k) for k in AuditRow.model_fields}) for r in records]

    @router.get("/documents/{doc_no}.pdf")
    def document_pdf(doc_no: str, claims: Claims) -> Response:
        try:
            document = documents.get(doc_no, claims.sub, claims.role, claims.dept)
        except DocumentAccessError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "이 문서를 볼 수 없습니다") from exc
        if document is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "문서가 없습니다")
        disposition = f'inline; filename="{doc_no}.pdf"'
        return Response(
            document.pdf, media_type="application/pdf", headers={"Content-Disposition": disposition}
        )

    return router
