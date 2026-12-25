"""경비 한도 계산. 규정(출장·경비규정)의 숫자를 코드로 옮긴 것 — 한도 판단은 LLM이 하지 않는다."""

from dataclasses import dataclass
from typing import Literal

Category = Literal["meal", "taxi", "lodging"]  # 접대 식대 · 택시 · 숙박
CATEGORY_NAMES: dict[Category, str] = {
    "meal": "접대비(식대)",
    "taxi": "교통비(택시)",
    "lodging": "숙박비",
}
METRO = ("서울", "부산", "대구", "인천", "광주", "대전", "울산")  # 서울·광역시


@dataclass(frozen=True)
class LimitCheck:
    limit: int  # 이 청구에 적용되는 한도 (원)
    within: bool
    over_by: int  # 넘은 금액 (안 넘었으면 0)
    basis: str  # 한도 계산 설명 (예: 1인 50,000원 × 4명)
    cite: str  # 근거 조항
    exception_cite: str = ""  # 예외를 요청할 수 있는 조항 (있으면)


def check_limit(
    category: Category,
    amount: int,
    people: int = 1,
    nights: int = 1,
    city: str = "",
    late_night: bool = False,
) -> LimitCheck:
    if category == "meal":
        limit, basis = 50_000 * people, f"1인 50,000원 × {people}명"
        cite, exception = "경비규정 제12조 1항", ""
    elif category == "taxi":
        per = 40_000 if late_night else 30_000
        limit, basis = per, f"1회 {per:,}원" + (" (23시 이후)" if late_night else "")
        cite, exception = "경비규정 제18조 2항" if late_night else "경비규정 제18조 1항", ""
    else:
        per = 150_000 if city in METRO else 120_000
        limit, basis = per * nights, f"1박 {per:,}원 × {nights}박"
        cite, exception = "출장규정 제7조 2항", "출장규정 제7조 4항"
    over = max(0, amount - limit)
    return LimitCheck(limit, over == 0, over, basis, cite, exception)
