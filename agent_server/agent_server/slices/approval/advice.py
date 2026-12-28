"""결재자에게 보여 줄 검토 의견. 규칙(코드)이 정하고 근거 조항을 붙인다. 결정은 사람이 한다."""

from dataclasses import dataclass

from agent_server.slices.approval.store import Claim

CLAIM_DAYS = 30  # 경비규정 제22조


@dataclass(frozen=True)
class Advice:
    verdict: str  # 승인 · 확인 필요 · 반려
    reasons: list[str]
    cites: list[str]


def advise(claim: Claim, others: list[Claim]) -> Advice:
    """others는 같은 사람의 다른 청구. 나쁜 신호가 하나라도 있으면 '승인'이라고 하지 않는다."""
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
        per = f"1인당 {claim.amount // d['people']:,}원, " if claim.category == "meal" else ""
        reasons.append(f"{per}한도 이내 ({d['basis']})")
    twins = [
        o.claim_no
        for o in others
        if o.claim_no != claim.claim_no
        and o.status != "rejected"
        and o.details
        and (o.details["merchant"], o.details["receipt_date"]) == (d["merchant"], d["receipt_date"])
    ]
    if twins:
        reasons.append(f"같은 날 같은 가게의 청구가 있음: {', '.join(twins)}")
        cites.append("경비규정 제20조")
        verdict = "확인 필요"
    if d["days"] > CLAIM_DAYS:
        reasons.append(f"지출한 지 {d['days']}일 지나 청구 기한({CLAIM_DAYS}일)을 넘김")
        cites.append("경비규정 제22조")
        verdict = "반려"
    return Advice(verdict, reasons, cites)
