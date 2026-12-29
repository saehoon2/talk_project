"""결재 흐름 시험: 단계별로 누가 무엇을 할 수 있는지, 버전 충돌, 이력, 알림."""

import pytest
from agent_server.core.notify import MemoryNotifier
from agent_server.slices.approval.org import SAMPLE_ORG, FixedPeople, Org, PeopleError
from agent_server.slices.approval.store import ConflictError, MemoryClaimStore
from agent_server.slices.approval.workflow import ApprovalError, ApprovalService
from shared.auth_api import UserSummary


@pytest.fixture
def notifier() -> MemoryNotifier:
    return MemoryNotifier()


@pytest.fixture
def service(notifier: MemoryNotifier) -> ApprovalService:
    return ApprovalService(MemoryClaimStore(), notifier, SAMPLE_ORG)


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
    assert notifier.sent == [("lee", "김민준님이 경비 청구 EX-0001(180,000원)을 올렸어요.")]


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


def test_반려된_영수증은_고쳐서_다시_청구할_수_있다(service: ApprovalService) -> None:
    first = submit(service, "r-1124", 180_000)
    service.decide(
        first, 1, "reject", actor="lee", role="team_lead", dept="영업팀", comment="인원 틀림"
    )
    second = submit(service, "r-1124", 180_000)
    assert second != first
    assert submit(service, "r-1124", 180_000) == second  # 살아 있는 청구는 여전히 하나뿐이다


@pytest.mark.parametrize(
    ("user", "dept", "approver", "role", "steps"),
    [
        ("lee", "영업팀", "park", "finance", ["재무팀 박지호"]),  # 팀장 본인
        ("choi", "경영지원팀", "park", "finance", ["재무팀 박지호"]),  # 팀장이 없는 부서
        ("park", "재무팀", "choi", "admin", ["경영지원팀 최유나"]),  # 재무 심사자 본인
    ],
)
def test_팀장이_없거나_결재자_본인이어도_청구할_수_있다(
    service: ApprovalService,
    notifier: MemoryNotifier,
    user: str,
    dept: str,
    approver: str,
    role: str,
    steps: list[str],
) -> None:
    claim = service.submit(
        user_id=user,
        dept=dept,
        category="book",
        amount=30_000,
        receipt_id="r-book",
        exception=False,
        reason="",
    )
    assert [" ".join(s) for s in SAMPLE_ORG.approvers(user, dept, False)] == steps
    assert notifier.sent[-1][0] == approver
    assert [c["claim_no"] for c in service.inbox(role, "")] == [claim["claim_no"]]
    other = "finance" if role == "admin" else "admin"
    assert service.inbox(other, "") == []
    with pytest.raises(ApprovalError):
        service.decide(claim["claim_no"], 1, "approve", actor="x", role=other, dept="")
    with pytest.raises(ApprovalError, match="직접 결재할 수 없습니다"):
        service.decide(claim["claim_no"], 1, "approve", actor=user, role=role, dept=dept)
    done = service.decide(claim["claim_no"], 1, "approve", actor=approver, role=role, dept="")
    assert done["status"] == "approved"


def test_팀장이_바뀌면_코드를_고치지_않아도_새_팀장에게_간다(notifier: MemoryNotifier) -> None:
    people = [p for p in FixedPeople().all() if p.username != "lee"]
    jung = UserSummary(username="jung", display_name="정하늘", role="team_lead", dept="영업팀")
    service = ApprovalService(MemoryClaimStore(), notifier, Org(FixedPeople([*people, jung])))
    submit(service, "r-1124", 180_000)
    assert notifier.sent[-1][0] == "jung"


def test_심사할_사람이_없으면_상태를_바꾸기_전에_멈춘다(notifier: MemoryNotifier) -> None:
    store = MemoryClaimStore()
    claim_no = submit(ApprovalService(store, notifier, SAMPLE_ORG), "r-1", 210_000, exception=True)
    no_finance = [p for p in FixedPeople().all() if p.role != "finance"]
    service = ApprovalService(store, notifier, Org(FixedPeople(no_finance)))
    with pytest.raises(PeopleError):
        service.decide(claim_no, 1, "approve", actor="lee", role="team_lead", dept="영업팀")
    found = store.get(claim_no)
    assert found is not None and (found.status, found.version) == ("submitted", 1)
