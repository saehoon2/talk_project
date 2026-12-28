"""경비 한도 계산. 금액과 근거 조항은 규정 별표(policies)에서 읽는다.

한도 판단은 LLM이 하지 않는다.
"""

from dataclasses import dataclass
from typing import Literal

from agent_server.policies.loader import limits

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
        rule, count = limits()["meal"], people
        basis = f"1인 {rule.amount:,}원 × {people}명"
    elif category == "taxi":
        rule, count = limits()["taxi_night" if late_night else "taxi"], 1
        basis = f"1회 {rule.amount:,}원" + (" (23시 이후)" if late_night else "")
    else:
        rule, count = limits()["lodging_metro" if city in METRO else "lodging_other"], nights
        basis = f"1박 {rule.amount:,}원 × {nights}박"
    limit = rule.amount * count
    over = max(0, amount - limit)
    return LimitCheck(limit, over == 0, over, basis, rule.cite, rule.exception_cite)
