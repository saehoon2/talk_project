"""로그인 API에서 앱(클라이언트)과 인증 서버가 주고받는 형식 — 둘 사이의 계약."""

from pydantic import BaseModel, Field

from shared.claims import Role


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=30, pattern=r"^[a-z0-9_]+$")
    password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # 몇 초 뒤 만료되는지
    refresh_token: str  # 액세스 토큰이 만료되면 이것으로 새 토큰을 받는다 (한 번 쓰면 버림)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=200)


class MeResponse(BaseModel):
    username: str
    display_name: str
    role: Role
    dept: str


class UserSummary(BaseModel):
    """사람 목록(대화 상대 고르기)에 보여 줄 정보. 비밀번호 해시 같은 것은 담지 않는다."""

    username: str
    display_name: str
    role: Role
    dept: str
