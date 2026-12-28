"""도구 실행 요청 하나에 붙는 정보: 누가, 어떤 역할로, AI의 제안인지 사람의 버튼인지."""

from dataclasses import dataclass
from typing import Literal

from shared.claims import Role


@dataclass(frozen=True)
class CallContext:
    request_id: str  # 요청 하나를 끝까지 따라가는 번호 (감사 로그·추적에 공통)
    user_id: str
    role: Role
    actor: Literal["ai", "human"] = "ai"  # AI가 제안했나, 사람이 버튼을 눌렀나
    confirmed: bool = False  # 사용자가 확인 버튼을 눌렀나 (L2)
    dept: str = ""  # 부서 (결재는 같은 부서 팀장만 할 수 있다)
    said: str = ""  # 사용자가 이 대화에서 직접 한 말 (LLM이 지어낸 값을 가려낼 때 쓴다)
