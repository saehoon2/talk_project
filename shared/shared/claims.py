"""토큰에 담기는 정보의 형식.

발급하는 쪽(인증 서버)과 검증하는 쪽(메시지 서버 등)이 같은 형식을 쓰도록 여기 한 곳에만 둔다.
"""

from typing import Literal

from pydantic import BaseModel

Role = Literal["employee", "team_lead", "finance", "admin", "demo"]
# 결재함을 쓰는 역할. 관리자는 재무 심사자 본인의 청구만 결재한다 (위임전결규정 제4조 3항)
APPROVER_ROLES: frozenset[Role] = frozenset({"team_lead", "finance", "admin"})

ISSUER = "harnesstalk-auth"


class TokenClaims(BaseModel):
    sub: str  # 사용자 아이디
    role: Role  # 역할: 직원·팀장·재무·관리자·체험
    dept: str  # 부서
    iat: int  # 발급 시각 (유닉스 초)
    exp: int  # 만료 시각 (유닉스 초)
    iss: str = ISSUER  # 발급자
