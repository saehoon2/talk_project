"""결재 흐름 시험: 단계별로 누가 무엇을 할 수 있는지, 버전 충돌, 이력, 알림."""

import pytest
from agent_server.core.notify import MemoryNotifier
from agent_server.slices.approval.store import ConflictError, MemoryClaimStore
from agent_server.slices.approval.workflow import ApprovalError, ApprovalService


@pytest.fixture
def notifier() -> MemoryNotifier:
    return MemoryNotifier()


@pytest.fixture
def service(notifier: MemoryNotifier) -> ApprovalService:
    return ApprovalService(MemoryClaimStore(), notifier)


def submit(service: ApprovalService, receipt_id: str, amount: int, exception: bool = False) -> str:
    result = service.submit(
        user_id="kim",
        dept="영업팀",
        category="meal",
        amount=amount,
        receipt_id=receipt_id,
        exception=exception,
        reason="행사 기간" if exception else "",
    )
    return str(result["claim_no"])


def test_제출하면_팀장에게_알림이_간다(service: ApprovalService, notifier: MemoryNotifier) -> None:
    claim_no = submit(service, "r-1124", 180_000)
    assert claim_no == "EX-0001"
    assert notifier.sent == [("lee", "kim님이 경비 청구 EX-0001(180,000원)을 올렸어요.")]


def test_같은_영수증은_한_번만_청구된다(service: ApprovalService) -> None:
    first = submit(service, "r-1124", 180_000)
    again = service.submit(
        user_id="kim",
        dept="영업팀",
        category="meal",
        amount=180_000,
        receipt_id="r-1124",
        exception=False,
        reason="",
    )
    assert (again["claim_no"], again["created"]) == (first, False)


def test_일반_청구는_팀장_승인으로_끝난다(
    service: ApprovalService, notifier: MemoryNotifier
) -> None:
    claim_no = submit(service, "r-1124", 180_000)
    done = service.decide(claim_no, 1, "approve", actor="lee", role="team_lead", dept="영업팀")
    assert (done["status"], done["version"]) == ("approved", 2)
    assert notifier.sent[-1] == ("kim", "경비 청구 EX-0001(180,000원): 승인 완료")
    assert [h.action for h in service.history(claim_no)] == ["submit", "approve"]


def test_예외_청구는_팀장_다음_재무가_최종_승인(
    service: ApprovalService, notifier: MemoryNotifier
) -> None:
    claim_no = submit(service, "r-hotel", 210_000, exception=True)
    first = service.decide(claim_no, 1, "approve", actor="lee", role="team_lead", dept="영업팀")
    assert first["status"] == "finance_review"
    assert ("park", f"예외 승인 요청 {claim_no}이(가) 재무 심사를 기다려요.") in notifier.sent
    with pytest.raises(ApprovalError, match="재무팀만"):
        service.decide(claim_no, 2, "approve", actor="lee", role="team_lead", dept="영업팀")
    final = service.decide(claim_no, 2, "approve", actor="park", role="finance", dept="재무팀")
    assert final["status"] == "approved"
    assert [h.to_status for h in service.history(claim_no)] == [
        "submitted",
        "finance_review",
        "approved",
    ]


def test_다른_부서_팀장이나_직원은_결재할_수_없다(service: ApprovalService) -> None:
    claim_no = submit(service, "r-1124", 180_000)
    with pytest.raises(ApprovalError, match="같은 부서"):
        service.decide(claim_no, 1, "approve", actor="han", role="team_lead", dept="개발팀")
    with pytest.raises(ApprovalError):
        service.decide(claim_no, 1, "approve", actor="kim", role="employee", dept="영업팀")


def test_옛_버전으로_결재하면_충돌로_거절한다(service: ApprovalService) -> None:
    claim_no = submit(service, "r-hotel", 210_000, exception=True)
    seen = service.inbox("team_lead", "영업팀")[0]["version"]  # 결재함에서 본 버전: 1
    service.decide(claim_no, seen, "approve", actor="lee", role="team_lead", dept="영업팀")
    with pytest.raises(ConflictError):  # 재무가 예전 화면(버전 1)을 보고 누름 → 그사이 바뀜
        service.decide(claim_no, seen, "approve", actor="park", role="finance", dept="재무팀")


def test_끝난_청구는_다시_바꿀_수_없다(service: ApprovalService) -> None:
    claim_no = submit(service, "r-1124", 180_000)
    service.decide(
        claim_no, 1, "reject", actor="lee", role="team_lead", dept="영업팀", comment="명단 누락"
    )
    with pytest.raises(ApprovalError, match="이미 결재가 끝난"):
        service.decide(claim_no, 2, "approve", actor="lee", role="team_lead", dept="영업팀")
    assert [h.comment for h in service.history(claim_no)] == ["", "명단 누락"]
