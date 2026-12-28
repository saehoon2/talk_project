"""결재자에게 보여 줄 검토 의견. 규칙(코드)이 정하고 근거 조항을 붙인다. 결정은 사람이 한다."""

from dataclasses import dataclass

from agent_server.policies.categories import CATEGORIES
from agent_server.policies.loader import claim_days
from agent_server.slices.approval.store import Claim


@dataclass(frozen=True)
class Advice:
    verdict: str  # 승인 · 확인 필요 · 반려
    reasons: list[str]
    cites: list[str]


def advise(claim: Claim, others: list[Claim]) -> Advice:
    """others는 다른 청구 모두. 나쁜 신호가 하나라도 있으면 '승인'이라고 하지 않는다."""
    d = claim.details
    if not d:
        return Advice("확인 필요", ["검토에 필요한 영수증 정보가 없음"], [])
    reasons, cites = ["영수증과 청구 금액 일치"], [str(d["cite"])]
    verdict = "승인"
    if d["over_by"]:
        reasons.append(f"한도 {d['limit']:,}원을 {d['over_by']:,}원 초과 · 예외 조항 대상")
        cites.append(str(d["exception_cite"]))
        verdict = "확인 필요"
    else:
        kind = CATEGORIES.get(claim.category)
        shared = kind is not None and kind.counts == "people"
        per = f"1인당 {claim.amount // d['people']:,}원, " if shared else ""
        reasons.append(f"{per}한도 이내 ({d['basis']})")
    same_day = [
        o
        for o in others
        if o.claim_no != claim.claim_no
        and o.status != "rejected"
        and o.details
        and (o.details["merchant"], o.details["receipt_date"]) == (d["merchant"], d["receipt_date"])
    ]
    mine = [o.claim_no for o in same_day if o.user_id == claim.user_id]
    if mine:
        reasons.append(f"같은 날 같은 가게의 청구가 있음: {', '.join(mine)}")
        cites.append("경비규정 제20조")
        verdict = "확인 필요"
    # 같은 영수증을 다시 찍어 올리면 파일은 달라도 날짜·가게·금액이 같다
    others_same = [
        o.claim_no for o in same_day if o.user_id != claim.user_id and o.amount == claim.amount
    ]
    if others_same:
        reasons.append(f"다른 직원의 청구와 날짜·가게·금액이 같음: {', '.join(others_same)}")
        cites.append("경비규정 제5조 3항")
        verdict = "확인 필요"
    if d["days"] > claim_days():
        reasons.append(f"지출한 지 {d['days']}일 지나 청구 기한({claim_days()}일)을 넘김")
        cites.append("경비규정 제22조")
        verdict = "반려"
    return Advice(verdict, reasons, cites)
