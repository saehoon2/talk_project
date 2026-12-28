"""영수증: 읽은 결과의 형식, 읽는 창구(약속), 그리고 하네스 검증(합계·입력 대조·형식)."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from agent_server.core.harness.registry import ToolError


class ReceiptItem(BaseModel):
    name: str
    amount: int = Field(ge=0)


class ReceiptData(BaseModel):
    """이미지 모델이 영수증에서 읽어 낸 값. 이 모양이 아니면 받아들이지 않는다."""

    date: date
    merchant: str = Field(min_length=1)
    items: list[ReceiptItem]
    total: int = Field(gt=0)


class ReceiptError(ToolError):
    """영수증을 읽지 못함 (없는 번호, 읽기 실패, 형식 오류)."""


class ReceiptReader(Protocol):
    def read(self, receipt_id: str, user_id: str = "") -> ReceiptData: ...


Check = Literal["pass", "fail", "skip"]


@dataclass(frozen=True)
class Verification:
    sum_check: Check  # 항목 금액의 합 = 합계
    user_match: Check  # 사용자가 말한 금액 = 합계 (말하지 않았으면 skip)
    format: Check  # 날짜가 미래가 아님
    action: Literal["continue", "ask_user"]  # 하나라도 fail이면 사람에게 묻는다


def verify(data: ReceiptData, user_amount: int | None, today: date) -> Verification:
    """숫자 검사는 LLM이 아니라 코드가 한다. 하나라도 틀리면 자동으로 진행하지 않는다."""
    sum_check: Check = "pass" if sum(i.amount for i in data.items) == data.total else "fail"
    user_match: Check = "skip"
    if user_amount is not None:
        user_match = "pass" if user_amount == data.total else "fail"
    fmt: Check = "pass" if data.date <= today else "fail"
    ok = "fail" not in (sum_check, user_match, fmt)
    return Verification(sum_check, user_match, fmt, "continue" if ok else "ask_user")


SAMPLES: dict[str, ReceiptData] = {
    "r-1124": ReceiptData(
        date=date(2026, 11, 24),
        merchant="한식당 가온",
        items=[ReceiptItem(name="정식", amount=45_000) for _ in range(4)],
        total=180_000,
    ),
    "r-taxi": ReceiptData(
        date=date(2026, 11, 25),
        merchant="가상택시",
        items=[
            ReceiptItem(name="운임", amount=22_000),
            ReceiptItem(name="심야 할증", amount=5_200),
        ],
        total=27_200,
    ),
    "r-hotel": ReceiptData(
        date=date(2026, 11, 20),
        merchant="부산 해운대 호텔",
        items=[ReceiptItem(name="1박", amount=210_000)],
        total=210_000,
    ),
}


class SampleReceiptReader:
    """연습용 판독기: 미리 읽어 둔 결과(SAMPLES)를 돌려준다. 진짜는 OpenAIReceiptReader.

    날짜는 언제 켜도 '어제' 쓴 영수증이 되게 바꾼다 (청구 기한 30일을 넘기지 않게).
    """

    def __init__(self, today: date | None = None) -> None:
        self._today = today

    def read(self, receipt_id: str, user_id: str = "") -> ReceiptData:
        if receipt_id not in SAMPLES:
            raise ReceiptError(f"영수증을 찾을 수 없습니다: {receipt_id}")
        yesterday = (self._today or date.today()) - timedelta(days=1)
        return SAMPLES[receipt_id].model_copy(update={"date": yesterday})
