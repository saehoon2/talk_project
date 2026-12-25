"""경비 슬라이스의 도구. 영수증 읽기·한도 확인(L0) → 제출·예외 요청(L2, 본인 확인) → 내 청구(L0).

청구를 저장하고 결재에 올리는 일은 ClaimDesk(약속)에 맡긴다. 실제 창구는 결재 슬라이스이고,
둘은 서로 import하지 않는다 — 조립 지점(main.py)이 연결한다.
"""

from datetime import date
from typing import Any, Protocol

from pydantic import BaseModel, Field
from shared.claims import Role

from agent_server.core.harness.context import CallContext
from agent_server.core.harness.levels import Level
from agent_server.core.harness.registry import ToolRegistry, ToolSpec
from agent_server.slices.expense.receipt import ReceiptReader, verify
from agent_server.slices.expense.rules import Category, check_limit

STAFF: frozenset[Role] = frozenset({"employee", "team_lead", "finance", "admin"})


class ClaimDesk(Protocol):
    def submit(
        self,
        *,
        user_id: str,
        dept: str,
        category: str,
        amount: int,
        receipt_id: str,
        exception: bool,
        reason: str,
    ) -> dict[str, Any]: ...

    def my_claims(self, user_id: str) -> list[dict[str, Any]]: ...


class ReceiptInput(BaseModel):
    receipt_id: str = Field(pattern=r"^r-[a-z0-9]{1,20}$", description="영수증 번호 (예: r-1124)")
    amount: int | None = Field(default=None, gt=0, description="사용자가 말한 금액(원)")


class LimitInput(BaseModel):
    category: Category = Field(description="meal(접대 식대)·taxi(택시)·lodging(숙박)")
    amount: int = Field(gt=0)
    people: int = Field(default=1, ge=1, le=50)
    nights: int = Field(default=1, ge=1, le=30)
    city: str = Field(default="", max_length=20)
    late_night: bool = False


class ClaimInput(LimitInput):
    receipt_id: str = Field(pattern=r"^r-[a-z0-9]{1,20}$")


class ExceptionInput(ClaimInput):
    reason: str = Field(min_length=5, max_length=300, description="한도를 넘는 불가피한 사유")


class NoInput(BaseModel):
    pass


def check_policy(args: LimitInput, _ctx: CallContext) -> dict[str, Any]:
    result = check_limit(
        args.category, args.amount, args.people, args.nights, args.city, args.late_night
    )
    return {
        "limit": result.limit,
        "within": result.within,
        "over_by": result.over_by,
        "basis": result.basis,
        "cite": result.cite,
        "exception_cite": result.exception_cite,
    }


def register(
    registry: ToolRegistry, reader: ReceiptReader, desk: ClaimDesk, today: date | None = None
) -> None:
    def read_receipt(args: ReceiptInput, _ctx: CallContext) -> dict[str, Any]:
        data = reader.read(args.receipt_id)
        checked = verify(data, args.amount, today or date.today())
        return {
            "receipt_id": args.receipt_id,
            "date": data.date.isoformat(),
            "merchant": data.merchant,
            "total": data.total,
            "verification": {
                "sum_check": checked.sum_check,
                "user_match": checked.user_match,
                "format": checked.format,
                "action": checked.action,
            },
        }

    def problems(args: ClaimInput) -> list[str]:
        """제출 직전에 서버가 다시 검사한다. LLM이 앞 단계를 건너뛰어도 여기서 막힌다."""
        data = reader.read(args.receipt_id)
        checked = verify(data, args.amount, today or date.today())
        found = [] if checked.action == "continue" else [f"영수증 합계({data.total:,}원)와 다름"]
        return found

    def submit_claim(args: ClaimInput, ctx: CallContext) -> dict[str, Any]:
        found = problems(args)
        limit = check_policy(args, ctx)
        if not limit["within"]:
            found.append(f"한도 {limit['limit']:,}원 초과 — 예외 요청(request_exception)으로")
        if found:
            return {"submitted": False, "problems": found}
        return desk.submit(
            user_id=ctx.user_id,
            dept=ctx.dept,
            category=args.category,
            amount=args.amount,
            receipt_id=args.receipt_id,
            exception=False,
            reason="",
        )

    def request_exception(args: ExceptionInput, ctx: CallContext) -> dict[str, Any]:
        found = problems(args)
        if check_policy(args, ctx)["within"]:
            found.append("한도 안의 금액 — 일반 제출(submit_claim)로")
        if found:
            return {"submitted": False, "problems": found}
        return desk.submit(
            user_id=ctx.user_id,
            dept=ctx.dept,
            category=args.category,
            amount=args.amount,
            receipt_id=args.receipt_id,
            exception=True,
            reason=args.reason,
        )

    def get_my_claims(_args: NoInput, ctx: CallContext) -> dict[str, Any]:
        return {"claims": desk.my_claims(ctx.user_id)}  # 언제나 토큰의 본인 것만

    tools = [
        ToolSpec("read_receipt", Level.L0, STAFF, ReceiptInput, read_receipt, "영수증 읽기·검산"),
        ToolSpec("check_policy", Level.L0, STAFF, LimitInput, check_policy, "경비 한도 확인"),
        ToolSpec("submit_claim", Level.L2, STAFF, ClaimInput, submit_claim, "경비 청구 제출"),
        ToolSpec(
            "request_exception",
            Level.L2,
            STAFF,
            ExceptionInput,
            request_exception,
            "한도 초과 예외 승인 요청",
        ),
        ToolSpec("get_my_claims", Level.L0, STAFF, NoInput, get_my_claims, "내 청구 목록"),
    ]
    for spec in tools:
        registry.register(spec)
