"""업무도우미 API에서 앱·웹과 업무도우미 서버가 주고받는 형식 — 둘 사이의 계약."""

from typing import Any, Literal

from pydantic import BaseModel, Field

Tone = Literal["", "ok", "warn", "bad", "info"]  # 화면에서 색으로 나타낼 느낌


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    receipt_id: str | None = Field(default=None, pattern=r"^r-[a-z0-9]{1,20}$")  # 첨부한 영수증


class CardRow(BaseModel):
    label: str
    value: str
    badge: str = ""
    tone: Tone = ""


class ClaimOut(BaseModel):
    """청구 한 건. 내 청구와 결재함이 함께 쓴다."""

    claim_no: str
    user_id: str
    user_name: str
    title: str  # 거래처 식대, 부산 숙박 …
    amount: int
    exception: bool
    reason: str
    status: str
    status_name: str
    version: int
    merchant: str = ""
    receipt_date: str = ""
    limit_text: str = ""
    advice: str = ""  # 승인 · 확인 필요 · 반려
    advice_reasons: list[str] = Field(default_factory=list)
    cites: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)  # 결재 순서
    step: int = 0  # 지금 몇 번째 단계인지 (0부터)
    has_receipt: bool = False  # 영수증 원본을 볼 수 있나
    doc_no: str = ""  # 결재가 끝났으면 결재 문서 번호
    fix_request: str = ""  # 보완 요청을 받았다면 그 내용


class Card(BaseModel):
    """말풍선 대신 표로 보여 줄 내용. 값은 LLM의 글이 아니라 도구 결과에서 온다."""

    title: str
    note: str = ""
    tone: Tone = ""
    rows: list[CardRow] = Field(default_factory=list)
    cites: list[str] = Field(default_factory=list)
    claims: list[ClaimOut] = Field(default_factory=list)


class PendingOut(BaseModel):
    """확인을 기다리는 행동. 앱은 action_id만 들고 있다가 버튼을 누르면 보낸다."""

    action_id: str
    tool: str
    args: dict[str, Any]
    decision: str  # need_confirm(본인 확인) 또는 need_human(담당자 결정)
    rows: list[CardRow] = Field(default_factory=list)  # 누르기 전에 사람이 읽을 내용
    confirm_label: str = "확인하고 실행"
    cancel_label: str = "취소"


class ChatReply(BaseModel):
    reply: str
    pending: PendingOut | None = None
    request_id: str  # 감사 로그·추적에서 이 요청을 찾는 번호
    cards: list[Card] = Field(default_factory=list)
    cites: list[str] = Field(default_factory=list)  # 답의 근거 조항


class ActionResult(BaseModel):
    decision: str  # executed · drafted · denied · failed …
    reason: str = ""
    output: dict[str, Any] = Field(default_factory=dict)
    message: str = ""  # 화면에 그대로 보여 줄 문장


class ReceiptOut(BaseModel):
    receipt_id: str


class DecideRequest(BaseModel):
    version: int = Field(ge=1)
    comment: str = Field(default="", max_length=300)


class CategoryOut(BaseModel):
    """경비 항목. 화면은 이름을 따로 갖지 않고 서버에서 받아 쓴다."""

    key: str
    name: str


class PolicyOut(BaseModel):
    title: str
    number: str
    effective: str
    owner: str
    articles: int
