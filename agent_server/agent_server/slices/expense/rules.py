"""경비 한도 계산. 금액과 근거 조항은 규정 별표(policies)에서 읽는다.

한도 판단은 LLM이 하지 않는다.
"""

from dataclasses import dataclass

from agent_server.policies.categories import CATEGORIES, Spend
from agent_server.policies.loader import limits


@dataclass(frozen=True)
class LimitCheck:
    limit: int  # 이 청구에 적용되는 한도 (원)
    within: bool
    over_by: int  # 넘은 금액 (안 넘었으면 0)
    basis: str  # 한도 계산 설명 (예: 1인 50,000원 × 4명)
    cite: str  # 근거 조항
    exception_cite: str = ""  # 예외를 요청할 수 있는 조항 (있으면)


def check_limit(
    category: str,
    amount: int,
    people: int = 1,
    nights: int = 1,
    city: str = "",
    late_night: bool = False,
) -> LimitCheck:
    kind = CATEGORIES[category]
    key = kind.choose(Spend(city, late_night))
    rule = limits()[key]
    count, times = {"people": (people, f" × {people}명"), "nights": (nights, f" × {nights}박")}.get(
        kind.counts, (1, "")
    )
    basis = f"{rule.unit} {rule.amount:,}원{times}{kind.notes.get(key, '')}"
    limit = rule.amount * count
    over = max(0, amount - limit)
    return LimitCheck(limit, over == 0, over, basis, rule.cite, rule.exception_cite)
