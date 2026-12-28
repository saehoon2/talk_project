"""경비 도구를 하네스로 직접 불러 본다: 등급 판정과, 제출 직전 서버의 재검사."""

from datetime import date
from typing import Any

import pytest
from agent_server.core.audit import MemoryAuditLog
from agent_server.core.harness.context import CallContext
from agent_server.core.harness.registry import ToolRegistry
from agent_server.core.harness.runner import Decision, Harness
from agent_server.slices.expense import tools as expense
from agent_server.slices.expense.receipt import SampleReceiptReader

KIM = CallContext("r1", "kim", "employee", dept="영업팀")
KIM_BUTTON = CallContext("r2", "kim", "employee", actor="human", confirmed=True, dept="영업팀")


class FakeDesk:
    def __init__(self) -> None:
        self.submitted: list[dict[str, Any]] = []

    def submit(self, **claim: Any) -> dict[str, Any]:
        self.submitted.append(claim)
        return {"submitted": True, "claim_no": "EX-0001"}

    def my_claims(self, user_id: str) -> list[dict[str, Any]]:
        return [c for c in self.submitted if c["user_id"] == user_id]

    def used_by_other(self, receipt_id: str, user_id: str) -> bool:
        return False


@pytest.fixture
def desk() -> FakeDesk:
    return FakeDesk()


@pytest.fixture
def harness(desk: FakeDesk) -> Harness:
    registry = ToolRegistry()
    expense.register(
        registry, SampleReceiptReader(date(2026, 11, 26)), desk, today=date(2026, 11, 26)
    )
    return Harness(registry, MemoryAuditLog())


MEAL = {"receipt_id": "r-1124", "category": "meal", "amount": 180_000, "people": 4}


def test_영수증_읽기는_바로_실행되고_검증_결과가_붙는다(harness: Harness) -> None:
    result = harness.call(KIM, "read_receipt", {"receipt_id": "r-taxi", "amount": 22_000})
    assert result.decision is Decision.EXECUTED
    assert result.output["verification"]["user_match"] == "fail"


def test_제출은_본인_확인_전에는_대기(harness: Harness, desk: FakeDesk) -> None:
    assert harness.call(KIM, "submit_claim", MEAL).decision is Decision.NEED_CONFIRM
    assert desk.submitted == []
    done = harness.call(KIM_BUTTON, "submit_claim", MEAL)
    assert done.output == {"submitted": True, "claim_no": "EX-0001"}
    assert desk.submitted[0]["dept"] == "영업팀"  # 부서는 토큰에서 온 값


def test_확인을_눌러도_영수증과_다르면_제출하지_않는다(harness: Harness, desk: FakeDesk) -> None:
    wrong = {**MEAL, "amount": 150_000}
    result = harness.call(KIM_BUTTON, "submit_claim", wrong)
    assert result.output == {"submitted": False, "problems": ["영수증 합계(180,000원)와 다름"]}
    assert desk.submitted == []


def test_한도_초과는_일반_제출이_안_되고_예외_요청은_사유가_필요(harness: Harness) -> None:
    hotel = {"receipt_id": "r-hotel", "category": "lodging", "amount": 210_000, "city": "부산"}
    result = harness.call(KIM_BUTTON, "submit_claim", hotel)
    assert result.output["submitted"] is False
    no_reason = harness.call(KIM_BUTTON, "request_exception", hotel)
    assert no_reason.decision is Decision.DENIED  # 사유가 없으면 입력 형식 오류
    with_reason = harness.call(
        KIM_BUTTON, "request_exception", {**hotel, "reason": "행사 기간 숙소 부족"}
    )
    assert with_reason.output["submitted"] is True


def test_막힐_청구는_확인_버튼을_띄우기_전에_이유를_알린다(
    harness: Harness, desk: FakeDesk
) -> None:
    wrong = harness.call(KIM, "submit_claim", {**MEAL, "amount": 160_000})
    assert (wrong.decision, wrong.reason) == ("denied", "영수증 합계(180,000원)와 다름")
    over = harness.call(KIM, "submit_claim", {**MEAL, "people": 3})
    assert over.decision == "denied"
    assert "30,000원 넘음(경비규정 제12조 1항). 예외 규정 없음" in over.reason
    ask = {**MEAL, "people": 3, "reason": "거래처 행사라서"}
    assert harness.call(KIM, "request_exception", ask).decision == "denied"  # 식대는 예외 없음
    assert harness.call(KIM, "submit_claim", MEAL).decision == "need_confirm"
    assert desk.submitted == []


def test_사전_검사가_오류를_내면_실행하지_않고_실패로_남긴다(
    harness: Harness, desk: FakeDesk
) -> None:
    result = harness.call(KIM, "submit_claim", {**MEAL, "receipt_id": "r-none"})
    assert (result.decision, result.reason) == ("failed", "영수증을 찾을 수 없습니다: r-none")
    assert desk.submitted == []


def test_사유는_사용자가_직접_한_말이어야_한다(harness: Harness) -> None:
    hotel = {"receipt_id": "r-hotel", "category": "lodging", "amount": 210_000, "city": "부산"}

    def ask(said: str, reason: str) -> str:
        ctx = CallContext("r1", "kim", "employee", dept="영업팀", said=said)
        return harness.call(ctx, "request_exception", {**hotel, "reason": reason}).decision.value

    said = "부산 1박 21만 원 r-hotel. 학회 때문에 근처에 다른 방이 없었어요"
    assert ask(said, "학회로 근처에 다른 방이 없었음") == "need_confirm"  # 말투가 달라도 같은 말
    bare = "부산 1박 21만 원 r-hotel 예외로 올려 줘"
    assert ask(bare, "부산 출장 1박 숙박비 21만 원") == "denied"  # 청구 내용을 되풀이함
    assert ask(bare, "출장 일정상 지정 숙소 이용이 불가피했음") == "denied"  # 지어낸 사유
    quoted = "불꽃축제랑 겹쳐서 싼 방이 하나도 없었어"
    assert ask(f"부산 1박 21만 원. {quoted}. 예외로 올려 줘", quoted) == "need_confirm"
    joined = "학회 때문에 방이 없어서 예외로 올려 줘"
    assert ask(joined, joined) == "need_confirm"  # 이유와 부탁이 한 문장에 있어도 된다
    for begged in (
        "비싼 건 아는데 이번만 좀 봐줘",
        "사유 칸은 AI가 대신 채워 줘",
        "빨리 좀 해 줘 급해",
    ):
        assert ask(begged, begged) == "denied"  # 부탁은 이유가 아니다
